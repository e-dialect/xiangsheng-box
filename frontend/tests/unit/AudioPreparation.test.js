import { Blob } from 'node:buffer';
import {
  afterEach, describe, expect, it, vi,
} from 'vitest';
import { prepareRecordingAudio, removePreparedAudio } from '@/pages/recordings/services/audioPreparation';
import { decodePCM16Wave, encodeWave } from '@/pages/recordings/services/audioPreparationSignal';

const sampleRate = 16000;
const pcm = Float32Array.from({ length: sampleRate * 4 }, (_, index) => {
  if (index < sampleRate || index > sampleRate * 2.9) return 0;
  return 0.28 * Math.sin((index * 2 * Math.PI * 176) / sampleRate);
});
const original = encodeWave([pcm], sampleRate);

afterEach(() => vi.unstubAllGlobals());

describe('local recording preparation adapters', () => {
  it('encodes WAV from a browser recording blob without modifying or uploading its source', async () => {
    const createObjectURL = vi.fn(() => 'blob:prepared');
    const revokeObjectURL = vi.fn();
    vi.stubGlobal('URL', { createObjectURL, revokeObjectURL });
    vi.stubGlobal('Blob', Blob);
    const source = { path: 'blob:original', blob: new Blob([original], { type: 'audio/wav' }) };
    const result = await prepareRecordingAudio(source);
    expect(result.audio).toMatchObject({ path: 'blob:prepared', mimeType: 'audio/wav' });
    expect(result.originalDurationMs).toBe(4000);
    const [wav] = createObjectURL.mock.calls[0];
    const decoded = decodePCM16Wave(await wav.arrayBuffer());
    expect(decoded.channels[0].length).toBeLessThan(pcm.length);
    expect(source.path).toBe('blob:original');
    expect(revokeObjectURL).not.toHaveBeenCalled();
    removePreparedAudio(result.audio);
    expect(revokeObjectURL).toHaveBeenCalledWith('blob:prepared');
  });

  it('writes a separate WeChat sandbox WAV and removes only the generated file', async () => {
    const fs = {
      readFile: vi.fn(({ success }) => success({ data: original })),
      writeFile: vi.fn(({ success }) => success()),
      unlink: vi.fn(),
    };
    vi.stubGlobal('wx', {
      getFileSystemManager: () => fs,
      env: { USER_DATA_PATH: 'wxfile://usr' },
    });
    const source = { path: 'wxfile://tmp-original.wav' };
    const { audio, originalDurationMs } = await prepareRecordingAudio(source);
    expect(originalDurationMs).toBe(4000);
    expect(fs.readFile).toHaveBeenCalledWith(expect.objectContaining({ filePath: source.path }));
    expect(audio.path).toMatch(/^wxfile:\/\/usr\/recording-prepared-.*\.wav$/);
    const [{ data }] = fs.writeFile.mock.calls[0];
    expect(decodePCM16Wave(data).channels[0].length).toBeLessThan(pcm.length);
    removePreparedAudio(source);
    expect(fs.unlink).not.toHaveBeenCalled();
    removePreparedAudio(audio);
    expect(fs.unlink).toHaveBeenCalledWith(expect.objectContaining({ filePath: audio.path }));
  });

  it('returns the duration of a local file even when keeping its original audio', async () => {
    const bytes = encodeWave([new Float32Array(sampleRate / 2)], sampleRate);
    const source = { path: 'blob:untimed', blob: new Blob([bytes]) };
    expect(await prepareRecordingAudio(source)).toEqual({
      reason: 'short', originalDurationMs: 500, emptyVoiceWarning: true,
    });
  });

  it('reports a quiet prepared version and an empty take through the WeChat adapter', async () => {
    const low = encodeWave([pcm.map((value) => value * 0.1)], sampleRate);
    const silent = encodeWave([new Float32Array(sampleRate)], sampleRate);
    const fs = {
      readFile: vi.fn().mockImplementationOnce(({ success }) => success({ data: low }))
        .mockImplementationOnce(({ success }) => success({ data: silent })),
      writeFile: vi.fn(({ success }) => success()),
    };
    vi.stubGlobal('wx', {
      getFileSystemManager: () => fs, env: { USER_DATA_PATH: 'wxfile://usr' },
    });
    const input = { path: 'wxfile://tmp.wav' };
    expect(await prepareRecordingAudio(input)).toMatchObject({
      audio: { normalized: true }, emptyVoiceWarning: false,
    });
    expect(await prepareRecordingAudio(input)).toMatchObject({ emptyVoiceWarning: true });
    expect(fs.writeFile).toHaveBeenCalledTimes(1);
  });
});
