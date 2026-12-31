import {
  decodePCM16Wave, encodeWave, MAX_AUDIO_BYTES, MAX_PROCESS_SECONDS, prepareSignal,
} from './audioPreparationSignal';

const FILE_PREFIX = 'recording-prepared-';
const UNTIMED_COMPRESSED_LIMIT = 512 * 1024;

function boundedDecode(context, bytes) {
  return new Promise((resolve, reject) => {
    const timer = setTimeout(() => reject(new Error('Audio decoder timed out')), 8000);
    const settle = (done) => (value) => {
      clearTimeout(timer);
      done(value);
    };
    try {
      const onSuccess = settle(resolve);
      const onFailure = settle(reject);
      const pending = context.decodeAudioData(bytes, onSuccess, onFailure);
      pending?.then(onSuccess, onFailure);
    } catch (error) {
      settle(reject)(error);
    }
  });
}

async function decodedPCM(context, bytes) {
  if (!context?.decodeAudioData) return null;
  try {
    const buffer = await boundedDecode(context, bytes);
    const originalDurationMs = Math.round((buffer.length * 1000) / buffer.sampleRate);
    if (buffer.length > buffer.sampleRate * MAX_PROCESS_SECONDS) return { reason: 'long', originalDurationMs };
    if (buffer.numberOfChannels < 1 || buffer.numberOfChannels > 2) return { reason: 'format', originalDurationMs };
    return {
      sampleRate: buffer.sampleRate,
      channels: Array.from({ length: buffer.numberOfChannels }, (__, index) => (
        buffer.getChannelData(index)
      )),
    };
  } finally {
    try { await context.close?.(); } catch { /* Decoding can finish before platform cleanup. */ }
  }
}

function resultAudio(path, bytes, result) {
  return {
    path,
    durationMs: Math.round((result.channels[0].length * 1000) / result.sampleRate),
    name: '乡音处理版.wav',
    mimeType: 'audio/wav',
    size: bytes.byteLength,
    removedMs: result.removedMs,
    denoised: result.denoised,
    normalized: result.normalized,
  };
}

function analyzePCM(pcm) {
  if (!pcm?.channels) return pcm || { reason: 'unavailable' };
  const result = prepareSignal(pcm.channels, pcm.sampleRate);
  const originalDurationMs = Math.round((pcm.channels[0].length * 1000) / pcm.sampleRate);
  return {
    ...(result.changed ? { result } : { reason: result.reason }),
    originalDurationMs,
    emptyVoiceWarning: result.emptyVoiceWarning,
  };
}

// #ifdef MP-WEIXIN || MP-XHS
function resolveMiniAudioRuntime() {
  const candidates = [
    globalThis.xhs,
    globalThis.wx,
    typeof uni !== 'undefined' ? uni : null,
  ].filter(Boolean);
  const fsHost = candidates.find((host) => typeof host.getFileSystemManager === 'function');
  const envHost = candidates.find((host) => Boolean(host.env?.USER_DATA_PATH));
  if (!fsHost || !envHost) return null;
  const audioHost = candidates.find((host) => typeof host.createWebAudioContext === 'function');
  return {
    getFileSystemManager: () => fsHost.getFileSystemManager(),
    createWebAudioContext: () => audioHost?.createWebAudioContext?.(),
    env: envHost.env,
  };
}

function localFile(fs, method, options) {
  return new Promise((resolve, reject) => {
    fs[method]({ ...options, success: resolve, fail: reject });
  });
}

async function prepareMiniProgram(runtime, audio) {
  const fs = runtime.getFileSystemManager?.();
  const directory = runtime.env?.USER_DATA_PATH;
  if (!fs?.readFile || !fs?.writeFile || !directory) return { reason: 'unavailable' };
  const { data } = await localFile(fs, 'readFile', { filePath: audio.path });
  if (!(data instanceof ArrayBuffer)) return { reason: 'format' };
  if (data.byteLength > MAX_AUDIO_BYTES) return { reason: 'size' };
  let pcm = decodePCM16Wave(data);
  if (!pcm && !audio.durationMs && data.byteLength > UNTIMED_COMPRESSED_LIMIT) {
    return { reason: 'unavailable' };
  }
  if (!pcm) pcm = await decodedPCM(runtime.createWebAudioContext?.(), data);
  const analysis = analyzePCM(pcm);
  if (!analysis.result) return analysis;
  const { result, originalDurationMs } = analysis;
  const bytes = encodeWave(result.channels, result.sampleRate);
  const name = `${FILE_PREFIX}${Date.now()}-${Math.random().toString(36).slice(2, 12)}.wav`;
  const path = `${directory}/${name}`;
  try {
    await localFile(fs, 'writeFile', { filePath: path, data: bytes });
  } catch (error) {
    fs.unlink?.({ filePath: path, fail() {} });
    throw error;
  }
  return {
    audio: resultAudio(path, bytes, result),
    originalDurationMs,
    emptyVoiceWarning: result.emptyVoiceWarning,
  };
}
// #endif

// #ifdef H5
function webDuration(path) {
  if (typeof Audio === 'undefined') return Promise.resolve(0);
  return new Promise((resolve) => {
    const media = new Audio();
    let timer;
    const complete = (seconds) => {
      clearTimeout(timer);
      media.onloadedmetadata = null;
      media.onerror = null;
      media.removeAttribute('src');
      media.load();
      resolve(seconds);
    };
    timer = setTimeout(() => complete(0), 2000);
    media.preload = 'metadata';
    media.onloadedmetadata = () => complete(media.duration);
    media.onerror = () => complete(0);
    media.src = path;
  });
}

async function prepareWeb(audio) {
  if (!audio.blob && !audio.path.startsWith('blob:')) return { reason: 'unavailable' };
  const source = audio.blob || await fetch(audio.path).then((response) => response.blob());
  if (source.size > MAX_AUDIO_BYTES) return { reason: 'size' };
  const data = await source.arrayBuffer();
  let pcm = decodePCM16Wave(data);
  const Context = globalThis.OfflineAudioContext || globalThis.webkitOfflineAudioContext;
  if (!pcm && !audio.durationMs && data.byteLength > UNTIMED_COMPRESSED_LIMIT) {
    const duration = await webDuration(audio.path);
    if (!Number.isFinite(duration) || duration <= 0) return { reason: 'unavailable' };
    if (duration > MAX_PROCESS_SECONDS) return { reason: 'long', originalDurationMs: Math.round(duration * 1000) };
    if (!Context) return { reason: 'unavailable', originalDurationMs: Math.round(duration * 1000) };
  }
  if (!pcm && Context) pcm = await decodedPCM(new Context(1, 1, 48000), data);
  const analysis = analyzePCM(pcm);
  if (!analysis.result) return analysis;
  const { result, originalDurationMs } = analysis;
  const bytes = encodeWave(result.channels, result.sampleRate);
  const path = URL.createObjectURL(new Blob([bytes], { type: 'audio/wav' }));
  return {
    audio: resultAudio(path, bytes, result),
    originalDurationMs,
    emptyVoiceWarning: result.emptyVoiceWarning,
  };
}
// #endif

export async function prepareRecordingAudio(audio) {
  if (!audio?.path || audio.invalid) return { reason: 'unavailable' };
  if (audio.durationMs > MAX_PROCESS_SECONDS * 1000) return { reason: 'long' };
  if (audio.size > MAX_AUDIO_BYTES) return { reason: 'size' };
  // #ifdef MP-WEIXIN || MP-XHS
  const miniRuntime = resolveMiniAudioRuntime();
  if (miniRuntime) return prepareMiniProgram(miniRuntime, audio);
  // #endif
  // #ifdef H5
  if (typeof window !== 'undefined') return prepareWeb(audio);
  // #endif
  return { reason: 'unavailable' };
}

export function removePreparedAudio(audio) {
  if (!audio?.path) return;
  // #ifdef H5
  if (audio.path.startsWith('blob:')) URL.revokeObjectURL(audio.path);
  // #endif
  // #ifdef MP-WEIXIN || MP-XHS
  const miniRuntime = resolveMiniAudioRuntime();
  if (miniRuntime?.env?.USER_DATA_PATH
    && audio.path.startsWith(`${miniRuntime.env.USER_DATA_PATH}/${FILE_PREFIX}`)) {
    miniRuntime.getFileSystemManager?.()?.unlink?.({ filePath: audio.path, fail() {} });
  }
  // #endif
}
