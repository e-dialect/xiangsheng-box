import { isLoggedIn } from '@/services/authGuard';
import {
  bindThemeNetworkFlush,
  clearThemeLocalState,
  currentThemeSession,
  flushThemeCloudQueue,
  guestThemeSnapshot,
  handleThemeAccountLogin,
  notifyThemePreviewStyleHydrated,
  readThemeStorage,
  setThemeCatalogFetcher,
  setThemeCloudFlusher,
  setThemeMemberFetcher,
  THEME_CATALOG_VERSION_KEY,
  upsertCatalogCacheItem,
  writeCachedRemoteStyle,
} from '@/services/themeFault';
import {
  clearThemeStyleCache,
  currentTerminal,
  fromCurrentConfig,
  fromDecorationItem,
  fromThemeItem,
  THEME_API_PATHS,
  toCollectList,
  toCurrentConfig,
  toSavedMix,
} from '@/services/themeSchema';
import {
  bindThemeRuntimeAdapters,
  themeRuntime,
} from '@/services/themeRuntime';
import { request } from '@/utils/httpClient';

const silent = {
  silent: true,
  loading: false,
  redirectOnUnauthorized: false,
  timeout: 15000,
};

async function fetchPaged(path) {
  const pageSize = 100;
  const collected = [];
  let catalogVersion = 1;
  let page = 1;
  /* Catalog pages must follow `next`; fetching them in parallel would skip or duplicate rows. */
  /* eslint-disable no-await-in-loop */
  while (page <= 30) {
    // Catalog pages are cursor-like: the next request depends on this response.
    // eslint-disable-next-line no-await-in-loop
    const data = await request('GET', path, { page, page_size: pageSize }, {
      ...silent,
      auth: false,
    });
    catalogVersion = data?.catalog_version || catalogVersion;
    const rows = data?.results || [];
    collected.push(...rows);
    if (!data?.next || rows.length === 0) break;
    page += 1;
  }
  /* eslint-enable no-await-in-loop */
  return {
    results: collected,
    catalog_version: catalogVersion,
  };
}

const detailInflight = new Map();

function normalizeCachedItems(rows, mapper) {
  if (!Array.isArray(rows)) return [];
  return rows
    .map((row) => {
      if (!row || typeof row !== 'object') return null;
      if (!row.id && (row.theme_id || row.decoration_id)) {
        return mapper(row);
      }
      return { ...row };
    })
    .filter(Boolean);
}

export async function fetchThemeCatalog() {
  const settled = await Promise.allSettled([
    fetchPaged(THEME_API_PATHS.themes),
    fetchPaged(THEME_API_PATHS.decorations),
  ]);
  const themes = settled[0];
  const decorations = settled[1];
  if (themes.status === 'rejected' && decorations.status === 'rejected') {
    throw themes.reason;
  }
  const themesFailed = themes.status === 'rejected';
  const dressesFailed = decorations.status === 'rejected';
  const themePage = !themesFailed
    ? themes.value
    : { results: [], catalog_version: 0 };
  const dressPage = !dressesFailed
    ? decorations.value
    : { results: [], catalog_version: 0 };
  const mappedThemes = !themesFailed
    ? (themePage.results || []).map(fromThemeItem).filter(Boolean)
    : normalizeCachedItems(readThemeStorage('theme_cache'), fromThemeItem);
  const mappedDresses = !dressesFailed
    ? (dressPage.results || []).map(fromDecorationItem).filter(Boolean)
    : normalizeCachedItems(readThemeStorage('decoration_cache'), fromDecorationItem);
  const result = {
    themes: mappedThemes,
    dresses: mappedDresses,
    catalog_version: themePage.catalog_version || dressPage.catalog_version || 1,
  };
  if (themesFailed || dressesFailed) {
    result.partial = {
      themes: themesFailed,
      dresses: dressesFailed,
    };
  }
  return result;
}

export async function fetchThemeDetail(themeId) {
  const id = String(themeId || '').trim();
  if (!id) return null;
  const key = `theme:${id}:${readThemeStorage(THEME_CATALOG_VERSION_KEY)}`;
  if (detailInflight.has(key)) return detailInflight.get(key);
  const task = request(
    'GET',
    `${THEME_API_PATHS.themes}${encodeURIComponent(id)}/`,
    {},
    { ...silent, auth: false },
  )
    .then((dto) => fromThemeItem(dto))
    .finally(() => {
      detailInflight.delete(key);
    });
  detailInflight.set(key, task);
  return task;
}

export async function fetchDecorationDetail(decorationId) {
  const id = String(decorationId || '').trim();
  if (!id) return null;
  const key = `dress:${id}:${readThemeStorage(THEME_CATALOG_VERSION_KEY)}`;
  if (detailInflight.has(key)) return detailInflight.get(key);
  const task = request(
    'GET',
    `${THEME_API_PATHS.decorations}${encodeURIComponent(id)}/`,
    {},
    { ...silent, auth: false },
  )
    .then((dto) => fromDecorationItem(dto))
    .finally(() => {
      detailInflight.delete(key);
    });
  detailInflight.set(key, task);
  return task;
}

export async function fetchThemeMemberStatus() {
  const data = await request('GET', THEME_API_PATHS.entitlement, {}, silent);
  return {
    is_member: Boolean(data?.is_member),
    creator_unlocked: Boolean(data?.creator_unlocked),
    activity_ids: Array.isArray(data?.activity_ids) ? data.activity_ids : [],
  };
}

export async function fetchThemeConfig() {
  return request('GET', THEME_API_PATHS.config, {}, silent);
}

function collectKey(row) {
  return `${row.item_type}:${row.item_id}`;
}

async function syncCollects(favorites, isCurrent) {
  if (!favorites || !isCurrent()) return;
  const local = toCollectList(favorites).collect_list || [];
  const remote = await request('GET', THEME_API_PATHS.collects, {}, silent);
  if (!isCurrent()) return;
  const remoteList = remote?.collect_list || [];
  const remoteKeys = new Set(remoteList.map(collectKey));
  const localKeys = new Set(local.map(collectKey));
  await Promise.all(local
    .filter((row) => !remoteKeys.has(collectKey(row)))
    .map((row) => request('POST', THEME_API_PATHS.collects, {
      item_id: row.item_id,
      item_type: row.item_type,
    }, silent)));
  if (!isCurrent()) return;
  await Promise.all(remoteList
    .filter((row) => !localKeys.has(collectKey(row)))
    .map((row) => request(
      'DELETE',
      `${THEME_API_PATHS.collects}${row.item_id}/?item_type=${encodeURIComponent(row.item_type)}`,
      {},
      silent,
    )));
}

async function syncMixes(outfits, isCurrent) {
  if (!Array.isArray(outfits) || !isCurrent()) return;
  const local = outfits.map((outfit) => toSavedMix(outfit)).filter(Boolean);
  const remote = await request('GET', THEME_API_PATHS.mixes, {}, silent);
  if (!isCurrent()) return;
  const remoteList = Array.isArray(remote) ? remote : [];
  const remoteById = new Map(remoteList.map((row) => [row.mix_id, row]));
  const remoteIds = new Set(remoteList.map((row) => row.mix_id));
  const localIds = new Set(local.map((row) => row.mix_id));
  await Promise.all(local
    .filter((row) => !remoteIds.has(row.mix_id))
    .map((row) => request('POST', THEME_API_PATHS.mixes, row, silent)));
  if (!isCurrent()) return;
  await Promise.all(local
    .filter((row) => (
      remoteById.has(row.mix_id)
      && remoteById.get(row.mix_id)?.mix_name !== row.mix_name
    ))
    .map((row) => request(
      'PATCH',
      `${THEME_API_PATHS.mixes}${row.mix_id}/`,
      { mix_name: row.mix_name },
      silent,
    )));
  if (!isCurrent()) return;
  await Promise.all(remoteList
    .filter((row) => !localIds.has(row.mix_id))
    .map((row) => request('DELETE', `${THEME_API_PATHS.mixes}${row.mix_id}/`, {}, silent)));
}

export async function flushThemeConfig(payload = {}, isCurrent = currentThemeSession()) {
  const body = toCurrentConfig({
    themeId: payload.themeId,
    localDress: payload.localDress || {},
    overlay: payload.overlay !== false,
    recent: payload.recent || [],
  });
  await request('PUT', THEME_API_PATHS.config, {
    ...body,
    platform: currentTerminal(),
  }, silent);
  let syncFailed = false;
  try {
    await syncCollects(payload.favorites, isCurrent);
    await syncMixes(payload.outfits, isCurrent);
  } catch {
    syncFailed = true;
  }
  return { ok: true, syncFailed };
}

function restoreCachedCatalogIntoRuntime(runtime) {
  const catalog = runtime.defaultCatalog?.() || { themes: [], dresses: [] };
  const existingThemeIds = new Set((catalog.themes || []).map((row) => row.id));
  const existingDressIds = new Set((catalog.dresses || []).map((row) => row.id));
  const cachedThemes = normalizeCachedItems(readThemeStorage('theme_cache'), fromThemeItem)
    .filter((row) => row.id && !existingThemeIds.has(row.id));
  const cachedDresses = normalizeCachedItems(
    readThemeStorage('decoration_cache'),
    fromDecorationItem,
  ).filter((row) => row.id && !existingDressIds.has(row.id));
  if (cachedThemes.length || cachedDresses.length) {
    try {
      const persistedVersion = Number(readThemeStorage(THEME_CATALOG_VERSION_KEY) || 0);
      runtime.mergeRemoteCatalog({
        seed_version: persistedVersion,
        ...(cachedThemes.length ? { themes: cachedThemes } : {}),
        ...(cachedDresses.length ? { dresses: cachedDresses } : {}),
      });
    } catch {
      // Ignore unbound runtime adapters in isolated unit tests.
    }
  }
}

async function hydrateCloudConfigRemoteStyles(config, runtime) {
  if (!config || typeof config !== 'object') return false;
  restoreCachedCatalogIntoRuntime(runtime);
  const catalog = runtime.defaultCatalog?.() || { themes: [], dresses: [] };
  let changed = false;
  const themeId = String(config.global_theme_id || '').trim();
  const remoteTheme = (catalog.themes || []).find((row) => row.id === themeId);
  const needsThemeDetail = Boolean(
    themeId
    && themeId !== 'default'
    && (!remoteTheme || remoteTheme.needsStyleHydration),
  );
  if (needsThemeDetail) {
    try {
      const detail = await fetchThemeDetail(themeId);
      if (detail) {
        runtime.mergeRemoteCatalog({ themes: [detail] });
        if (!remoteTheme) {
          upsertCatalogCacheItem('theme', detail);
        }
        if (detail.style_json && Object.keys(detail.style_json).length) {
          writeCachedRemoteStyle('theme', themeId, detail.style_json);
        }
        changed = true;
      }
    } catch {
      // Missing/404 or offline remote theme gracefully falls back to default.
    }
  }
  const dressIds = [...new Set(
    Object.values(config.decoration_map || {})
      .map((id) => String(id || '').trim())
      .filter(Boolean),
  )];
  const missingDresses = dressIds.filter((id) => {
    const matched = (catalog.dresses || []).find((row) => row.id === id);
    return !matched || matched.needsStyleHydration;
  });
  if (missingDresses.length) {
    await Promise.all(missingDresses.map(async (id) => {
      const wasInCatalog = Boolean((catalog.dresses || []).find((row) => row.id === id));
      try {
        const detail = await fetchDecorationDetail(id);
        if (detail) {
          runtime.mergeRemoteCatalog({ dresses: [detail] });
          if (!wasInCatalog) {
            upsertCatalogCacheItem('dress', detail);
          }
          if (detail.style_json && Object.keys(detail.style_json).length) {
            writeCachedRemoteStyle('dress', id, detail.style_json);
          }
          changed = true;
        }
      } catch {
        // Keep base decoration fallback if detail request fails or returns 404.
      }
    }));
  }
  if (changed) clearThemeStyleCache();
  return changed;
}

export async function pullThemeCloudState(isCurrent = currentThemeSession()) {
  if (!isLoggedIn()) return { ok: false, reason: 'guest' };
  if (guestThemeSnapshot()) return { ok: false, reason: 'merge-pending' };
  const pending = await flushThemeCloudQueue(isCurrent);
  if (!isCurrent()) return { ok: false, reason: 'session-changed' };
  if (!pending.ok) return { ok: false, reason: 'sync-pending' };
  const config = await fetchThemeConfig();
  if (!isCurrent()) return { ok: false, reason: 'session-changed' };
  const runtime = themeRuntime();
  await hydrateCloudConfigRemoteStyles(config, runtime);
  if (!isCurrent()) return { ok: false, reason: 'session-changed' };
  runtime.hydrateFromCloudConfig(config);
  try {
    const remote = await request('GET', THEME_API_PATHS.collects, {}, silent);
    if (!isCurrent()) return { ok: false, reason: 'session-changed' };
    runtime.hydrateFavoriteMap(remote?.collect_list);
  } catch {
    // Keep local favorites; apply/config already landed.
  }
  try {
    if (!isCurrent()) return { ok: false, reason: 'session-changed' };
    const mixes = await request('GET', THEME_API_PATHS.mixes, {}, silent);
    if (!isCurrent()) return { ok: false, reason: 'session-changed' };
    if (Array.isArray(mixes)) runtime.hydrateSavedOutfits(mixes);
  } catch {
    // Keep local mixes; config already landed.
  }
  return { ok: true, config };
}

export async function afterThemeLogin(userId, isCurrent = currentThemeSession()) {
  const result = await handleThemeAccountLogin(userId);
  if (!result.merge && isCurrent()) {
    try {
      await pullThemeCloudState(isCurrent);
    } catch {
      // Keep the local snapshot; theme-center can retry.
    }
  }
  return result;
}

export function afterThemeLogout() {
  clearThemeLocalState();
}

export async function applyThemeRemote(itemType, itemId) {
  return request('POST', THEME_API_PATHS.apply, {
    item_type: itemType,
    item_id: itemId,
    platform: currentTerminal(),
  }, silent);
}

export async function claimThemeRemote(itemType, itemId) {
  return request('POST', THEME_API_PATHS.entitlement, {
    item_type: itemType,
    item_id: itemId,
  }, silent);
}

export async function collectThemeRemote(itemType, itemId) {
  return request('POST', THEME_API_PATHS.collects, {
    item_id: itemId,
    item_type: itemType,
  }, silent);
}

export async function uncollectThemeRemote(itemType, itemId) {
  return request(
    'DELETE',
    `${THEME_API_PATHS.collects}${itemId}/?item_type=${encodeURIComponent(itemType)}`,
    {},
    silent,
  );
}

export function createMixRemote(payload) {
  return request('POST', THEME_API_PATHS.mixes, payload, silent);
}

export function renameMixRemote(mixId, name) {
  return request('PATCH', `${THEME_API_PATHS.mixes}${mixId}/`, { mix_name: name }, silent);
}

export function deleteMixRemote(mixId) {
  return request('DELETE', `${THEME_API_PATHS.mixes}${mixId}/`, {}, silent);
}

function maybeHydratePreviewStyle(event, itemId) {
  if (event !== 'theme_preview_click' || !itemId) return;
  const runtime = themeRuntime();
  const catalog = runtime.defaultCatalog?.() || { themes: [], dresses: [] };
  const themeMatch = (catalog.themes || []).find((row) => row.id === itemId);
  if (themeMatch?.needsStyleHydration) {
    fetchThemeDetail(itemId)
      .then((detail) => {
        if (detail?.style_json && Object.keys(detail.style_json).length) {
          runtime.mergeRemoteCatalog({ themes: [detail] });
          clearThemeStyleCache();
          notifyThemePreviewStyleHydrated({ kind: 'theme', id: itemId });
        }
      })
      .catch(() => null);
    return;
  }
  const dressMatch = (catalog.dresses || []).find((row) => row.id === itemId);
  if (dressMatch?.needsStyleHydration) {
    fetchDecorationDetail(itemId)
      .then((detail) => {
        if (detail?.style_json && Object.keys(detail.style_json).length) {
          runtime.mergeRemoteCatalog({ dresses: [detail] });
          clearThemeStyleCache();
          notifyThemePreviewStyleHydrated({ kind: 'dress', id: itemId });
        }
      })
      .catch(() => null);
  }
}

export function postThemeEvent(event, itemId = '') {
  maybeHydratePreviewStyle(event, itemId);
  return request('POST', THEME_API_PATHS.events, {
    event,
    item_id: itemId || '',
  }, {
    ...silent,
    auth: isLoggedIn(),
  }).catch(() => null);
}

export function bindThemeAdapters() {
  setThemeCatalogFetcher(fetchThemeCatalog);
  setThemeCloudFlusher(flushThemeConfig);
  setThemeMemberFetcher(fetchThemeMemberStatus);
  bindThemeNetworkFlush();
}

export { fromCurrentConfig };

bindThemeRuntimeAdapters({
  postThemeEvent,
  pullThemeCloudState,
});
