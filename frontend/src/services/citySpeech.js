import rawRequest from '@/utils/rawRequest';
import { openPage, ROUTES } from '@/services/navigation';

export const CITY_SPEECH_LIMIT = 256;
export { CITY_DIALECT } from '@/utils/cityReading';
export const CITY_TRANSCRIPTION = 'putian-city-transcription';
const accentUrl = '/local-tools/accent-speech/';
const publicRequest = { auth: false, loading: false };

export function getAccentVoices() {
  return rawRequest.get(accentUrl, null, publicRequest);
}

function accentRequest(site, {
  notation, style, text, expectedIpa, reference,
}) {
  return {
    site: site.id,
    dialect_code: site.dialect_code,
    notation,
    style,
    text,
    ...(reference ? { reference } : {}),
    ...(expectedIpa ? { expected_ipa: expectedIpa } : {}),
  };
}

export function synthesizeAccentSpeech(site, request) {
  return rawRequest.post(accentUrl, accentRequest(site, request), publicRequest);
}

export function normalizeCitySpeechExample(value) {
  if (typeof value !== 'string' || value.length > CITY_SPEECH_LIMIT) return '';
  const text = value.normalize('NFC').trim().replace(/\s+/gu, ' ');
  return /^[a-z]+ⁿ?[1-7](?: [a-z]+ⁿ?[1-7])*$/iu.test(text) ? text : '';
}

let speechDraft = null;

export function openCitySpeechExample(value, writing) {
  const citation = normalizeCitySpeechExample(value);
  if (!citation) return;
  const word = typeof writing === 'string' ? writing.trim() : '';
  speechDraft = {
    citation,
    writing: Array.from(word).length <= CITY_SPEECH_LIMIT ? word : '',
  };
  openPage(ROUTES.synthesizer);
}

const SUPPORT_TTL = 60 * 1000;
const supportCache = new Map();

export function checkCitySpeechExample(text, expectedIpa = '', notation = 'pinyin', reference = null) {
  const key = JSON.stringify([notation, text, expectedIpa, reference]);
  const cached = supportCache.get(key);
  if (cached && (!cached.expiresAt || cached.expiresAt > Date.now())) return cached.result;
  const entry = { expiresAt: 0 };
  entry.result = rawRequest.post('/local-tools/city-speech/check/', {
    notation,
    style: 'citation',
    text,
    ...(notation === 'ipa' ? { exact_ipa: true } : {}),
    ...(reference ? { reference } : {}),
    ...(expectedIpa ? { expected_ipa: expectedIpa } : {}),
  }, { auth: false, loading: false }).then((result) => {
    if (typeof result?.supported !== 'boolean') throw new Error('invalid speech check');
    entry.expiresAt = Date.now() + SUPPORT_TTL;
    return result;
  }).catch((error) => {
    if (supportCache.get(key) === entry) supportCache.delete(key);
    throw error;
  });
  if (cached) supportCache.delete(key);
  supportCache.set(key, entry);
  if (supportCache.size > 64) supportCache.delete(supportCache.keys().next().value);
  return entry.result;
}

function cityRequest({
  notation, text, style, exactCitation = false, exactIpa = false, expectedIpa = '', reference,
}) {
  return {
    notation,
    text,
    style,
    ...(exactCitation ? { exact_citation: true } : {}),
    ...(exactIpa ? { exact_ipa: true } : {}),
    ...(reference ? { reference } : {}),
    ...(expectedIpa ? { expected_ipa: expectedIpa } : {}),
  };
}

export function synthesizeCitySpeech(request) {
  return rawRequest.post('/local-tools/city-speech/', cityRequest(request), publicRequest);
}

// A catalog entry means a voice exists, not that it can say this particular word.
export function checkSpeechPlan(site, request) {
  return site
    ? rawRequest.post(`${accentUrl}check/`, accentRequest(site, request), publicRequest)
    : rawRequest.post('/local-tools/city-speech/check/', {
      ...cityRequest(request), include_plan: true,
    }, publicRequest);
}

export function openCitySpeech(text = '', dialectCode = '', options = {}) {
  speechDraft = {
    text: typeof text === 'string' ? text : '',
    dialectCode: typeof dialectCode === 'string' ? dialectCode : '',
    style: ['connected', 'citation'].includes(options?.style) ? options.style : '',
    expectedIpa: typeof options?.expectedIpa === 'string' ? options.expectedIpa : '',
  };
  openPage(ROUTES.synthesizer);
}

export function takeCitySpeechDraft() {
  const draft = speechDraft;
  speechDraft = null;
  return draft;
}
