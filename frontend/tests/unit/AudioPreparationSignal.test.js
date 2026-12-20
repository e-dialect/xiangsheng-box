import { describe, expect, it } from 'vitest';
import { decodePCM16Wave, encodeWave, prepareSignal } from '@/pages/recordings/services/audioPreparationSignal';

const rate = 16000;
const tone = (frequency, time) => Math.sin(2 * Math.PI * frequency * time);
function signal(seconds, sample) {
  const length = Math.round(seconds * rate);
  return Float32Array.from({ length }, (_, index) => sample(index / rate));
}
function rms(samples) {
  return Math.sqrt(samples.reduce((sum, sample) => sum + sample ** 2, 0) / samples.length);
}

describe('local recording preparation', () => {
  it.each([[0.65, 0.34], [0.44, 0.2], [4, 0.18]])(
    'keeps protective margins around a %s-second padded single syllable',
    (padding, duration) => {
      const input = signal(2 * padding + duration, (time) => {
        if (time >= padding && time <= padding + duration) return 0.24 * tone(195, time);
        if (time > padding - 0.09 && time < padding + duration + 0.12) {
          return 0.003 * tone(3400, time);
        }
        return 0.001 * tone(83, time);
      });
      const result = prepareSignal([input], rate);
      expect(result.changed).toBe(true);
      expect(result.denoised).toBe(false);
      expect(result.removedMs).toBeGreaterThan(140);
      const output = result.channels[0];
      const firstVoiced = output.findIndex((sample) => Math.abs(sample) > 0.1);
      const before = input.findIndex((sample) => Math.abs(sample) > 0.1) - firstVoiced;
      expect(firstVoiced / rate).toBeGreaterThanOrEqual(0.24);
      expect(output.length / rate - firstVoiced / rate - duration).toBeGreaterThanOrEqual(0.28);
      expect(output).toEqual(input.slice(before, before + output.length));
    },
  );

  it('keeps an isolated broadband burst or click and weak material unchanged', () => {
    let seed = 13;
    const burst = signal(1.65, (time) => {
      seed = (seed * 1664525 + 1013904223) % (2 ** 32);
      return time > 0.65 && time < 0.87 ? 0.5 * (seed / 2 ** 32 - 0.5) : 0;
    });
    const click = signal(2, (time) => (time > 1 && time < 1.012 ? 0.7 : 0));
    const weak = signal(2, (time) => (time > 0.7 && time < 0.97 ? 0.009 * tone(182, time) : 0));
    [burst, click, weak].forEach((input) => {
      expect(prepareSignal([input], rate)).toMatchObject({ changed: false, reason: 'uncertain' });
    });
  });

  it.each(['release', 'click'])('retains a distant faint release or final click (%s)', (edge) => {
    const input = signal(1.873, (time) => {
      if (time > 0.65 && time < 0.96) return 0.26 * tone(182, time);
      if (edge === 'release' && time > 1.39 && time < 1.45) return 0.006 * tone(3350, time);
      if (edge === 'click' && time > 1.87) return 0.19;
      return 0;
    });
    const output = prepareSignal([input], rate).channels[0];
    expect(output.slice(-Math.round(0.55 * rate))).toEqual(input.slice(-Math.round(0.55 * rate)));
  });

  it('trims only the edges, retains pauses and keeps weak onsets and tails near the speech', () => {
    const input = signal(5, (time) => {
      if ((time > 1 && time < 1.7) || (time > 2.6 && time < 3.3)) return 0.28 * tone(150, time);
      if ((time > 0.84 && time < 0.98) || (time > 3.31 && time < 3.43)) {
        return 0.012 * tone(3450, time);
      }
      return 0;
    });
    const result = prepareSignal([input], rate);
    expect(result.changed).toBe(true);
    expect(result.denoised).toBe(false);
    expect(result.removedMs).toBeGreaterThan(1800);
    const [output] = result.channels;
    expect(output.length / rate).toBeGreaterThan(2.7);
    expect(rms(output.slice(Math.round(rate * 1.03), Math.round(rate * 1.7)))).toBeLessThan(0.001);
    expect(output.some((value) => Math.abs(value) > 0.011 && Math.abs(value) <= 0.012)).toBe(true);
    expect(input.length).toBe(rate * 5);
  });

  it('gently attenuates stable background during pauses while leaving a strong voice nearly intact', () => {
    const input = signal(4, (time) => {
      const background = 0.012 * tone(83, time) + 0.002 * tone(3901, time);
      const voice = (time > 0.7 && time < 1.25) || (time > 2.0 && time < 3.25);
      return background + (voice ? 0.24 * tone(174, time) + 0.06 * tone(512, time) : 0);
    });
    const result = prepareSignal([input], rate);
    expect(result.changed).toBe(true);
    expect(result.denoised).toBe(true);
    const offset = result.removedMs / 1000 / 2;
    const [output] = result.channels;
    const at = (seconds) => Math.round((seconds - offset) * rate);
    const pause = output.slice(at(1.52), at(1.64));
    const voice = output.slice(at(2.35), at(2.65));
    expect(rms(pause)).toBeLessThan(0.008);
    expect(rms(voice)).toBeGreaterThan(0.16);
  });

  it('leaves short, quiet and consistently noisy material whole', () => {
    const short = signal(1.1, (time) => 0.2 * tone(170, time));
    const quiet = signal(3, () => 0);
    const noisy = signal(3, (time) => 0.15 * tone(172, time) + 0.12 * tone(1290, time));
    expect(prepareSignal([short], rate)).toMatchObject({ changed: false, reason: 'short' });
    expect(prepareSignal([quiet], rate)).toMatchObject({ changed: false, reason: 'uncertain' });
    expect(prepareSignal([noisy], rate)).toMatchObject({ changed: false, reason: 'uncertain' });
  });

  it('round-trips a bounded PCM16 WAV and preserves stereo channels independently', () => {
    const left = Float32Array.of(0.11, -0.22, 0.91, -0.55);
    const right = Float32Array.of(-0.81, 0.32, -0.32, 0.65);
    const bytes = encodeWave([left, right], rate);
    const decoded = decodePCM16Wave(bytes);
    expect(decoded.sampleRate).toBe(rate);
    expect(decoded.channels).toHaveLength(2);
    decoded.channels.forEach((channel, index) => {
      [...channel].forEach((sample, frame) => {
        expect(sample).toBeCloseTo([left, right][index][frame], 4);
      });
    });
    expect(decodePCM16Wave(bytes.slice(0, 48))).toBeNull();
  });
});
