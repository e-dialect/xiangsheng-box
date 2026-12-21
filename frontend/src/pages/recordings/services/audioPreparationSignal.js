export const MAX_AUDIO_BYTES = 5 * 1024 * 1024;
export const MAX_PROCESS_SECONDS = 30;

function quantile(values, portion) {
  const sorted = [...values].sort((a, b) => a - b);
  return sorted[Math.floor((sorted.length - 1) * portion)] || 0;
}

function measure(channels, size) {
  const frames = Math.ceil(channels[0].length / size);
  return Array.from({ length: frames }, (_, index) => {
    const start = index * size;
    const end = Math.min(start + size, channels[0].length);
    return Math.max(...channels.map((channel) => {
      let power = 0;
      for (let i = start; i < end; i += 1) power += channel[i] ** 2;
      return Math.sqrt(power / (end - start));
    }));
  });
}

function activitySpan(levels, threshold) {
  const qualifying = [];
  for (let index = 0; index < levels.length - 3; index += 1) {
    const count = levels.slice(index, index + 4).filter((value) => value > threshold).length;
    if (count >= 3) qualifying.push(index);
  }
  if (qualifying.length < 4) return null;
  return [qualifying[0], qualifying[qualifying.length - 1] + 4];
}

function stationary(values, threshold, floor) {
  return values.length >= 7 && values.every((level) => level <= Math.max(0.002, floor * 1.8))
    && quantile(values, 0.9) < threshold;
}

function periodicFrame(block, lowerLag, upperLag, threshold) {
  for (let lag = lowerLag; lag <= upperLag; lag += 1) {
    let cross = 0;
    let left = 0;
    let right = 0;
    for (let n = lag; n < block.length; n += 1) {
      cross += block[n] * block[n - lag];
      left += block[n] ** 2;
      right += block[n - lag] ** 2;
    }
    if (cross > 0.72 * Math.sqrt(left * right)
      && Math.min(left, right) > (block.length - lag) * threshold ** 2) return true;
  }
  return false;
}

// A click or background hiss can pass the level gate. Count sustained periodic
// runs, not padded duration, pauses or duplicate channels. This is only a hint.
function voicing(channels, rate, frame, span, levels, threshold) {
  const stride = Math.max(1, Math.floor(rate / 4000));
  const lowerLag = Math.ceil(rate / stride / 420);
  const upperLag = Math.floor(rate / stride / 65);
  let sustained = false;
  const enough = channels.some((samples) => {
    let run = 0;
    let voiced = 0;
    const block = new Float32Array(Math.floor((2 * frame) / stride));
    for (let i = span[0]; i + 1 < span[1]; i += 1) {
      if (levels[i] <= threshold || levels[i + 1] <= threshold
        || (i + 2) * frame > samples.length) {
        run = 0;
      } else {
        let mean = 0;
        for (let n = 0; n < block.length; n += 1) {
          block[n] = samples[i * frame + n * stride];
          mean += block[n];
        }
        mean /= block.length;
        for (let n = 0; n < block.length; n += 1) block[n] -= mean;
        run = periodicFrame(block, lowerLag, upperLag, threshold) ? run + 1 : 0;
        // Each pair overlaps the preceding one by one frame.
        if (run >= 3) {
          sustained = true;
          voiced += run === 3 ? 4 * frame : frame;
          if (voiced >= rate * 0.3) return true;
        }
      }
    }
    return false;
  });
  return { sustained, enough };
}

// Keep the original untouched. Use the same gain for both channels so a
// quiet or silent microphone cannot drive the louder one into clipping.
function liftQuietVoice(channels, frame, threshold, noise) {
  const active = measure(channels, frame).filter((level) => level > threshold);
  if (!active.length) return false;
  const rms = Math.sqrt(active.reduce((sum, level) => sum + level ** 2, 0) / active.length);
  if (rms >= 0.09 || rms < Math.max(0.01, noise * 6)) return false;

  let peak = 0;
  channels.forEach((channel) => {
    for (let i = 0; i < channel.length; i += 1) peak = Math.max(peak, Math.abs(channel[i]));
  });
  const ceiling = 10 ** (-3 / 20);
  const gain = Math.min(10 ** (12 / 20), ceiling / peak, 0.16 / rms, 0.012 / Math.max(noise, 1e-6));
  if (!Number.isFinite(gain) || gain < 1.2) return false;
  const knee = ceiling * 0.85;
  const headroom = ceiling - knee;
  for (let c = 0; c < channels.length; c += 1) {
    const channel = channels[c];
    for (let i = 0; i < channel.length; i += 1) {
      const x = channel[i] * gain;
      const excess = Math.abs(x) - knee;
      channel[i] = excess <= 0 ? x
        : Math.sign(x) * (knee + headroom * Math.tanh(excess / headroom));
    }
  }
  return true;
}

function splitBands(channel, sampleRate, visit) {
  const lowRate = 1 - Math.exp((-2 * Math.PI * 220) / sampleRate);
  const highRate = 1 - Math.exp((-2 * Math.PI * 2600) / sampleRate);
  let low = 0;
  let upper = 0;
  for (let i = 0; i < channel.length; i += 1) {
    const sample = channel[i];
    low += lowRate * (sample - low);
    upper += highRate * (sample - upper);
    visit(i, low, upper - low, sample - upper);
  }
}

function reduceNoise(channel, sampleRate, shoulder, start, end) {
  const noiseEnergy = [0, 0, 0];
  const { edges, frames } = shoulder;
  splitBands(channel, sampleRate, (index, low, mid, high) => {
    if (index >= edges[0] && index < edges[1]) return;
    noiseEnergy[0] += low ** 2;
    noiseEnergy[1] += mid ** 2;
    noiseEnergy[2] += high ** 2;
  });
  const noisePower = noiseEnergy.map((energy) => energy / frames);
  const floor = [0.72, 0.8, 0.85];
  const envelope = [...noisePower];
  const gains = [1, 1, 1];
  const attack = 1 - Math.exp(-1 / (sampleRate * 0.004));
  const release = 1 - Math.exp(-1 / (sampleRate * 0.06));
  const output = new Float32Array(end - start);
  function blend(index, value) {
    const power = value ** 2;
    const rate = power > envelope[index] ? attack : release;
    envelope[index] += rate * (power - envelope[index]);
    const gain = Math.max(floor[index], 1 - (0.35 * noisePower[index])
      / Math.max(envelope[index], 1e-12));
    gains[index] += attack * (gain - gains[index]);
    return value * gains[index];
  }
  splitBands(channel, sampleRate, (index, low, mid, high) => {
    const processed = blend(0, low) + blend(1, mid) + blend(2, high);
    if (index >= start && index < end) output[index - start] = processed;
  });
  return output;
}

export function prepareSignal(channels, sampleRate) {
  const length = channels[0]?.length || 0;
  const original = { channels, sampleRate, changed: false };
  if (!Number.isInteger(sampleRate) || sampleRate < 8000 || sampleRate > 96000
    || !length || channels.length > 2 || channels.some((channel) => channel.length !== length)) {
    return { ...original, reason: 'format' };
  }
  if (length > sampleRate * MAX_PROCESS_SECONDS) return { ...original, reason: 'long' };

  const frame = Math.round(sampleRate * 0.02);
  const levels = measure(channels, frame);
  const edgeFrames = Math.min(12, Math.floor(levels.length / 6));
  const head = levels.slice(0, edgeFrames);
  const tail = levels.slice(-edgeFrames);
  const headFloor = quantile(head, 0.5);
  const tailFloor = quantile(tail, 0.5);
  const floor = Math.min(headFloor, tailFloor);
  const core = quantile(levels, 0.94);
  const threshold = Math.max(0.004, floor * 2.8, core * 0.06);
  const minCore = Math.max(0.012, floor * 4);
  const sparse = core < minCore;
  const activityGate = sparse ? minCore : threshold;
  const span = activitySpan(levels, activityGate);
  const shortInput = length < sampleRate * 1.25;
  // Without a quiet shoulder the edge estimate may be actual speech. It must
  // never authorize a gain, but still allow continuous speech to pass the hint.
  const gate = span ? activityGate : Math.max(0.004, core * 0.06);
  const voice = voicing(channels, sampleRate, frame, span || [0, levels.length], levels, gate);
  original.emptyVoiceWarning = !voice.enough;
  if (length < sampleRate * 0.9 || !span) {
    return { ...original, reason: shortInput ? 'short' : 'uncertain' };
  }

  const quietHead = stationary(head, threshold, headFloor) && span[0] >= edgeFrames;
  const quietTail = stationary(tail, threshold, tailFloor) && span[1] <= levels.length - edgeFrames;
  const start = quietHead ? Math.max(0, (span[0] - 12) * frame) : 0;
  const end = quietTail ? Math.min(length, (span[1] + 14) * frame) : length;
  const trimStart = start >= sampleRate * 0.14 ? start : 0;
  const trimEnd = length - end >= sampleRate * 0.14 ? end : length;
  // A weak onset, final release or separate click outside the protected
  // margins must never disappear into the estimated stationary floor.
  const safeStart = trimStart === 0
    || stationary(levels.slice(0, trimStart / frame), threshold, headFloor);
  const safeEnd = trimEnd === length
    || stationary(levels.slice(trimEnd / frame), threshold, tailFloor);
  if (!safeStart || !safeEnd) return { ...original, reason: 'uncertain' };
  if (shortInput || sparse || trimEnd - trimStart < sampleRate) {
    const shortVoice = quietHead && quietTail && (span[1] - span[0]) * frame < sampleRate
      && voice.sustained;
    if (!shortVoice) return { ...original, reason: shortInput ? 'short' : 'uncertain' };
  }

  const trimmed = trimStart > 0 || trimEnd < length;
  const denoised = quietHead && quietTail && floor >= 0.002
    && Math.max(headFloor, tailFloor) / floor <= 1.65;
  const mayLift = voice.enough && quietHead && quietTail;
  if (!trimmed && !denoised && !mayLift) return { ...original, reason: 'unchanged' };
  if (44 + (trimEnd - trimStart) * channels.length * 2 > MAX_AUDIO_BYTES) {
    return { ...original, reason: 'size' };
  }
  const edgeSize = edgeFrames * frame;
  const shoulder = { edges: [edgeSize, length - edgeSize], frames: 2 * edgeSize };
  const processed = channels.map((channel) => (denoised
    ? reduceNoise(channel, sampleRate, shoulder, trimStart, trimEnd)
    : channel.slice(trimStart, trimEnd)));
  const normalized = mayLift
    && liftQuietVoice(processed, frame, threshold, Math.max(headFloor, tailFloor));
  if (!trimmed && !denoised && !normalized) return { ...original, reason: 'unchanged' };
  return {
    channels: processed,
    sampleRate,
    changed: true,
    denoised,
    normalized,
    emptyVoiceWarning: original.emptyVoiceWarning,
    removedMs: Math.round(((length - trimEnd + trimStart) * 1000) / sampleRate),
  };
}

function tag(view, offset, value) {
  for (let i = 0; i < value.length; i += 1) view.setUint8(offset + i, value.charCodeAt(i));
}

export function encodeWave(channels, sampleRate) {
  const channelCount = channels.length;
  const { length } = channels[0];
  const size = length * channelCount * 2;
  const view = new DataView(new ArrayBuffer(44 + size));
  tag(view, 0, 'RIFF');
  view.setUint32(4, 36 + size, true);
  tag(view, 8, 'WAVEfmt ');
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, channelCount, true);
  view.setUint32(24, sampleRate, true);
  view.setUint32(28, sampleRate * channelCount * 2, true);
  view.setUint16(32, channelCount * 2, true);
  view.setUint16(34, 16, true);
  tag(view, 36, 'data');
  view.setUint32(40, size, true);
  for (let index = 0; index < length; index += 1) {
    channels.forEach((channel, number) => {
      const sample = Math.max(-1, Math.min(1, channel[index]));
      view.setInt16(44 + ((index * channelCount + number) * 2), Math.round(sample * 32767), true);
    });
  }
  return view.buffer;
}

export function decodePCM16Wave(bytes) {
  const view = new DataView(bytes);
  if (view.byteLength < 44 || view.getUint32(0) !== 0x52494646
    || view.getUint32(8) !== 0x57415645) return null;
  let format;
  let data;
  for (let offset = 12; offset + 8 <= view.byteLength;) {
    const id = view.getUint32(offset);
    const size = view.getUint32(offset + 4, true);
    const content = offset + 8;
    if (content + size > view.byteLength) return null;
    if (id === 0x666d7420 && size >= 16) format = content;
    if (id === 0x64617461) data = { start: content, size };
    offset = content + size + (size % 2);
  }
  if (!format || !data || view.getUint16(format, true) !== 1
    || view.getUint16(format + 14, true) !== 16) return null;
  const count = view.getUint16(format + 2, true);
  const sampleRate = view.getUint32(format + 4, true);
  if (count < 1 || count > 2 || sampleRate < 8000 || sampleRate > 96000) return null;
  const length = Math.floor(data.size / (count * 2));
  if (length > sampleRate * MAX_PROCESS_SECONDS) {
    return { reason: 'long', originalDurationMs: Math.round((length * 1000) / sampleRate) };
  }
  const channels = Array.from({ length: count }, () => new Float32Array(length));
  for (let index = 0; index < length; index += 1) {
    for (let number = 0; number < count; number += 1) {
      channels[number][index] = view.getInt16(data.start + ((index * count + number) * 2), true)
        / 32768;
    }
  }
  return { channels, sampleRate };
}
