import { isLoggedIn } from '@/services/authGuard';
import { notify } from '@/services/feedback';
import { isWechatMiniProgram } from '@/services/platform';
import { trackThemeFault } from '@/services/themeAnalytics';
import { themeRuntime } from '@/services/themeRuntime';

export const THEME_CATALOG_REFRESHED = 'theme:catalog-refreshed';
export const THEME_CATALOG_CACHE_KEY = 'ui_theme_catalog_cache';
export const THEME_CATALOG_VERSION_KEY = 'ui_theme_catalog_version';
export const THEME_ACTIVE_STYLE_CACHE_KEY = 'ui_theme_active_style';
export const THEME_ACCOUNT_KEY = 'ui_theme_account';
export const THEME_GUEST_SNAP_KEY = 'ui_theme_guest_snap';
export const THEME_MIN_MP_SDK = '2.10.0';

export const THEME_FAULT_KIND = {
  USER: 'user',
  NETWORK: 'network',
  DATA: 'data',
  ENV: 'env',
};

export const THEME_FAULT_TOAST = {
  catalogFail: '装扮列表加载失败，请检查网络后重试',
  catalogCache: '当前展示为缓存数据，部分内容可能不是最新',
  syncFail: '装扮已本地生效，云端同步失败，稍后会自动重试',
  socialSyncFail: '操作已本地保存，同步云端失败，网络恢复后自动同步',
  skippedRemoved: '部分装扮已下架，已自动跳过',
  mixDuplicate: '该搭配方案已保存，请勿重复添加',
  mixEmpty: '当前搭配无有效装扮，已恢复默认样式',
  mixBroken: '搭配方案异常，暂无法应用',
  resource: '装扮资源加载异常',
  style: '装扮样式加载异常，已恢复默认',
  memberSync: '会员状态正在同步，请稍候',
  memberExpired: '会员已到期，会员装扮暂不可用',
  quota: '存储空间不足，无法保存装扮配置，请清理存储空间',
  sdk: '当前小程序版本过低，请更新小程序后使用装扮功能',
  album: '保存海报失败，请授予相册权限',
  rate: '操作过于频繁，请稍后再试',
};

export const THEME_STORAGE_KEYS = [
  'ui_theme_pack',
  'ui_theme_overlay_local',
  'ui_local_dress',
  'ui_theme_pack_cloud',
  'ui_theme_member',
  'ui_theme_owned',
  'ui_theme_creator',
  'ui_theme_creator_unlocked',
  'ui_theme_shards',
  'ui_theme_recent',
  'ui_theme_outfits',
  'ui_theme_query',
  'ui_theme_search_cache',
  'ui_theme_favorites',
  'ui_theme_likes',
  'theme_cache',
  'decoration_cache',
  'local_current_config',
  'local_collect_list',
  'local_saved_mix',
];

export const THEME_EPHEMERAL_STORAGE_KEYS = [
  THEME_CATALOG_CACHE_KEY,
  THEME_CATALOG_VERSION_KEY,
  THEME_ACTIVE_STYLE_CACHE_KEY,
  'theme_cache',
  'decoration_cache',
  'ui_theme_query',
  'ui_theme_search_cache',
  'ui_theme_analytics_queue',
];

const APPLY_GAP_MS = 800;
const MAX_ACTIVE_THEME_STYLES = 2;
const MAX_ACTIVE_DRESS_STYLES = 24;
let lastApplyAt = 0;
let lastApplyKey = '';
let previewEpoch = 0;
let catalogFetcher = null;
let cloudFlusher = null;
let memberFetcher = null;
let flushTimer = 0;
let memberSyncing = false;
let networkBound = false;
let onThemeLocalCleared = null;
const previewHydrateListeners = new Set();

export function isQuotaError(error) {
  const message = String(error?.errMsg || error?.message || error || '');
  return /quota|limit|full|空间不足/i.test(message);
}

function purgeEphemeralThemeStorage() {
  if (typeof uni === 'undefined' || typeof uni.removeStorageSync !== 'function') return;
  THEME_EPHEMERAL_STORAGE_KEYS.forEach((key) => {
    try {
      uni.removeStorageSync(key);
    } catch {
      // ignore
    }
  });
}

export function writeThemeStorage(key, value) {
  if (typeof uni === 'undefined' || typeof uni.setStorageSync !== 'function') {
    return { ok: false, reason: 'missing' };
  }
  try {
    uni.setStorageSync(key, value);
    return { ok: true };
  } catch (error) {
    const quota = isQuotaError(error);
    if (quota && !THEME_EPHEMERAL_STORAGE_KEYS.includes(key)) {
      purgeEphemeralThemeStorage();
      try {
        uni.setStorageSync(key, value);
        return { ok: true, purged: true };
      } catch (retryError) {
        return {
          ok: false,
          reason: isQuotaError(retryError) ? 'quota' : 'write',
          kind: isQuotaError(retryError) ? THEME_FAULT_KIND.USER : THEME_FAULT_KIND.DATA,
        };
      }
    }
    return {
      ok: false,
      reason: quota ? 'quota' : 'write',
      kind: quota ? THEME_FAULT_KIND.USER : THEME_FAULT_KIND.DATA,
    };
  }
}

export function setThemeLogoutHandler(handler) {
  onThemeLocalCleared = typeof handler === 'function' ? handler : null;
}

export function readThemeStorage(key) {
  if (typeof uni === 'undefined' || typeof uni.getStorageSync !== 'function') {
    return '';
  }
  try {
    return uni.getStorageSync(key);
  } catch {
    return '';
  }
}

export function setThemeCatalogFetcher(fetcher) {
  catalogFetcher = fetcher;
}

export function setThemeCloudFlusher(flusher) {
  cloudFlusher = flusher;
}

export function setThemeMemberFetcher(fetcher) {
  memberFetcher = fetcher;
}

export function resetThemeFaultAdapters() {
  catalogFetcher = null;
  cloudFlusher = null;
  memberFetcher = null;
  lastApplyAt = 0;
  lastApplyKey = '';
  previewEpoch = 0;
  memberSyncing = false;
  networkBound = false;
  previewHydrateListeners.clear();
  if (flushTimer) clearTimeout(flushTimer);
  flushTimer = 0;
}

export function parseThemeStyle(style) {
  if (style == null || style === '') return { ok: true, style: null };
  try {
    const parsed = typeof style === 'string' ? JSON.parse(style) : style;
    if (parsed && typeof parsed !== 'object') {
      return { ok: false, reason: 'style', kind: THEME_FAULT_KIND.DATA };
    }
    return { ok: true, style: parsed };
  } catch {
    return { ok: false, reason: 'style', kind: THEME_FAULT_KIND.DATA };
  }
}

// A partial refresh advances only the endpoint that returned fresh metadata.
// Older installations have a single version for both sides.
export function catalogVersions() {
  const version = Number(readThemeStorage(THEME_CATALOG_VERSION_KEY)) || 0;
  const versions = readThemeStorage(THEME_CATALOG_CACHE_KEY)?.versions;
  return {
    theme: Number(versions?.theme) || version,
    dress: Number(versions?.dress) || version,
  };
}

function styleVersion(saved, kind) {
  return Number(saved?.versions?.[kind] ?? saved?.version) || 0;
}

function currentStyleItems(saved, versions) {
  return Object.fromEntries(Object.entries(saved?.items || {}).filter(([key]) => {
    const kind = key.split(':')[0];
    return versions[kind] === styleVersion(saved, kind);
  }));
}

function saveStyleItems(items, versions) {
  const version = Number(readThemeStorage(THEME_CATALOG_VERSION_KEY)) || 0;
  return writeThemeStorage(THEME_ACTIVE_STYLE_CACHE_KEY, {
    version,
    ...(versions.theme !== version || versions.dress !== version ? { versions } : {}),
    items,
  });
}

export function readCachedRemoteStyle(kind, itemId, version = catalogVersions()[kind]) {
  const id = String(itemId || '').trim();
  if (!id || (kind !== 'theme' && kind !== 'dress')) return null;
  const saved = readThemeStorage(THEME_ACTIVE_STYLE_CACHE_KEY);
  if (!saved || typeof saved !== 'object') return null;
  if (version !== styleVersion(saved, kind)) return null;
  const raw = saved.items && typeof saved.items === 'object'
    ? saved.items[`${kind}:${id}`]
    : null;
  if (!raw) return null;
  const parsed = parseThemeStyle(raw);
  if (!parsed.ok || !parsed.style || !Object.keys(parsed.style).length) {
    return null;
  }
  return { ...parsed.style };
}

function activeDressIdSet() {
  const raw = readThemeStorage('ui_local_dress');
  if (!raw) return new Set();
  let map = raw;
  if (typeof raw === 'string') {
    try {
      map = JSON.parse(raw);
    } catch {
      return new Set();
    }
  }
  if (!map || typeof map !== 'object' || Array.isArray(map)) return new Set();
  return new Set(
    Object.values(map)
      .map((value) => String(value || '').trim())
      .filter(Boolean),
  );
}

export function writeCachedRemoteStyle(kind, itemId, styleJson) {
  const id = String(itemId || '').trim();
  if (!id || (kind !== 'theme' && kind !== 'dress')) {
    return { ok: false, reason: 'invalid' };
  }
  const parsed = parseThemeStyle(styleJson);
  if (!parsed.ok || !parsed.style || !Object.keys(parsed.style).length) {
    return { ok: false, reason: 'style' };
  }
  const versions = catalogVersions();
  const prevItems = currentStyleItems(readThemeStorage(THEME_ACTIVE_STYLE_CACHE_KEY), versions);
  const targetKey = `${kind}:${id}`;
  const activeThemeId = String(readThemeStorage('ui_theme_pack') || '').trim();
  const activeThemeKey = activeThemeId ? `theme:${activeThemeId}` : '';
  const selectedDressIds = activeDressIdSet();

  const prevThemeKeys = Object.keys(prevItems).filter(
    (entryKey) => entryKey.startsWith('theme:') && entryKey !== targetKey,
  );
  const prevDressKeys = Object.keys(prevItems).filter(
    (entryKey) => entryKey.startsWith('dress:') && entryKey !== targetKey,
  );

  const nextItems = {};
  const themeQuota = kind === 'theme'
    ? MAX_ACTIVE_THEME_STYLES - 1
    : MAX_ACTIVE_THEME_STYLES;
  const keptThemeKeys = [];
  if (activeThemeKey && prevThemeKeys.includes(activeThemeKey) && themeQuota > 0) {
    keptThemeKeys.push(activeThemeKey);
  }
  prevThemeKeys
    .filter((entryKey) => entryKey !== activeThemeKey)
    .slice(-Math.max(0, themeQuota - keptThemeKeys.length))
    .forEach((entryKey) => {
      if (keptThemeKeys.length < themeQuota) keptThemeKeys.push(entryKey);
    });
  keptThemeKeys.forEach((entryKey) => {
    nextItems[entryKey] = prevItems[entryKey];
  });

  const dressQuota = kind === 'dress'
    ? MAX_ACTIVE_DRESS_STYLES - 1
    : MAX_ACTIVE_DRESS_STYLES;
  const protectedDressKeys = prevDressKeys.filter(
    (entryKey) => selectedDressIds.has(entryKey.slice('dress:'.length)),
  );
  const evictableDressKeys = prevDressKeys.filter(
    (entryKey) => !selectedDressIds.has(entryKey.slice('dress:'.length)),
  );
  const keptDressKeys = [
    ...evictableDressKeys.slice(-Math.max(0, dressQuota - protectedDressKeys.length)),
    ...protectedDressKeys.slice(-dressQuota),
  ];
  keptDressKeys.forEach((entryKey) => {
    nextItems[entryKey] = prevItems[entryKey];
  });

  nextItems[targetKey] = { ...parsed.style };
  return saveStyleItems(nextItems, versions);
}

export function themeResourceHealth(item) {
  if (!item) {
    return { ok: false, reason: 'removed', kind: THEME_FAULT_KIND.DATA };
  }
  if (item.removed || item.retired) {
    return { ok: false, reason: 'removed', kind: THEME_FAULT_KIND.DATA };
  }
  if (!item.preview) {
    return { ok: false, reason: 'resource', kind: THEME_FAULT_KIND.DATA };
  }
  const style = parseThemeStyle(item.style);
  if (!style.ok) return style;
  return { ok: true };
}

export function beginThemeApply(key = 'apply') {
  const now = Date.now();
  if (key === lastApplyKey && now - lastApplyAt < APPLY_GAP_MS) {
    return { ok: false, reason: 'busy', kind: THEME_FAULT_KIND.USER };
  }
  lastApplyKey = key;
  lastApplyAt = now;
  return { ok: true };
}

export function beginThemePreview() {
  previewEpoch += 1;
  return previewEpoch;
}

export function abortThemePreview() {
  previewEpoch += 1;
  return previewEpoch;
}

export function isThemePreviewActive(epoch) {
  return epoch === previewEpoch;
}

export function onThemePreviewStyleHydrated(listener) {
  if (typeof listener !== 'function') return () => {};
  previewHydrateListeners.add(listener);
  return () => {
    previewHydrateListeners.delete(listener);
  };
}

export function notifyThemePreviewStyleHydrated(payload = {}) {
  [...previewHydrateListeners].forEach((listener) => {
    try {
      listener(payload);
    } catch {
      // Preview refresh callbacks must not break hydration flows.
    }
  });
}

function compareVersion(left, right) {
  const a = String(left || '0').split('.').map((part) => Number(part) || 0);
  const b = String(right || '0').split('.').map((part) => Number(part) || 0);
  const size = Math.max(a.length, b.length);
  for (let index = 0; index < size; index += 1) {
    if ((a[index] || 0) > (b[index] || 0)) return 1;
    if ((a[index] || 0) < (b[index] || 0)) return -1;
  }
  return 0;
}

export function isThemeSdkSupported() {
  if (!isWechatMiniProgram()) return true;
  let sdk = '99.0.0';
  try {
    sdk = uni.getSystemInfoSync?.()?.SDKVersion || sdk;
  } catch {
    sdk = '0.0.0';
  }
  return compareVersion(sdk, THEME_MIN_MP_SDK) >= 0;
}

async function defaultCatalog() {
  return themeRuntime().defaultCatalog();
}

function catalogMetaList(items) {
  return (items || []).map((item) => {
    if (!item || typeof item !== 'object') return item;
    const copy = { ...item };
    delete copy.style_json;
    delete copy.remoteStyle;
    delete copy.remoteStyleVersion;
    delete copy.needsStyleHydration;
    return copy;
  });
}

export function upsertCatalogCacheItem(kind, item) {
  if (!item || typeof item !== 'object') {
    return { ok: false, reason: 'invalid' };
  }
  const isDress = kind === 'dress' || kind === 'decoration';
  const id = String(
    item.id || (isDress ? item.decoration_id : item.theme_id) || '',
  ).trim();
  if (!id) return { ok: false, reason: 'invalid' };
  const storageKey = isDress ? 'decoration_cache' : 'theme_cache';
  const existing = readThemeStorage(storageKey);
  const list = Array.isArray(existing) ? [...existing] : [];
  const clean = catalogMetaList([{ ...item, id }])[0];
  const index = list.findIndex((row) => (
    String(row?.id || row?.theme_id || row?.decoration_id || '') === id
  ));
  if (index >= 0) {
    const merged = { ...list[index], ...clean, id };
    delete merged.style_json;
    delete merged.remoteStyle;
    delete merged.remoteStyleVersion;
    delete merged.needsStyleHydration;
    list[index] = merged;
  } else {
    list.push(clean);
  }
  return writeThemeStorage(storageKey, list);
}

function rememberCatalogVersion(next, partial, previous) {
  const versions = {
    theme: partial?.themes ? previous.theme : next,
    dress: partial?.dresses ? previous.dress : next,
  };
  if (!partial?.themes && !partial?.dresses) {
    writeThemeStorage(THEME_CATALOG_VERSION_KEY, next);
  }
  if (versions.theme !== previous.theme || versions.dress !== previous.dress) {
    const saved = readThemeStorage(THEME_ACTIVE_STYLE_CACHE_KEY);
    if (saved) {
      const items = currentStyleItems(saved, versions);
      if (Object.keys(items).length) saveStyleItems(items, versions);
      else {
        try {
          uni.removeStorageSync(THEME_ACTIVE_STYLE_CACHE_KEY);
        } catch {
          // Reads also validate the version if storage removal fails.
        }
      }
    }
    try {
      themeRuntime().clearThemeStyleCache();
    } catch {
      // A stale style cache must not block catalog refresh.
    }
  }
  return versions;
}

function mergeCatalogFallbackLists(baseList = [], cachedList = []) {
  if (!Array.isArray(cachedList) || !cachedList.length) return baseList;
  const byId = new Map((baseList || []).map((item) => [item.id, { ...item }]));
  cachedList.forEach((cached) => {
    if (!cached || typeof cached !== 'object') return;
    const id = cached.id || cached.theme_id || cached.decoration_id;
    if (!id) return;
    const existing = byId.get(id);
    if (existing) {
      const merged = { ...existing, ...cached, id };
      if (!cached.style_json || !Object.keys(cached.style_json).length) {
        merged.style_json = existing.style_json;
      }
      byId.set(id, merged);
      return;
    }
    byId.set(id, { ...cached, id });
  });
  return [...byId.values()];
}

export async function loadThemeCatalog() {
  const fetcher = catalogFetcher || defaultCatalog;
  try {
    const data = await fetcher();
    const previous = catalogVersions();
    const next = Number(data.catalog_version) || 0;
    if (next && ((!data.partial?.themes && next < previous.theme)
        || (!data.partial?.dresses && next < previous.dress))) {
      return {
        ok: false, stale: true, source: 'cache', data: null,
      };
    }
    const partialThemes = Boolean(data?.partial?.themes);
    const partialDresses = Boolean(data?.partial?.dresses);
    const isPartial = partialThemes || partialDresses;
    const versions = next ? rememberCatalogVersion(next, data.partial, previous) : previous;
    const cachedMeta = readThemeStorage(THEME_CATALOG_CACHE_KEY);
    const prevMeta = cachedMeta && typeof cachedMeta === 'object' ? cachedMeta : {};
    const themeIds = partialThemes && Array.isArray(prevMeta.themes) && !data.themes?.length
      ? prevMeta.themes
      : (data.themes || []).map((item) => item.id);
    const dressIds = partialDresses && Array.isArray(prevMeta.dresses) && !data.dresses?.length
      ? prevMeta.dresses
      : (data.dresses || []).map((item) => item.id);
    writeThemeStorage(THEME_CATALOG_CACHE_KEY, {
      at: Date.now(),
      version: isPartial
        ? (Number(prevMeta.version || data.catalog_version) || 0)
        : (Number(data.catalog_version) || 0),
      ...(isPartial || !next ? { versions } : {}),
      themes: themeIds,
      dresses: dressIds,
    });
    if (!partialThemes) {
      writeThemeStorage('theme_cache', catalogMetaList(data.themes || []));
    }
    if (!partialDresses) {
      writeThemeStorage('decoration_cache', catalogMetaList(data.dresses || []));
    }
    return {
      ok: true,
      source: isPartial ? 'cache' : 'remote',
      stale: isPartial,
      kind: isPartial ? THEME_FAULT_KIND.NETWORK : null,
      data,
    };
  } catch {
    const cachedMeta = readThemeStorage(THEME_CATALOG_CACHE_KEY);
    const cachedThemes = readThemeStorage('theme_cache');
    const cachedDresses = readThemeStorage('decoration_cache');
    const hasMetaIds = Boolean(
      cachedMeta && typeof cachedMeta === 'object' && (cachedMeta.themes || cachedMeta.dresses),
    );
    const hasThemeMeta = Array.isArray(cachedThemes) && cachedThemes.length > 0;
    const hasDressMeta = Array.isArray(cachedDresses) && cachedDresses.length > 0;
    if (hasMetaIds || hasThemeMeta || hasDressMeta) {
      let mergeResult = { reason: 'unbound' };
      if (hasThemeMeta || hasDressMeta) {
        try {
          mergeResult = themeRuntime().mergeRemoteCatalog({
            themes: hasThemeMeta ? cachedThemes : [],
            dresses: hasDressMeta ? cachedDresses : [],
          });
        } catch {
          mergeResult = { reason: 'unbound' };
        }
      }
      const base = await defaultCatalog();
      const needsListFallback = (hasThemeMeta || hasDressMeta)
        && mergeResult?.reason === 'unbound';
      const fallback = needsListFallback
        ? {
          ...base,
          themes: hasThemeMeta
            ? mergeCatalogFallbackLists(base?.themes || [], cachedThemes)
            : (base?.themes || []),
          dresses: hasDressMeta
            ? mergeCatalogFallbackLists(base?.dresses || [], cachedDresses)
            : (base?.dresses || []),
        }
        : base;
      return {
        ok: false,
        source: 'cache',
        stale: true,
        kind: THEME_FAULT_KIND.NETWORK,
        data: fallback,
      };
    }
    return {
      ok: false,
      source: 'empty',
      stale: false,
      kind: THEME_FAULT_KIND.NETWORK,
      data: null,
    };
  }
}

export function isThemeMemberSyncing() {
  return memberSyncing;
}

export async function refreshThemeMemberStatus() {
  if (!isLoggedIn()) {
    memberSyncing = false;
    return { syncing: false, member: false };
  }
  memberSyncing = true;
  try {
    const { applyRemoteEntitlement, getMemberStatus } = themeRuntime();
    if (!memberFetcher) {
      memberSyncing = false;
      return { syncing: false, member: getMemberStatus() };
    }
    const previous = getMemberStatus();
    const remote = await memberFetcher();
    if (typeof remote === 'boolean') {
      applyRemoteEntitlement({ is_member: remote });
    } else if (remote && typeof remote === 'object') {
      applyRemoteEntitlement(remote);
    }
    const next = getMemberStatus();
    if (previous && !next) {
      notify({ title: THEME_FAULT_TOAST.memberExpired });
    }
    memberSyncing = false;
    return { syncing: false, member: next };
  } catch {
    memberSyncing = false;
    return { syncing: false, stale: true, kind: THEME_FAULT_KIND.NETWORK };
  }
}

export function currentThemeSession() {
  const owner = readThemeStorage('id');
  const token = readThemeStorage('token');
  return () => owner === readThemeStorage('id') && token === readThemeStorage('token');
}

export async function flushThemeCloudQueue(isCurrent = currentThemeSession()) {
  if (!isLoggedIn()) return { ok: true, skipped: 'guest' };
  const payload = readThemeStorage('ui_theme_pack_cloud');
  if (!payload) return { ok: true, skipped: 'empty' };
  if (!cloudFlusher) {
    return { ok: false, reason: 'unbound', kind: THEME_FAULT_KIND.NETWORK };
  }
  try {
    const serialized = JSON.stringify(payload);
    const result = await cloudFlusher(payload, isCurrent);
    if (!isCurrent()) return { ok: false, reason: 'session-changed' };
    if (result?.ok === false || result?.syncFailed) {
      return {
        ok: false,
        syncFailed: Boolean(result?.syncFailed),
        kind: THEME_FAULT_KIND.NETWORK,
      };
    }
    const current = readThemeStorage('ui_theme_pack_cloud');
    if (JSON.stringify(current) === serialized) {
      try {
        uni.removeStorageSync('ui_theme_pack_cloud');
      } catch {
        // A completed sync remains harmless if queue cleanup is unavailable.
      }
    }
    return { ok: true };
  } catch {
    return { ok: false, kind: THEME_FAULT_KIND.NETWORK };
  }
}

export function scheduleThemeCloudFlush({ social = false } = {}) {
  if (!isLoggedIn()) return { queued: false };
  if (flushTimer) clearTimeout(flushTimer);
  flushTimer = setTimeout(async () => {
    const result = await flushThemeCloudQueue();
    if (!result.ok) {
      notify({
        title: social ? THEME_FAULT_TOAST.socialSyncFail : THEME_FAULT_TOAST.syncFail,
      });
      trackThemeFault('sync');
    }
  }, 300);
  return { queued: true };
}

export function bindThemeNetworkFlush() {
  if (networkBound || typeof uni === 'undefined' || typeof uni.onNetworkStatusChange !== 'function') {
    return;
  }
  networkBound = true;
  uni.onNetworkStatusChange((status) => {
    if (!status?.isConnected) return;
    flushThemeCloudQueue();
    if (!catalogFetcher) return;
    loadThemeCatalog().then(async (result) => {
      if (!result?.ok || !result.data) return;
      themeRuntime().mergeRemoteCatalog(result.data);
      uni.$emit?.(THEME_CATALOG_REFRESHED, result.stale);
      await themeRuntime().rehydrateActiveRemoteStyles(result.data.partial);
    }).catch(() => {
      // Keep the current catalog; the next page show can retry.
    });
  });
}

export function notifyThemeQuota() {
  notify({ title: THEME_FAULT_TOAST.quota });
}

export function notifyThemeSync(result, { social = false } = {}) {
  if (result?.reason === 'quota') {
    notifyThemeQuota();
    return;
  }
  if (result?.ok && result.persisted === false && result.reason === 'quota') {
    notifyThemeQuota();
  }
  if (social && result?.syncFailed) {
    notify({ title: THEME_FAULT_TOAST.socialSyncFail });
  }
}

export function captureGuestThemeSnapshot(snapshot) {
  if (isLoggedIn()) return { ok: false, reason: 'authed' };
  return writeThemeStorage(THEME_GUEST_SNAP_KEY, {
    ...snapshot,
    at: Date.now(),
  });
}

export function guestThemeSnapshot() {
  const saved = readThemeStorage(THEME_GUEST_SNAP_KEY);
  if (!saved || typeof saved !== 'object') return null;
  const dressCount = Object.keys(saved.localDress || {}).length;
  const favoriteCount = Object.values(saved.favorites || {})
    .reduce((total, rows) => total + (Array.isArray(rows) ? rows.length : 0), 0);
  const dirty = (saved.themeId && saved.themeId !== 'default')
    || dressCount > 0
    || (saved.outfits || []).length > 0
    || (saved.recent || []).length > 0
    || favoriteCount > 0;
  return dirty ? saved : null;
}

export function clearThemeLocalState() {
  [
    ...THEME_STORAGE_KEYS,
    THEME_ACCOUNT_KEY,
    THEME_GUEST_SNAP_KEY,
    THEME_CATALOG_CACHE_KEY,
    THEME_CATALOG_VERSION_KEY,
    THEME_ACTIVE_STYLE_CACHE_KEY,
    'ui_theme_analytics_queue',
  ]
    .forEach((key) => {
      try {
        uni.removeStorageSync(key);
      } catch {
        // ignore
      }
    });
  try {
    onThemeLocalCleared?.();
  } catch {
    // Session reset must not block logout.
  }
}

export async function handleThemeAccountLogin(userId) {
  const nextId = String(userId || '');
  const previous = String(readThemeStorage(THEME_ACCOUNT_KEY) || '');
  if (previous && nextId && previous !== nextId) {
    clearThemeLocalState();
    writeThemeStorage(THEME_ACCOUNT_KEY, nextId);
    return { switched: true, merge: null, kind: THEME_FAULT_KIND.USER };
  }
  writeThemeStorage(THEME_ACCOUNT_KEY, nextId);
  const guest = guestThemeSnapshot();
  if (guest) {
    return { switched: false, merge: guest, kind: THEME_FAULT_KIND.USER };
  }
  return { switched: false, merge: null };
}

export async function applyThemeMergeChoice(choice, snapshot) {
  const {
    mergeGuestThemeSnapshot,
    persistActiveTheme,
    persistLocalDress,
    setOverlayLocalDress,
    getDefaultThemeId,
    pullThemeCloudState,
  } = themeRuntime();
  if (choice === 'cloud' || choice === 'merge') {
    writeThemeStorage(THEME_GUEST_SNAP_KEY, '');
    try {
      const pulled = await pullThemeCloudState();
      if (!pulled?.ok) throw new Error(pulled?.reason || 'cloud');
      if (choice === 'merge') {
        const merged = mergeGuestThemeSnapshot(snapshot);
        if (!merged.ok) throw new Error(merged.reason || 'merge');
      }
    } catch (error) {
      writeThemeStorage(THEME_GUEST_SNAP_KEY, snapshot || {});
      return {
        ok: false,
        choice,
        reason: error?.message || 'network',
        kind: THEME_FAULT_KIND.NETWORK,
      };
    }
    return { ok: true, choice };
  }
  if (choice === 'local') {
    setOverlayLocalDress(false);
    const themeId = snapshot?.themeId || getDefaultThemeId();
    const themeResult = await persistActiveTheme(themeId);
    const dressResults = await Promise.all(
      Object.entries(snapshot?.localDress || {}).map(([groupId, itemId]) => (
        persistLocalDress(groupId, itemId)
      )),
    );
    if (!themeResult?.ok || dressResults.some((result) => !result?.ok)) {
      return {
        ok: false,
        choice,
        reason: 'apply',
        kind: THEME_FAULT_KIND.USER,
      };
    }
    setOverlayLocalDress(Boolean(snapshot?.overlay));
    writeThemeStorage(THEME_GUEST_SNAP_KEY, '');
    return { ok: true, choice };
  }
  return { ok: false, reason: 'choice' };
}
