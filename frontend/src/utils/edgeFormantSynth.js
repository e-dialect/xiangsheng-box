import audioPlayer from '@/services/audioPlayer';
import {
  onExternalStop, playManaged, reservePlayback, stopManagedAudio,
} from '@/utils/audio';

// Mirrors localtools/accent_formants.py. These targets illustrate articulation,
// and are neither speaker measurements nor a model for predicting new readings.
const RATE = 16000;
const { PI } = Math;
const FORMANTS = {
  i: [285, 2290, 3030],
  y: [300, 1760, 2380],
  e: [420, 2060, 2810],
  ø: [425, 1510, 2220],
  ɛ: [580, 1850, 2630],
  œ: [570, 1430, 2250],
  æ: [720, 1730, 2520],
  a: [790, 1390, 2520],
  ɑ: [735, 1100, 2440],
  ɒ: [665, 980, 2380],
  ɔ: [535, 950, 2410],
  o: [440, 880, 2380],
  u: [310, 790, 2270],
  ə: [485, 1430, 2490],
  ɐ: [640, 1410, 2500],
  ɤ: [440, 1190, 2380],
  ŋ: [260, 1050, 2050],
  m: [250, 910, 1970],
};
const LOCUS = {
  p: 820, b: 820, m: 920, t: 1750, n: 1650, l: 1400, k: 1900, ɡ: 1900, ŋ: 1650,
};
const ENDING = {
  ŋ: 1450, n: 1740, m: 900, p: 820, t: 1740, k: 1900,
};
const CENTERS = {
  ɬ: 3170,
  θ: 5210,
  s: 6070,
  z: 5340,
  h: 1460,
  β: 960,
  ɣ: 1350,
  p: 1020,
  b: 1020,
  t: 3810,
  d: 3810,
  k: 2040,
  ɡ: 2040,
};
const SYLLABLE = /^(tsʰ?|[ptk]ʰ?|[hmnŋlɬθβszɣbdɡ])?((?:[iyeøɛœæaɑɒɔouəɐɤ]\u0303?){1,3}|[ŋm][\u030d\u0329]?)([ŋmnʔptk]?)([1-5]{1,3})$/u;

function invalid() {
  throw new Error('含暂未建模的音段或调值');
}

export function normalizeIpa(ipa) {
  if (typeof ipa !== 'string') invalid();
  return ipa.normalize('NFC')
    .replace(/[¹²³⁴⁵]/gu, (c) => '12345'['¹²³⁴⁵'.indexOf(c)])
    .replace(/([1-5])(?=[^1-5\s])/gu, '$1 ')
    .replace(/(^|\s)[ØǾ](?=\S)/gu, '$1')
    .replace(/ʦ/gu, 'ts')
    .replace(/(ts|[ptk])h/gu, '$1ʰ')
    .trim()
    .replace(/\s+/gu, ' ');
}

export function parseIpa(ipa) {
  const parts = normalizeIpa(ipa).normalize('NFD').split(' ');
  if (parts.length > 12) invalid();
  return parts.map((part) => {
    const match = SYLLABLE.exec(part);
    if (!match) invalid();
    const [, onset = '', nucleus, coda, tone] = match;
    return {
      onset, nucleus, coda, tone,
    };
  });
}

function seededRandom() {
  let seed = 20261215;
  return () => {
    seed = (1664525 * seed + 1013904223) % 4294967296;
    return (seed + 0.5) / 4294967296;
  };
}

// Gaussian noise (Box–Muller), then two cascaded constant-peak bandpasses.
// Direct form II, b1=0, b2=-b0. Normalize RMS after filtering.
function frication(random, length, center, width) {
  const out = new Float32Array(length);
  for (let i = 0; i < length; i += 2) {
    const radius = Math.sqrt(-2 * Math.log(random()));
    const angle = 2 * PI * random();
    out[i] = radius * Math.cos(angle);
    out[i + 1] = radius * Math.sin(angle);
  }
  const omega = (2 * PI * center) / RATE;
  const alpha = (Math.sin(omega) * width) / center;
  const b0 = alpha / (1 + alpha);
  const a1 = (-2 * Math.cos(omega)) / (1 + alpha);
  const a2 = (1 - alpha) / (1 + alpha);
  for (let pass = 0; pass < 2; pass += 1) {
    let last = 0;
    let older = 0;
    for (let i = 0; i < length; i += 1) {
      const sample = out[i] - a1 * last - a2 * older;
      out[i] = b0 * (sample - older);
      older = last;
      last = sample;
    }
  }
  let energy = 0;
  for (let i = 0; i < length; i += 1) energy += out[i] ** 2;
  const rms = Math.max(0.001, Math.sqrt(energy / length));
  for (let i = 0; i < length; i += 1) out[i] /= rms;
  return out;
}

function pitch(level) {
  return 105 * 2 ** ((level - 1) * 0.2);
}

function consonant({ onset, tone, nucleus }, random) {
  let center = CENTERS[onset[0]];
  let duration = 0.083;
  if (onset.startsWith('ts')) {
    center = 5940;
    duration = 0.064;
  } else if (/^[ptkbdɡ]/u.test(onset)) duration = 0.013;
  const hiss = frication(random, Math.round(RATE * duration), center, center > 2500 ? 950 : 560);
  const voiced = /[βɣzbdɡ]/u.test(onset);
  const delta = (2 * PI * pitch(Number(tone[0]))) / RATE;
  for (let i = 0; i < hiss.length; i += 1) {
    const env = Math.sin((PI * i) / (hiss.length - 1)) ** 0.7;
    hiss[i] = (0.15 * hiss[i] + (voiced ? 0.09 * Math.sin(delta * i) : 0)) * env;
  }
  if (!onset.includes('ʰ')) return [hiss];
  const breath = frication(random, RATE * 0.052, FORMANTS[nucleus[0]][1], 1000);
  for (let i = 0; i < breath.length; i += 1) {
    breath[i] *= 0.12 * Math.sin((PI * i) / (breath.length - 1)) ** 2;
  }
  return [hiss, breath];
}

function clip(x) { return Math.max(0, Math.min(1, x)); }

function mix(a, b, x) { return a + (b - a) * x; }

function ring(hz, bandwidth, t) {
  return Math.sin(2 * PI * hz * t) * Math.exp(-PI * bandwidth * t);
}

function vowel({
  onset, nucleus, coda, tone,
}, connected) {
  const nuclei = nucleus.match(/[^\u0303\u030d\u0329]\u0303?/gu);
  const targets = nuclei.map((v) => FORMANTS[v[0]]);
  const nasals = nuclei.map((v) => Number(/(?:[mŋ]|\u0303)/u.test(v)));
  const checked = /[ʔptk]/u.test(coda);
  const duration = (checked ? 0.135 : 0.27) * (connected ? 0.84 : 1) + 0.02 * (nuclei.length - 1);
  const out = new Float32Array(Math.round(RATE * duration));
  const levels = Array.from(tone, Number);
  const last = levels.length - 1;
  const flat = levels.every((v) => v === levels[0]) ? pitch(levels[0]) : 0;
  const nasalStart = /[nmŋ]/u.test(onset);
  const nasalEnd = /[nmŋ]/u.test(coda);
  const locus = LOCUS[onset[0]];
  const ending = ENDING[coda];
  let phase = 0;
  for (let i = 0; i < out.length; i += 1) {
    const x = i / (out.length - 1);
    const pos = x * last;
    const index = pos > 1 ? 1 : 0;
    const f0 = flat || pitch(mix(levels[index], levels[index + 1], pos - index));
    phase += f0 / RATE;
    const t = (phase - Math.floor(phase)) / f0;
    let f1 = targets[0][0];
    let f2 = targets[0][1];
    let f3 = targets[0][2];
    let nasal = nasals[0];
    if (targets.length > 1) {
      const anchor = clip((x - 0.12) / 0.74) * (targets.length - 1);
      const left = anchor > 1 ? 1 : 0;
      const fraction = anchor - left;
      const a = targets[left];
      const b = targets[left + 1];
      f1 = mix(a[0], b[0], fraction);
      f2 = mix(a[1], b[1], fraction);
      f3 = mix(a[2], b[2], fraction);
      nasal = mix(nasals[left], nasals[left + 1], fraction);
    }
    if (nasalStart) nasal = Math.max(nasal, 1 - x * 5);
    if (nasalEnd) nasal = Math.max(nasal, clip((x - 0.67) / 0.2));
    if (locus) f2 = mix(f2, locus, Math.exp(-x * 22) * 0.65);
    if (ending) f2 = mix(f2, ending, clip((x - 0.68) * 2.8));
    const damping = 40 * nasal;
    const upper = 0.55 * ring(f2, 111 + damping, t) + 0.27 * ring(f3, 158 + damping, t);
    let signal = ring(f1, 83 + damping, t) * (1 - 0.48 * nasal) + upper * (1 - 0.28 * nasal);
    if (nasal) signal += nasal * 0.45 * Math.sin(2 * PI * 260 * t) * Math.exp(-220 * t);
    let env = clip(x * 17) * clip((1 - x) * (checked ? 54 : 7)) * (0.95 - 0.3 * x);
    if (nasalStart || onset === 'l') env *= 0.35 + 0.65 * clip(x * 7);
    out[i] = signal * env;
  }
  return out;
}

function wav(pieces) {
  const size = pieces.reduce((sum, part) => sum + 2 * part.length, 0);
  const bytes = new Uint8Array(44 + size);
  const view = new DataView(bytes.buffer);
  bytes.set(Array.from('RIFF    WAVEfmt ', (c) => c.charCodeAt(0)));
  bytes.set(Array.from('data', (c) => c.charCodeAt(0)), 36);
  view.setUint32(4, size + 36, true);
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, RATE, true);
  view.setUint32(28, RATE * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  view.setUint32(40, size, true);
  let peak = 0.001;
  pieces.forEach((part) => {
    for (let i = 0; i < part.length; i += 1) peak = Math.max(peak, Math.abs(part[i]));
  });
  let offset = 44;
  const scale = 24000 / peak;
  pieces.forEach((part) => {
    for (let i = 0; i < part.length; i += 1) {
      view.setInt16(offset, Math.round(part[i] * scale), true);
      offset += 2;
    }
  });
  return bytes;
}

export function synthesizeIpaWavBytes(ipa, { connected = false } = {}) {
  const random = seededRandom();
  const pieces = [];
  parseIpa(ipa).forEach((unit, i) => {
    if (i) pieces.push(new Float32Array(RATE * (connected ? 0.012 : 0.12)));
    if (unit.onset && !/[lmnŋ]/u.test(unit.onset)) pieces.push(...consonant(unit, random));
    pieces.push(vowel(unit, connected));
  });
  return wav(pieces);
}

let current;
let slot = 0;

/* global wx */
function referenceSource(bytes) {
  // #ifdef H5
  if (typeof URL !== 'undefined' && URL.createObjectURL && typeof Blob !== 'undefined') {
    const url = URL.createObjectURL(new Blob([bytes], { type: 'audio/wav' }));
    return { src: url, release: () => URL.revokeObjectURL(url) };
  }
  // #endif
  // #ifndef H5
  // Synchronous writes serialize rapid taps and prevent late writes from
  // overwriting a new clip. Each fixed slot stays strictly below 32 KiB.
  const root = typeof wx !== 'undefined' && wx.env?.USER_DATA_PATH;
  const fs = uni.getFileSystemManager?.();
  if (root && fs?.writeFileSync && bytes.byteLength < 32768) {
    slot = 1 - slot;
    const path = `${root}/xsb-edge-ref-${slot}.wav`;
    fs.writeFileSync(path, bytes.buffer);
    return { src: path };
  }
  // #endif
  return null;
}

export function stopEdgeReference(uid) {
  if (!current || (uid !== undefined && current.uid !== uid)) return;
  const session = current;
  current = null;
  session.unreserve?.();
  session.unsubscribe?.();
  try {
    if (session.handle) stopManagedAudio(session.handle);
  } finally {
    session.release?.();
  }
}

export function playEdgeReference(uid, ipa, options = {}) {
  audioPlayer.stop();
  stopEdgeReference();
  const session = { uid };
  current = session;
  const finish = (failed = false) => {
    if (current !== session) return;
    stopEdgeReference(uid);
    if (failed) options.onUnavailable?.();
  };
  try {
    session.unreserve = reservePlayback(() => finish());
    const media = referenceSource(synthesizeIpaWavBytes(ipa, options));
    if (!media) return finish(true);
    session.release = media.release;
    session.unreserve();
    session.unsubscribe = onExternalStop((handle) => {
      if (session.handle === handle) finish();
    });
    session.handle = playManaged(media.src, {
      onEnded: () => finish(),
      onError: () => finish(true),
    });
    if (!session.handle) finish(true);
  } catch {
    finish(true);
  }
  return undefined;
}
