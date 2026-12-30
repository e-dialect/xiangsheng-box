import { shallowMount, flushPromises } from '@vue/test-utils';
import {
  afterEach, beforeEach, expect, it, vi,
} from 'vitest';
import { postThemeEvent, pullThemeCloudState } from '@/services/themeApi';
import AppShell from '@/components/AppShell.vue';
import PageShell from '@/components/PageShell.vue';
import {
  GLOBAL_THEMES, LOCAL_DRESS_ITEMS, THEME_OVERLAY_STORAGE_KEY, THEME_PACK_STORAGE_KEY,
  getThemeById, getDressItem, resetThemeSessionState, mergeRemoteCatalog,
} from '@/services/themeCenter';
import {
  bindThemeNetworkFlush, loadThemeCatalog, readCachedRemoteStyle, resetThemeFaultAdapters,
  onThemePreviewStyleHydrated, setThemeCatalogFetcher,
  THEME_ACTIVE_STYLE_CACHE_KEY, THEME_CATALOG_VERSION_KEY,
  writeCachedRemoteStyle,
} from '@/services/themeFault';

const theme = {
  id: 'remote-bay', name: '湾', available: true, access: 'free',
};
const dress = {
  id: 'remote-card', name: '卡', available: true, access: 'free', group: 'cards', component_type: 'card',
};
const catalog = (version) => ({
  catalog_version: version, themes: [theme, { ...theme, id: 'remote-other' }], dresses: [dress],
});
let store;
let reconnect;
let version;
function dropMemory() {
  resetThemeSessionState();
  [GLOBAL_THEMES, LOCAL_DRESS_ITEMS].forEach((list) => {
    list.filter((item) => item.remoteOnly).forEach((item) => list.splice(list.indexOf(item), 1));
  });
}
function reply(url, radius = '22px') {
  const item = url.endsWith('/themes/remote-bay/')
    ? { theme_id: theme.id, name: theme.name, style_json: { navBackground: '#123456' } }
    : {
      decoration_id: dress.id,
      name: dress.name,
      component_type: 'card',
      group: 'cards',
      style_json: { borderRadius: radius },
    };
  return { statusCode: 200, data: { ...item, privilege_type: 'free', status: 'available' } };
}

beforeEach(async () => {
  resetThemeFaultAdapters();
  version = 10;
  store = {
    [THEME_PACK_STORAGE_KEY]: theme.id,
    [THEME_OVERLAY_STORAGE_KEY]: '0',
    ui_local_dress: { cards: dress.id },
  };
  vi.stubGlobal('uni', {
    $on: vi.fn(),
    $off: vi.fn(),
    $emit: vi.fn(),
    getStorageSync: (key) => store[key] ?? '',
    setStorageSync: (key, value) => { store[key] = value; },
    removeStorageSync: (key) => { delete store[key]; },
    getSystemInfoSync: () => ({ theme: 'light', uniPlatform: 'web' }),
    onNetworkStatusChange: (callback) => { reconnect = callback; },
    request: vi.fn(async ({ url }) => reply(url)),
  });
  setThemeCatalogFetcher(async () => catalog(version));
  const old = await loadThemeCatalog();
  writeCachedRemoteStyle('theme', theme.id, { navBackground: '#abcdef' });
  writeCachedRemoteStyle('dress', dress.id, { borderRadius: '11px' });
  mergeRemoteCatalog(old.data);
  expect(getDressItem(dress.id).remoteStyle.borderRadius).toBe('11px');
  version = 11;
  bindThemeNetworkFlush();
});

afterEach(() => {
  dropMemory();
  resetThemeFaultAdapters();
  vi.unstubAllGlobals();
});

it('rehydrates only selected items outside theme center, including guest shell remounts', async () => {
  reconnect({ isConnected: false });
  expect(uni.request).not.toHaveBeenCalled();
  reconnect({ isConnected: true });
  await flushPromises();
  expect(getThemeById(theme.id).needsStyleHydration).toBe(false);
  expect(getDressItem(dress.id).needsStyleHydration).toBe(false);
  expect(getThemeById('remote-other').needsStyleHydration).toBe(true);
  expect(store[THEME_ACTIVE_STYLE_CACHE_KEY].version).toBe(11);
  expect(readCachedRemoteStyle('theme', theme.id)).toEqual({ navBackground: '#123456' });
  expect(readCachedRemoteStyle('dress', dress.id)).toEqual({ borderRadius: '22px' });
  [PageShell, AppShell].forEach((shell) => {
    dropMemory();
    const wrapper = shallowMount(shell, { props: { title: '乡音', active: 'listen' } });
    expect(wrapper.vm.outfitVars['--dress-card-border-radius']).toBe('22px');
    expect(getThemeById(theme.id).remoteStyle.navBackground).toBe('#123456');
    wrapper.unmount();
  });
  expect(uni.request.mock.calls.filter(([{ url }]) => /remote-/.test(url))).toHaveLength(2);
  expect(store[THEME_CATALOG_VERSION_KEY]).toBe(11);
});

it('ignores older catalogs and isolates detail requests across two reconnect versions', async () => {
  let finish;
  uni.request.mockImplementation(({ url }) => {
    if (version === 11 && url.includes('remote-card')) {
      return new Promise((resolve) => { finish = () => resolve(reply(url, '16px')); });
    }
    return Promise.resolve(reply(url));
  });
  reconnect({ isConnected: true });
  await flushPromises();
  expect(finish).toBeTypeOf('function');
  version = 12;
  reconnect({ isConnected: true });
  await flushPromises();
  expect(readCachedRemoteStyle('dress', dress.id)).toEqual({ borderRadius: '22px' });
  finish();
  await flushPromises();
  version = 10;
  reconnect({ isConnected: true });
  await flushPromises();
  expect(store[THEME_CATALOG_VERSION_KEY]).toBe(12);
  expect(store[THEME_ACTIVE_STYLE_CACHE_KEY].version).toBe(12);
  expect(getDressItem(dress.id).remoteStyle.borderRadius).toBe('22px');
  expect(readCachedRemoteStyle('dress', dress.id)).toEqual({ borderRadius: '22px' });
});

it('keeps successful details, retries missing styles and respects revoked access', async () => {
  uni.request.mockImplementation(async ({ url }) => {
    if (url.includes('remote-card')) throw new Error('offline');
    return reply(url);
  });
  reconnect({ isConnected: true });
  await flushPromises();
  expect(readCachedRemoteStyle('theme', theme.id)).toEqual({ navBackground: '#123456' });
  expect(readCachedRemoteStyle('dress', dress.id)).toBeNull();
  expect(getDressItem(dress.id).needsStyleHydration).toBe(true);
  uni.request.mockImplementation(async ({ url }) => reply(url));
  reconnect({ isConnected: true });
  await flushPromises();
  expect(readCachedRemoteStyle('dress', dress.id)).toEqual({ borderRadius: '22px' });
  uni.request.mockClear();
  setThemeCatalogFetcher(async () => ({
    catalog_version: 12, themes: [{ ...theme, access: 'member' }], dresses: [],
  }));
  reconnect({ isConnected: true });
  await flushPromises();
  expect(getThemeById(theme.id).access).toBe('member');
  expect(getDressItem(dress.id)).toBeNull();
  expect(readCachedRemoteStyle('theme', theme.id)).toBeNull();
  expect(uni.request.mock.calls.some(([{ url }]) => url.includes('remote-'))).toBe(false);
});

it('does not persist a deselected item if its detail arrives after the switch', async () => {
  let finish;
  uni.request.mockImplementation(({ url }) => {
    if (url.includes('remote-card')) {
      return new Promise((resolve) => { finish = () => resolve(reply(url)); });
    }
    return Promise.resolve(reply(url));
  });
  reconnect({ isConnected: true });
  await flushPromises();
  store.ui_local_dress = {};
  finish();
  await flushPromises();
  expect(readCachedRemoteStyle('dress', dress.id)).toBeNull();
  expect(getDressItem(dress.id).needsStyleHydration).toBe(true);
  expect(readCachedRemoteStyle('theme', theme.id)).toEqual({ navBackground: '#123456' });
});

it.each([
  ['theme', theme, getThemeById],
  ['dress', dress, getDressItem],
])('rejects a late %s preview after removal or replacement, but accepts current details', async (kind, item, lookup) => {
  const pending = [];
  uni.request.mockImplementation(({ method, url }) => {
    if (method === 'POST') return Promise.resolve({ statusCode: 202, data: {} });
    return new Promise((resolve) => { pending.push(() => resolve(reply(url))); });
  });
  const notified = vi.fn();
  const unsubscribe = onThemePreviewStyleHydrated(notified);
  async function startPreview() {
    version += 1;
    mergeRemoteCatalog((await loadThemeCatalog()).data);
    expect(lookup(item.id).needsStyleHydration).toBe(true);
    await postThemeEvent('theme_preview_click', item.id);
    expect(pending).toHaveLength(1);
  }
  try {
    await startPreview();
    version += 1;
    setThemeCatalogFetcher(async () => ({ catalog_version: version, themes: [], dresses: [] }));
    mergeRemoteCatalog((await loadThemeCatalog()).data);
    pending.shift()();
    await flushPromises();
    expect(lookup(item.id)).toBeNull();
    expect(notified).not.toHaveBeenCalled();

    setThemeCatalogFetcher(async () => catalog(version));
    await startPreview();
    version += 1;
    const updated = {
      ...item, name: '新版', access: 'member', style_json: { borderRadius: '30px' },
    };
    setThemeCatalogFetcher(async () => ({
      catalog_version: version,
      themes: kind === 'theme' ? [updated] : [],
      dresses: kind === 'dress' ? [updated] : [],
    }));
    mergeRemoteCatalog((await loadThemeCatalog()).data);
    pending.shift()();
    await flushPromises();
    expect(lookup(item.id)).toMatchObject({
      name: '新版', access: 'member', remoteStyleVersion: version, remoteStyle: updated.style_json,
    });
    expect(notified).not.toHaveBeenCalled();

    setThemeCatalogFetcher(async () => catalog(version));
    await startPreview();
    pending.shift()();
    await flushPromises();
    expect(lookup(item.id).needsStyleHydration).toBe(false);
    expect(notified).toHaveBeenCalledWith({ kind, id: item.id });
    expect(readCachedRemoteStyle(kind, item.id)).toBeNull();
  } finally {
    unsubscribe();
  }
});

it.each([
  ['theme', theme, getThemeById],
  ['dress', dress, getDressItem],
])('discards a late cloud %s detail after the catalog prunes the item', async (kind, item, lookup) => {
  store.token = 'member';
  mergeRemoteCatalog((await loadThemeCatalog()).data);
  let finish;
  uni.request.mockImplementation(({ url }) => {
    if (url.includes('remote-')) {
      return new Promise((resolve) => { finish = () => resolve(reply(url)); });
    }
    const config = {
      global_theme_id: kind === 'theme' ? item.id : 'default',
      decoration_map: kind === 'dress' ? { cards: item.id } : {},
    };
    return Promise.resolve({ statusCode: 200, data: url.endsWith('/config/') ? config : {} });
  });
  const pull = pullThemeCloudState();
  await flushPromises();
  expect(finish).toBeTypeOf('function');
  setThemeCatalogFetcher(async () => ({ catalog_version: 12, themes: [], dresses: [] }));
  mergeRemoteCatalog((await loadThemeCatalog()).data);
  finish();
  await pull;
  expect(lookup(item.id)).toBeNull();
  expect(readCachedRemoteStyle(kind, item.id)).toBeNull();
  expect(store[kind === 'theme' ? 'theme_cache' : 'decoration_cache']).toEqual([]);
});

it.each([
  ['theme', theme, getThemeById, dress, getDressItem],
  ['dress', dress, getDressItem, theme, getThemeById],
])('updates only the successful %s side on a partial reconnect', async (
  kind,
  item,
  lookup,
  fallback,
  lookupFallback,
) => {
  const partial = { themes: kind !== 'theme', dresses: kind !== 'dress' };
  setThemeCatalogFetcher(async () => ({ ...catalog(version), partial }));
  const oldStyle = lookupFallback(fallback.id).remoteStyle;
  const expected = kind === 'theme' ? { navBackground: '#123456' } : { borderRadius: '22px' };
  reconnect({ isConnected: true });
  await flushPromises();
  expect(lookup(item.id).remoteStyle).toEqual(expected);
  expect(lookup(item.id).remoteStyleVersion).toBe(11);
  expect(readCachedRemoteStyle(kind, item.id)).toEqual(expected);
  expect(lookupFallback(fallback.id).remoteStyle).toEqual(oldStyle);
  expect(lookupFallback(fallback.id).remoteStyleVersion).toBe(10);
  expect(store[THEME_CATALOG_VERSION_KEY]).toBe(10);
  expect(uni.request.mock.calls.filter(([{ url }]) => /remote-/.test(url))).toHaveLength(1);
  dropMemory();
  const wrapper = shallowMount(PageShell, { props: { title: '乡音' } });
  expect(lookup(item.id).remoteStyleVersion).toBe(11);
  expect(lookupFallback(fallback.id).remoteStyle).toEqual(oldStyle);
  wrapper.unmount();

  setThemeCatalogFetcher(async () => catalog(10));
  expect(await loadThemeCatalog()).toMatchObject({ ok: false, stale: true });
  setThemeCatalogFetcher(async () => catalog(11));
  reconnect({ isConnected: true });
  await flushPromises();
  expect(store[THEME_CATALOG_VERSION_KEY]).toBe(11);
  expect(readCachedRemoteStyle(kind, item.id)).toEqual(expected);
  expect(lookupFallback(fallback.id).remoteStyleVersion).toBe(11);
});

it('isolates pending dress previews when only the dress catalog advances', async () => {
  const pending = [];
  uni.request.mockImplementation(({ method, url }) => {
    if (method === 'POST') return Promise.resolve({ statusCode: 202, data: {} });
    return new Promise((resolve) => { pending.push((radius) => resolve(reply(url, radius))); });
  });
  setThemeCatalogFetcher(async () => ({
    ...catalog(version), partial: { themes: true, dresses: false },
  }));
  mergeRemoteCatalog((await loadThemeCatalog()).data);
  await postThemeEvent('theme_preview_click', dress.id);
  expect(pending).toHaveLength(1);
  version = 12;
  reconnect({ isConnected: true });
  await flushPromises();
  expect(pending).toHaveLength(2);
  pending[1]('28px');
  await flushPromises();
  pending[0]('16px');
  await flushPromises();
  expect(getDressItem(dress.id)).toMatchObject({
    remoteStyleVersion: 12, remoteStyle: { borderRadius: '28px' },
  });
  expect(readCachedRemoteStyle('dress', dress.id)).toEqual({ borderRadius: '28px' });
  expect(readCachedRemoteStyle('theme', theme.id)).toEqual({ navBackground: '#abcdef' });
});

it.each([
  ['PageShell', 'removal', PageShell],
  ['AppShell', 'revocation', AppShell],
  ['PageShell', 'partial', PageShell],
])('repaints mounted %s on %s without detail requests', async (name, change, shell) => {
  const listeners = new Set();
  uni.$on.mockImplementation((event, callback) => {
    if (event === 'theme-change') listeners.add(callback);
  });
  uni.$emit.mockImplementation((event, value) => {
    if (event === 'theme-change') listeners.forEach((callback) => callback(value));
  });
  const wrapper = shallowMount(shell, { props: { title: name, active: 'listen' } });
  try {
    expect(wrapper.vm.outfitVars).toMatchObject({
      '--dress-nav-bar-background': '#abcdef',
      '--dress-card-border-radius': '11px',
    });
    const revoked = change === 'revocation';
    const keepDress = change === 'partial';
    setThemeCatalogFetcher(async () => ({
      catalog_version: version,
      partial: { dresses: keepDress },
      themes: revoked ? [{ ...theme, access: 'member' }] : [],
      dresses: revoked ? [{ ...dress, access: 'member' }] : [],
    }));
    uni.$emit.mockClear();
    reconnect({ isConnected: true });
    await flushPromises();
    expect(uni.$emit.mock.calls.filter(([event]) => event === 'theme-change')).toHaveLength(1);
    expect(uni.request.mock.calls.some(([{ url }]) => url.includes('remote-'))).toBe(false);
    expect(wrapper.vm.outfitVars['--dress-nav-bar-background']).not.toBe('#abcdef');
    expect(readCachedRemoteStyle('theme', theme.id)).toBeNull();
    if (keepDress) {
      expect(wrapper.vm.outfitVars['--dress-card-border-radius']).toBe('11px');
      expect(readCachedRemoteStyle('dress', dress.id)).toEqual({ borderRadius: '11px' });
    } else {
      expect(wrapper.vm.outfitVars['--dress-card-border-radius']).not.toBe('11px');
      expect(readCachedRemoteStyle('dress', dress.id)).toBeNull();
    }
  } finally {
    wrapper.unmount();
  }
});
