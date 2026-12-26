import { upload } from '@/utils/httpClient';
import request from '@/utils/request';
import { canonicalDialectCode, isHinghwaDialect } from '@/utils/dialectTree';

const URL = '/heritage/translate/';
const OPTIONS = { loading: false, redirectOnUnauthorized: false };
const MODES = ['mandarin', 'puxian'];
const LOOKUP_STATUSES = ['exact', 'partial', 'no_match', 'transcribed'];

export function voiceSearchCapabilities(data) {
  const search = data?.phone_search;
  if (!Array.isArray(search?.sites)) return null;
  const sites = search.sites.filter((item) => (
    typeof item?.code === 'string' && isHinghwaDialect(item.code)
    && typeof item.label === 'string' && item.label.trim()
  ));
  if (!sites.length) return null;
  const seconds = Math.min(5, Math.max(1, Number(search.max_seconds) || 5));
  return { ...search, sites, max_seconds: seconds };
}

export function checkedTranslation(data, expected = {}) {
  const invalid = () => { throw new Error('本站返回的读音资料不完整，请重试。'); };
  if (!data || typeof data !== 'object') return invalid();
  if (expected.kind === 'probe') {
    if (data.status === 'clue' && data.prompt === expected.prompt && data.requires_confirmation === true
      && typeof data.option === 'string' && data.option) return data;
    return invalid();
  }
  const requested = canonicalDialectCode(expected.accent);
  if (data.status === 'candidates') {
    if (!expected.voice || !requested || canonicalDialectCode(data.accent) !== requested
      || data.kind !== expected.kind || data.requires_confirmation !== true
      || data.transcribed !== false
      || !Array.isArray(data.candidates)) return invalid();
    const candidates = data.candidates.flatMap((group) => {
      if (!Array.isArray(group?.items)) return [];
      const items = group.items.filter((item) => typeof item?.text === 'string' && item.text.trim());
      return items.length ? [{ ...group, items }] : [];
    });
    if (!candidates.length) return invalid();
    return { ...data, candidates };
  }
  if (expected.phone || !LOOKUP_STATUSES.includes(data.status)
    || !Array.isArray(data.segments) || typeof data.text !== 'string'
    || (requested && canonicalDialectCode(data.accent) !== requested)
    || (!expected.voice && data.transcribed)) return invalid();
  const segments = data.segments.filter((item) => (
    typeof item?.text === 'string' && (!item.matches || Array.isArray(item.matches))
  )).map((item) => ({
    ...item,
    matches: (item.matches || []).filter((match) => (
      match && Array.isArray(match.readings) && Array.isArray(match.recordings)
    )).map((match) => ({
      ...match,
      readings: match.readings.filter((reading) => reading && typeof reading === 'object'),
      recordings: match.recordings.filter((recording) => Number(recording?.id) > 0),
    })),
  }));
  if (['exact', 'partial'].includes(data.status) && !segments.some(({ matches }) => matches.length)) {
    return invalid();
  }
  return { ...data, segments };
}

export function translationCapabilities() {
  return request.get(URL, {}, true, OPTIONS);
}

export function lookupTranslation(text, accent = '') {
  return request.post(URL, {
    text: String(text || '').trim(), ...(accent ? { accent } : {}),
  }, true, OPTIONS);
}

export async function recognizeTranslation(audio, mode, capabilities, selection) {
  if (!MODES.includes(mode) || capabilities?.voice?.[mode] !== 'available') {
    throw new Error('本站暂未启用此项语音识别');
  }
  if (!uni.getStorageSync('token')) throw new Error('请登录后使用语音识别');
  if (!audio?.path) throw new Error('请选择或录制一段音频');
  const options = { ...OPTIONS, silent: true, url: `${URL}?mode=${mode}` };
  const search = voiceSearchCapabilities(capabilities);
  let expected = { voice: true };
  if (mode === 'puxian' && capabilities?.phone_search && !search) {
    throw new Error('本站暂无可用于辨听的口音');
  }
  if (mode === 'puxian' && search) {
    if (Number(audio.durationMs) > search.max_seconds * 1000) {
      throw new Error(`请录一段不超过 ${search.max_seconds} 秒的读音`);
    }
    const { kind, prompt, accent } = selection || {};
    if (kind === 'probe' && Object.prototype.hasOwnProperty.call(search.prompts || {}, prompt)) {
      options.formData = { kind, prompt };
      expected = { kind, prompt };
    } else {
      const code = canonicalDialectCode(accent);
      const site = search.sites.find((item) => canonicalDialectCode(item.code) === code);
      if (!site || (kind !== 'character' && !(kind === 'word' && site.words))) {
        throw new Error('请先选择有资料的口音和字词类型');
      }
      options.formData = { kind, accent: site.code };
      expected = {
        voice: true, phone: true, kind, accent: site.code,
      };
    }
  }
  return checkedTranslation(await upload(audio.path, options), expected);
}

function lookupScope(id, scope) {
  return id ? { dialect_id: id, dialect_scope: scope === 'exact' ? 'exact' : 'subtree' } : {};
}

export async function hasVoiceLookup(id, scope) {
  try {
    const data = await request.get(URL, { lookup: 1, ...lookupScope(id, scope) }, true, OPTIONS);
    return data?.phone_search?.lookup === true;
  } catch {
    return false;
  }
}

export async function queryVoiceLookup(audio, id, scope, preferredId) {
  const duration = Number(audio?.durationMs);
  if (!audio?.path || (Number.isFinite(duration) && (duration < 100 || duration > 5000))) {
    throw new Error('请录制 0.1 至 5 秒的读音');
  }
  const params = Object.entries(lookupScope(id, scope))
    .map(([key, value]) => `&${key}=${encodeURIComponent(value)}`).join('');
  const data = await upload(audio.path, {
    ...OPTIONS,
    silent: true,
    url: `${URL}?lookup=1${params}`,
    formData: preferredId ? { preferred_dialect_id: String(preferredId) } : {},
  });
  if (data?.kind !== 'lookup' || data.status !== 'candidates' || !Array.isArray(data.candidates)) {
    throw new Error('听音结果暂不可用，请改用文字或近音查找');
  }
  return data.candidates.filter((group) => Array.isArray(group?.items) && group.items.length);
}
