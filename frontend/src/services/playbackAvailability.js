import rawRequest from '@/utils/rawRequest';
import { checkSpeechPlan } from './citySpeech';
import { matchesSpeechPlan, speechSource } from './audioPlayer';

// Store short-lived verdicts only. Never cache a media URL, audio data or a
// user's access grant. Playback still checks the recording and requested IPA.
const verdicts = new Map();
const queue = [];
let running = 0;
function pump() {
  const release = () => { running -= 1; pump(); };
  while (running < 4 && queue.length) {
    const task = queue.shift();
    running += 1;
    task().finally(release);
  }
}

function schedule(task) {
  return new Promise((resolve) => {
    queue.push(async () => {
      try { resolve(await task()); } catch { resolve(false); }
    });
    pump();
  });
}

function cached(key, probe) {
  const item = verdicts.get(key);
  if (item && (!item.until || item.until > Date.now())) return item.result;
  const entry = {};
  entry.result = probe().then((available) => {
    entry.until = Date.now() + (available && available !== 'unavailable' ? 45000 : 8000);
    return available;
  });
  verdicts.delete(key);
  verdicts.set(key, entry);
  if (verdicts.size > 160) verdicts.delete(verdicts.keys().next().value);
  return entry.result;
}

let batch = [];
function flushRecordings() {
  const group = batch;
  batch = [];
  while (group.length) {
    const part = group.splice(0, 50);
    schedule(() => rawRequest.get('/recordings/playable/', {
      ids: part.map((item) => item.id).join(','),
    }, { auth: false, loading: false })).then((data) => {
      const ids = new Set(Array.isArray(data?.ids) ? data.ids.map(String) : []);
      part.forEach(({ id, resolve }) => resolve(ids.has(id)));
    });
  }
}

export function canPlayRecording(recordingId) {
  const id = String(recordingId);
  if (!/^[1-9]\d*$/u.test(id)) return Promise.resolve(false);
  return cached(`clip:${id}`, () => new Promise((resolve) => {
    if (!batch.length) Promise.resolve().then(flushRecordings);
    batch.push({ id, resolve });
  }));
}

function speechKey({ site, args, normalizeLegacyIpa }) {
  return JSON.stringify([site?.id, site?.dialect_code, args, normalizeLegacyIpa]);
}

async function verifiedSpeech(payload) {
  const plan = speechSource(payload);
  if (!plan) return false;
  const { site, args } = plan;
  const verdict = await cached(speechKey(plan), () => schedule(async () => {
    const data = await checkSpeechPlan(site, args);
    if (data?.supported === false && ['missing', 'mismatch'].includes(data.reason)) {
      return 'unavailable';
    }
    if (data?.supported !== true || !matchesSpeechPlan(data, plan)) return false;
    return {
      checkedIpa: data.ipa,
      checkedCityIpa: site ? '' : data.city_ipa || '',
      ...(!site && data.reading_strategy === 'whole_word' ? { wholeWord: true } : {}),
      ...(!site && data.literary_fallback?.length
        ? { literaryFallback: true, ruleConnected: Boolean(data.connected_rule) } : {}),
    };
  }));
  // A conflicting book reference is terminal. A genuine inventory miss
  // can still offer a separate, checked citation reading.
  if (verdict === 'unavailable') {
    return !site && args.reference && payload.citationFallback
      ? verifiedSpeech(payload.citationFallback) : false;
  }
  return verdict && { ...payload, ...verdict };
}

export async function canPlaySpeech(payload, { includePlan = false } = {}) {
  const verified = await verifiedSpeech(payload);
  return includePlan ? verified : Boolean(verified);
}

export function forgetUnavailable(source) {
  if (source?.recordingId) verdicts.delete(`clip:${source.recordingId}`);
  else if (source && typeof source === 'object') {
    const plan = speechSource(source);
    if (!plan) return;
    verdicts.delete(speechKey(plan));
  }
}

export function resetPlaybackChecks() { verdicts.clear(); }
