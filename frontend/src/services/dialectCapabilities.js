import {
  computed, reactive, unref, watch, watchEffect,
} from 'vue';
import { request } from '@/utils/httpClient';
import { browsingCode } from './browsingContext';

export { browsingCode, browsingDialect, selectBrowsingDialect } from './browsingContext';

const keys = [
  'hasAtlas', 'hasReadingScheme', 'hasVoiceModel', 'hasVoiceLookup', 'hasTtsVoices',
  'hasCharacterReadings', 'hasKinship', 'hasQuiz', 'hasSelfTest', 'hasCityTts', 'hasAccentTts',
  'hasRewards', 'hasCorrections', 'hasArticleRead', 'hasArticleWrite', 'hasCommentRead',
  'hasCommentWrite', 'hasEntryCreate', 'hasAccents', 'hasHeritage',
];
const defaults = Object.freeze(Object.fromEntries(keys.map((key) => [key, false])));
const cache = new Map();
const inFlight = new Map();
const ttl = 30000;

function scope(value) {
  const raw = unref(typeof value === 'function' ? value() : value);
  return String(raw?.qualified_code || raw || browsingCode.value).trim() || 'all';
}

function stateFor(code) {
  if (!cache.has(code)) {
    cache.set(code, reactive({
      ...defaults, dialect: null, ready: false, failed: false, checkedAt: 0,
    }));
  }
  return cache.get(code);
}

export function getDialectCapabilities(value, { force = false } = {}) {
  const code = scope(value);
  const target = stateFor(code);
  if (inFlight.has(code)) return inFlight.get(code);
  if (!force && Date.now() - target.checkedAt < (target.failed ? 5000 : ttl)) {
    return Promise.resolve(target);
  }
  const task = Promise.resolve().then(async () => {
    try {
      const data = await request('GET', '/lexicon/capabilities/', { dialect: code }, {
        silent: true,
        loading: false,
        auth: false,
        visitor: false,
        redirectOnUnauthorized: false,
        timeout: 6000,
      });
      Object.assign(target, Object.fromEntries(keys.map((key) => [key, data?.[key] === true])), {
        dialect: data?.dialect || null, ready: true, failed: false,
      });
    } catch {
      Object.assign(target, defaults, { dialect: null, failed: true, ready: false });
    } finally {
      target.checkedAt = Date.now();
      inFlight.delete(code);
    }
    return target;
  });
  inFlight.set(code, task);
  return task;
}

// Reactive even in the Options API. Each response stays under its own code, so
// a slow result for the previous region can never switch on the wrong controls.
export function useDialectCapabilities(value, { reuseWhenOffline = false } = {}) {
  const code = computed(() => scope(value));
  const result = reactive({});
  watchEffect(() => { Object.assign(result, stateFor(code.value)); }, { flush: 'sync' });
  watch(code, (key) => {
    // An offline re-entry must not clear the home tab's already loaded capabilities.
    if (reuseWhenOffline && stateFor(key).ready
      && typeof navigator !== 'undefined' && navigator.onLine === false) return;
    getDialectCapabilities(key);
  }, { immediate: true });
  return result;
}
