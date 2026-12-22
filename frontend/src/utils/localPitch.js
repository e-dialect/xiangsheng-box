import { pitchAt } from './rubyTone';

// A 40 ms mono frame, with local DC removal. Keep the earliest strong peak
// near the best correlation so harmonics don't cause frequent octave jumps.
export function framePitch(samples, rate = 16000) {
  const size = Math.round(rate * 0.04);
  if (samples.length < size) return null;
  const frame = samples.subarray(samples.length - size);
  const mean = frame.reduce((sum, sample) => sum + sample, 0) / size;
  const energy = frame.reduce((sum, sample) => sum + (sample - mean) ** 2, 0);
  if (energy < size * 0.003 ** 2) return null;
  const min = Math.floor(rate / 500);
  const max = Math.ceil(rate / 70);
  const scores = new Float32Array(max + 2);
  for (let lag = min - 1; lag <= max + 1; lag += 1) {
    let cross = 0;
    let power = 0;
    for (let i = lag; i < size; i += 1) {
      const left = frame[i] - mean;
      const right = frame[i - lag] - mean;
      cross += 2 * left * right;
      power += left * left + right * right;
    }
    scores[lag] = power ? cross / power : 0;
  }
  const threshold = Math.max(0.75, Math.max(...scores) * 0.95);
  for (let lag = min; lag <= max; lag += 1) {
    if (scores[lag] >= threshold && scores[lag] > scores[lag - 1]
        && scores[lag] >= scores[lag + 1]) return rate / lag;
  }
  return null;
}

export function pitchTrace(samples) {
  const first = samples.findIndex(Boolean);
  if (first === -1) return [];
  const segment = samples.slice(first, samples.length - [...samples].reverse().findIndex(Boolean));
  const voiced = segment.filter(Boolean).map(Math.log2);
  if (voiced.length < 6) return [];
  const low = Math.min(...voiced);
  const high = Math.max(...voiced);
  const middle = (low + high) / 2;
  return segment.map((value) => (value
    ? 3 + (4 * (Math.log2(value) - middle)) / Math.max(0.45, high - low) : null));
}

export function pitchFeedback(trace, columns) {
  if (!trace.length) return '没听清稳定的音高，请靠近麦克风再试。';
  if (columns.some((row) => !row.surfaceTone.length)) return '实读调值不全，仅展示你的音高。';
  const errors = columns.map(() => []);
  trace.forEach((value, index) => {
    if (!value) return;
    const position = ((index + 0.5) / trace.length) * columns.length;
    const i = Math.floor(position);
    const expected = pitchAt(columns[i].surfaceTone, position - i);
    errors[i].push(Math.abs(value - expected));
  });
  if (errors.some((row) => row.length < 3)) return '可比的发声片段太少，再试一次吧。';
  const all = errors.flat();
  return all.reduce((sum, value) => sum + value, 0) / all.length < 1
    ? '音高走向接近，再听听细节吧。' : '音高走向有些不同，听完再试吧。';
}
