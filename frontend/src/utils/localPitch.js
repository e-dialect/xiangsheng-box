export const pitchFrameSize = (rate) => Math.round(rate * 0.04);

// A 40 ms mono frame, with local DC removal. Keep the earliest strong peak
// near the best correlation so harmonics don't cause frequent octave jumps.
export function framePitch(samples, rate = 16000) {
  const size = pitchFrameSize(rate);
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

// Each take is centered independently. This trace conveys relative changes
// only. It has neither a calibrated register nor aligned syllable boundaries.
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
