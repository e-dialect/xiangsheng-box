import { shallowMount, flushPromises } from '@vue/test-utils';
import {
  afterEach, beforeEach, expect, it, vi,
} from 'vitest';
import AppShell from '@/components/AppShell.vue';
import PageShell from '@/components/PageShell.vue';
import {
  GLOBAL_THEMES, LOCAL_DRESS_ITEMS, THEME_OVERLAY_STORAGE_KEY, THEME_PACK_STORAGE_KEY,
  getThemeById, getDressItem, resetThemeSessionState, mergeRemoteCatalog,
} from '@/services/themeCenter';
import {
  bindThemeNetworkFlush, loadThemeCatalog, readCachedRemoteStyle, resetThemeFaultAdapters,
  setThemeCatalogFetcher, THEME_ACTIVE_STYLE_CACHE_KEY, THEME_CATALOG_VERSION_KEY,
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
