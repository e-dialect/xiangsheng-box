import { compiledStation } from '@/const/branding';
import { reactive } from 'vue';
import { notify } from '@/services/feedback';
import * as platform from '@/services/platform';
import { PRODUCT_EVENTS, trackProductEvent } from '@/services/productAnalytics';
import { request } from '@/utils/httpClient';

function callPlatform(name) {
  return name in platform && typeof platform[name] === 'function'
    ? Boolean(platform[name]())
    : false;
}

function isWechatTarget() {
  return callPlatform('isWechatMiniProgram');
}

function isXhsTarget() {
  return callPlatform('isXhsMiniProgram');
}

function isMiniTarget() {
  return callPlatform('isMiniProgram')
    || isWechatTarget()
    || isXhsTarget()
    || callPlatform('isQQMiniProgram');
}

export const CAPABILITIES = Object.freeze({
  LISTEN_FEED: 'listen_feed',
  ENTRY_SEARCH: 'entry_search',
  RECORDING: 'recording',
  USAGE_ATTESTATION: 'usage_attestation',
  CURATION_WORKBENCH: 'curation_workbench',
  WECHAT_AUTH: 'wechat_auth',
  XHS_AUTH: 'xhs_auth',
});

const CAPABILITY_KEYS = Object.values(CAPABILITIES);
const stationKey = compiledStation;
const CACHE_KEY = stationKey ? `product_capabilities_v1_${stationKey}` : 'product_capabilities_v1';
const WRITE_REQUIRES_READ = Object.freeze({
  article_write: 'article_read',
  comment_write: 'comment_read',
});
const READ_ACTIONS = Object.values(WRITE_REQUIRES_READ);
const ACTIONS_MAX_AGE_MS = 60_000;
export const STATION_ACTION_REFRESH_MS = 30_000;
const ACTION_DISABLED_MESSAGE = '当前地区或客户端暂未开放该操作';
const snapshots = reactive(new Map());
const pending = new Map();
const expiryTimers = new Map();
const observed = new Map();
let configSource = 'default';

function scopeKey(dialectId) {
  const id = Number(dialectId);
  return Number.isSafeInteger(id) && id > 0 ? id : null;
}

export function stationActionEnabled(action, dialectId) {
  const key = scopeKey(dialectId);
  const root = snapshots.get(null);
  const target = key ? snapshots.get(key) : null;
  const value = target?.values[action] ?? root?.values[action];
  if (READ_ACTIONS.includes(action)) return value !== false;
  const read = WRITE_REQUIRES_READ[action];
  if (read && !stationActionEnabled(read, key)) return false;
  const snapshot = key ? target : root;
  if (read && isMiniTarget()) {
    return snapshot?.values[action] === true && snapshot.fresh && Date.now() < snapshot.expiresAt;
  }
  return value !== false && (!stationKey || Boolean(snapshot?.loaded));
}

const MAX_CACHE_AGE_MS = 24 * 60 * 60 * 1000;
const REASON_TEXT = {
  not_compiled: '当前版本未包含这项能力，请更新或换用支持的客户端',
  disabled_remotely: '这项功能正在维护，请稍后再试',
};

let remoteCapabilities = Object.fromEntries(CAPABILITY_KEYS.map((key) => [key, true]));

export function compiledCapabilities() {
  return {
    [CAPABILITIES.LISTEN_FEED]: true,
    [CAPABILITIES.ENTRY_SEARCH]: true,
    [CAPABILITIES.RECORDING]: true,
    [CAPABILITIES.USAGE_ATTESTATION]: true,
    [CAPABILITIES.CURATION_WORKBENCH]: true,
    [CAPABILITIES.WECHAT_AUTH]: isWechatTarget(),
    [CAPABILITIES.XHS_AUTH]: isXhsTarget(),
  };
}

function normalizedRemoteCapabilities(value = {}) {
  return Object.fromEntries(CAPABILITY_KEYS.map((key) => [
    key,
    typeof value?.[key] === 'boolean' ? value[key] : true,
  ]));
}

function readCachedCapabilities() {
  try {
    const cached = uni.getStorageSync?.(CACHE_KEY);
    if (!cached || typeof cached !== 'object') return null;
    if (Date.now() - Number(cached.saved_at || 0) > MAX_CACHE_AGE_MS) return null;
    return normalizedRemoteCapabilities(cached.capabilities);
  } catch {
    return null;
  }
}

function cacheCapabilities() {
  try {
    uni.setStorageSync?.(CACHE_KEY, { saved_at: Date.now(), capabilities: remoteCapabilities });
  } catch {
    // The in-memory capabilities are still available.
  }
}

export function getCapabilityStatus(capability) {
  const compiled = compiledCapabilities()[capability] === true;
  const remotelyEnabled = remoteCapabilities[capability] !== false;
  let reason = '';
  if (!compiled) reason = 'not_compiled';
  else if (!remotelyEnabled) reason = 'disabled_remotely';
  return {
    capability,
    compiled,
    remotely_enabled: remotelyEnabled,
    enabled: compiled && remotelyEnabled,
    reason,
    reason_text: reason ? REASON_TEXT[reason] : '',
    config_source: configSource,
  };
}

export function getCapabilityMatrix() {
  return Object.fromEntries(CAPABILITY_KEYS.map((key) => [key, getCapabilityStatus(key)]));
}

// API support is opt-in for the current server. Never infer it from cached switches.
export function supportsReviewedWritingTypes() {
  return snapshots.get(null)?.reviewedWritingTypes === true;
}

export function pendingSiteCapabilities() {
  return pending.get(null);
}

function saveActions(key, values, reviewedWritingTypes = false) {
  clearTimeout(expiryTimers.get(key));
  const loaded = Boolean(values);
  const expiresAt = loaded && isMiniTarget() ? Date.now() + ACTIONS_MAX_AGE_MS : 0;
  snapshots.set(key, {
    values: values || snapshots.get(key)?.values || {},
    reviewedWritingTypes,
    loaded,
    fresh: Boolean(expiresAt),
    expiresAt,
  });
  expiryTimers.delete(key);
  if (expiresAt) {
    expiryTimers.set(key, setTimeout(() => {
      snapshots.get(key).fresh = false;
      expiryTimers.delete(key);
    }, ACTIONS_MAX_AGE_MS));
  }
}

export function hydrateCapabilities(dialectId) {
  const key = scopeKey(dialectId);
  if (pending.has(key)) return pending.get(key);
  const load = Promise.resolve().then(async () => {
    const cached = key ? null : readCachedCapabilities();
    if (cached && configSource !== 'remote') {
      remoteCapabilities = cached;
      configSource = 'cache';
    }
    try {
      const response = await request('GET', '/site-settings/capabilities', key ? { dialect_id: key } : {}, {
        auth: false,
        visitor: false,
        silent: true,
        redirectOnUnauthorized: false,
        loading: false,
        timeout: 3000,
      });
      if (pending.get(key) !== load) return getCapabilityMatrix();
      const values = response?.actions;
      saveActions(key, values && typeof values === 'object' && !Array.isArray(values)
        ? Object.fromEntries(Object.entries(values).filter(([, value]) => typeof value === 'boolean'))
        : null, response?.supports_reviewed_writing_types === true);
      if (!key) {
        remoteCapabilities = normalizedRemoteCapabilities({
          ...response?.capabilities, ...response?.actions,
        });
        configSource = 'remote';
        cacheCapabilities();
      }
    } catch (error) {
      if (pending.get(key) === load) {
        saveActions(key, null);
        if (!key && !cached) configSource = 'unavailable';
      }
    } finally {
      if (pending.get(key) === load) pending.delete(key);
    }
    return getCapabilityMatrix();
  });
  pending.set(key, load);
  return load;
}

export function observeStationActions(dialectId) {
  const key = scopeKey(dialectId);
  observed.set(key, (observed.get(key) || 0) + 1);
  hydrateCapabilities();
  if (key) hydrateCapabilities(key);
  return () => {
    const count = observed.get(key);
    if (count > 1) observed.set(key, count - 1);
    else observed.delete(key);
  };
}

export function refreshStationActions({ activeOnly = false } = {}) {
  if (activeOnly && !observed.size) return;
  observed.forEach((count, key) => { if (key) hydrateCapabilities(key); });
  hydrateCapabilities();
}

export function refreshStationActionOnDenial(error, action, dialectId) {
  if (error?.statusCode !== 403 || error.message !== ACTION_DISABLED_MESSAGE) return false;
  const key = scopeKey(dialectId);
  const snapshot = snapshots.get(key);
  snapshots.set(key, { ...snapshot, values: { ...snapshot?.values, [action]: false } });
  // A request sent before the denial may have captured the previous setting.
  pending.delete(key);
  hydrateCapabilities(key);
  return true;
}

export function isCapabilityEnabled(capability) {
  return getCapabilityStatus(capability).enabled;
}

export function ensureCapability(capability, surface = '') {
  const status = getCapabilityStatus(capability);
  if (status.enabled) return true;
  notify({ title: status.reason_text, icon: 'none' });
  trackProductEvent(PRODUCT_EVENTS.CAPABILITY_DEGRADED, {
    surface,
    result: 'unavailable',
    metadata: { capability, reason: status.reason },
  });
  return false;
}

export function resetCapabilitiesForTests() {
  expiryTimers.forEach((timer) => clearTimeout(timer));
  expiryTimers.clear();
  snapshots.clear();
  pending.clear();
  observed.clear();
  remoteCapabilities = Object.fromEntries(CAPABILITY_KEYS.map((key) => [key, true]));
  configSource = 'default';
}

export default {
  CAPABILITIES,
  compiledCapabilities,
  ensureCapability,
  getCapabilityMatrix,
  getCapabilityStatus,
  hydrateCapabilities,
  isCapabilityEnabled,
  resetCapabilitiesForTests,
};
