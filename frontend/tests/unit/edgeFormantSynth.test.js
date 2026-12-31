import { loadavg, cpus } from 'node:os';
import { afterEach, describe, expect, it, vi } from 'vitest';
import audioPlayer from '@/services/audioPlayer';
import {
  onExternalStop, playManaged, reservePlayback, stopManagedAudio,
} from '@/utils/audio';
import {
  normalizeIpa, parseIpa, playEdgeReference, stopEdgeReference, synthesizeIpaWavBytes as synth,
} from '@/utils/edgeFormantSynth';

vi.mock('@/services/audioPlayer', () => ({ default: { stop: vi.fn() } }));
vi.mock('@/utils/audio', () => ({
  onExternalStop: vi.fn(() => vi.fn()),
  playManaged: vi.fn((src) => ({ src })),
  reservePlayback: vi.fn(() => vi.fn()),
  stopManagedAudio: vi.fn(),
}));

const examples = ['ty533', 'ti54', 'tu533', 'θiŋ533', 'ɬiŋ544', 'mĩã24', 'iʔ4', 'tsʰi453'];

function samples(ipa) {
  return new Int16Array(synth(ipa).buffer, 44);
}

// Estimate pulse spacing using lagged squared differences, ignoring attack and release.
function frequency(ipa) {
  const pcm = samples(ipa);
  let best = Infinity;
  let lag = 0;
  for (let d = 80; d <= 160; d += 1) {
    let error = 0;
    for (let i = 500; i < 3400; i += 1) error += (pcm[i] - pcm[i + d]) ** 2;
    if (error < best) {
      best = error;
      lag = d;
    }
  }
  return 16000 / lag;
}

describe('edge reference sounds', () => {
  it.each(examples)('encodes deterministic bounded mono PCM for %s', (ipa) => {
    const bytes = synth(ipa);
    const view = new DataView(bytes.buffer);
    expect(String.fromCharCode(...bytes.slice(0, 4))).toBe('RIFF');
    expect(String.fromCharCode(...bytes.slice(8, 16))).toBe('WAVEfmt ');
    expect(view.getUint32(4, true)).toBe(bytes.length - 8);
    expect(view.getUint16(20, true)).toBe(1);
    expect(view.getUint16(22, true)).toBe(1);
    expect(view.getUint32(24, true)).toBe(16000);
    expect(view.getUint16(34, true)).toBe(16);
    expect(view.getUint32(40, true)).toBe(bytes.length - 44);
    const pcm = new Int16Array(bytes.buffer, 44);
    expect(pcm.reduce((peak, v) => Math.max(peak, Math.abs(v)), 0)).toBe(24000);
    const repeat = synth(ipa);
    expect(repeat.length === bytes.length && repeat.every((v, i) => v === bytes[i])).toBe(true);
  });

  it('normalizes notational variants without dropping nasal features', () => {
    expect(normalizeIpa(' Øi⁴Ǿa¹³  ʦhi⁵³³ kha2 ')).toBe('i4 a13 tsʰi533 kʰa2');
    expect(parseIpa('mĩã24')).toEqual(parseIpa('mi\u0303a\u030324'));
    expect(parseIpa('m̩3 ŋ̍4')).toHaveLength(2);
    const plain = samples('mia24');
    expect(samples('mĩã24').some((v, i) => v !== plain[i])).toBe(true);
  });

  it('retains checked closure, pitch levels, contour and connected timing', () => {
    expect(samples('iʔ4').length).toBe(2160);
    expect(samples('iʔ4').length).toBeLessThan(samples('ti54').length / 2);
    expect(samples('a55').length).toBe(4320);
    expect(frequency('a55')).toBeCloseTo(183, -1);
    expect(frequency('a11')).toBeCloseTo(105, 0);
    const rising = samples('a13');
    expect(samples('a453').some((v, i) => v !== rising[i])).toBe(true);
    expect(synth('a13 a11', { connected: true }).length).toBeLessThan(synth('a13 a11').length);
  });

  it.each(['', null, 'xyz999', 'a5?', 'Ø', 'a5 Ø', 'a2222', 'a2'.repeat(13)])(
    'rejects %s', (ipa) => expect(() => synth(ipa)).toThrow('含暂未建模的音段或调值'),
  );

  it('measures the full single-syllable render including WAV encoding', () => {
    examples.forEach((ipa) => synth(ipa));
    const wall = [];
    const cpu = [];
    for (let i = 0; i < 80; i += 1) {
      const start = performance.now();
      const usage = process.threadCpuUsage?.();
      synth(examples[i % examples.length]);
      if (usage) {
        const delta = process.threadCpuUsage(usage);
        cpu.push((delta.user + delta.system) / 1000);
      }
      wall.push(performance.now() - start);
    }
    const summarize = (values) => {
      values.sort((a, b) => a - b);
      return { p50: values[39], p95: values[75], max: values[79] };
    };
    const elapsed = summarize(wall);
    const compute = cpu.length ? summarize(cpu) : elapsed;
    console.info('edge reference ms', {
      processor: cpus()[0].model, load: loadavg(), n: wall.length,
      elapsed, threadCpu: cpu.length ? compute : 'unavailable',
    });
    // Shared CI can preempt the worker for many ms. Check thread cost here
    // and enforce the separate wall-clock budget on a dedicated benchmark run.
    expect(compute.p50).toBeLessThan(3);
    expect(compute.p95).toBeLessThanOrEqual(8);
    if (process.env.EDGE_STRICT_TIMING === '1') {
      expect(elapsed.p50).toBeLessThan(3);
      expect(elapsed.max).toBeLessThanOrEqual(8);
    }
  });
});

describe('playback ownership', () => {
  afterEach(() => {
    stopEdgeReference();
    vi.unstubAllGlobals();
  });

  it('releases each blob on end, failure, stop, replacement and external interruption', () => {
    const revokeObjectURL = vi.fn();
    const createObjectURL = vi.fn(() => 'blob:sample');
    vi.stubGlobal('URL', { createObjectURL, revokeObjectURL });
    const onUnavailable = vi.fn();
    const play = () => playEdgeReference('edge', 'ty533', { onUnavailable });
    play();
    expect(audioPlayer.stop).toHaveBeenCalledOnce();
    expect(reservePlayback).toHaveBeenCalledOnce();
    expect(reservePlayback.mock.results[0].value).toHaveBeenCalledOnce();
    expect(createObjectURL.mock.calls[0][0].type).toBe('audio/wav');
    playManaged.mock.calls[0][1].onEnded();
    play();
    playManaged.mock.calls[1][1].onError();
    expect(onUnavailable).toHaveBeenCalledOnce();
    play();
    stopEdgeReference('unrelated');
    expect(revokeObjectURL).toHaveBeenCalledTimes(2);
    stopEdgeReference('edge');
    play();
    play();
    playManaged.mock.calls[3][1].onError();
    expect(onUnavailable).toHaveBeenCalledOnce();
    onExternalStop.mock.calls[4][0](playManaged.mock.results[4].value);
    expect(stopManagedAudio).toHaveBeenCalledTimes(5);
    expect(revokeObjectURL).toHaveBeenCalledTimes(5);
  });

  it('overwrites two bounded WeChat slots and degrades silently on failure', () => {
    const files = new Map();
    const writeFileSync = vi.fn((path, buffer) => files.set(path, buffer.byteLength));
    vi.stubGlobal('URL', {});
    vi.stubGlobal('wx', { env: { USER_DATA_PATH: '/sandbox' } });
    vi.stubGlobal('uni', { getFileSystemManager: () => ({ writeFileSync }) });
    const onUnavailable = vi.fn();
    const play = (ipa) => playEdgeReference('edge', ipa, { onUnavailable });
    examples.forEach(play);
    expect([...files.keys()].sort()).toEqual(['/sandbox/xsb-edge-ref-0.wav', '/sandbox/xsb-edge-ref-1.wav']);
    expect([...files.values()].reduce((a, b) => a + b)).toBeLessThan(65536);
    expect(writeFileSync).toHaveBeenCalledTimes(examples.length);
    play('a5'.repeat(12));
    writeFileSync.mockImplementationOnce(() => { throw new Error('permission'); });
    play('i4');
    vi.stubGlobal('uni', {});
    play('i4');
    expect(onUnavailable).toHaveBeenCalledTimes(3);
    expect(playManaged).toHaveBeenCalledTimes(examples.length);
  });
});
