import { flushPromises, shallowMount } from '@vue/test-utils';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';

import BaseButton from '@/components/BaseButton.vue';
import { productProfile } from '@/services/productProfile';
import {
  defaultListenName, listenTreeDialects, readListenScope, saveListenScope, stationListenDialects,
} from '@/services/listenFeed';
import EntryRecordingCard from '@/components/EntryRecordingCard.vue';
import RecordingFeed from '@/components/home/RecordingFeed.vue';
import { listAllDialects } from '@/services/guantou';
import HomePage from '@/pages/index.vue';

vi.mock('@/services/guantou', () => ({ listAllDialects: vi.fn(async () => []) }));

vi.mock('@/components/layout/DetailHost.vue', () => ({ default: { template: '<div />' } }));

vi.mock('@/services/entryRecording', () => ({
  createUsageAttestation: vi.fn(),
  listRecordings: vi.fn(),
  pageResults: vi.fn((response) => response?.results || response || []),
  primaryEntryLink: vi.fn((recording) => recording?.entry_links?.[0] || null),
}));

vi.mock('@/services/authGuard', () => ({
  isLoggedIn: vi.fn(() => false),
  requireAuth: vi.fn(() => true),
}));

vi.mock('@/services/capabilities', () => ({
  CAPABILITIES: { LISTEN_FEED: 'listen_feed' },
  ensureCapability: vi.fn(() => false),
  isCapabilityEnabled: vi.fn(() => false),
}));

vi.mock('@/services/feedback', () => ({ notify: vi.fn() }));

vi.mock('@/services/navigation', async (importOriginal) => ({
  ...await importOriginal(),
  goRecordingDetail: vi.fn(),
  goRecordingDrafts: vi.fn(),
  goCircleList: vi.fn(),
  goEntryDetail: vi.fn(),
  goHome: vi.fn(),
  goMine: vi.fn(),
  goRecord: vi.fn(),
  goSearch: vi.fn(),
}));

vi.mock('@/services/productAnalytics', () => ({
  PRODUCT_EVENTS: { LISTEN_FEED_VIEW: 'listen_feed_view' },
  trackProductEvent: vi.fn(),
}));

vi.mock('@/services/theme', () => ({
  getAccentPreference: vi.fn(() => 'pine'),
  getFontSizePreference: vi.fn(() => 'standard'),
  paintNativeChrome: vi.fn(),
  resolveTheme: vi.fn(() => 'light'),
}));

vi.mock('@/services/themeCenter', () => ({ hydrateOutfitStyle: vi.fn() }));
vi.mock('@/services/themeSchema', () => ({ getAppliedOutfitVars: vi.fn(() => ({})) }));
vi.mock('@/utils/audio', () => ({ stopAudio: vi.fn(), onExternalStop: vi.fn(() => vi.fn()) }));

const entryRecording = await import('@/services/entryRecording');
const { requireAuth, isLoggedIn } = await import('@/services/authGuard');
const { goRecord, goSearch } = await import('@/services/navigation');
const { getAppliedOutfitVars } = await import('@/services/themeSchema');

const scrollViewStub = {
  template: '<div><slot /></div>',
};

function mountFeed(tab = 'recommended', listenScope = null) {
  return shallowMount(RecordingFeed, {
    props: { tab, listenScope },
    global: {
      stubs: {
        PlatformScroll: scrollViewStub,
        'scroll-view': scrollViewStub,
      },
    },
  });
}

describe('listening feed visual states', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    isLoggedIn.mockReturnValue(false);
    globalThis.uni = { showToast: vi.fn() };
    globalThis.getApp = vi.fn(() => ({ globalData: { userInfo: {} } }));
  });

  it('keeps a stable skeleton stage while the first page is loading', async () => {
    entryRecording.listRecordings.mockReturnValue(new Promise(() => {}));

    const wrapper = mountFeed();
    await wrapper.vm.$nextTick();

    expect(wrapper.get('[data-feed-state="loading"]').exists()).toBe(true);
    expect(wrapper.findAll('.recording-feed__skeleton-button')).toHaveLength(2);
    expect(wrapper.text()).not.toContain('正在听');
    wrapper.unmount();
  });

  it('offers recording as the clear next step for an empty feed', async () => {
    entryRecording.listRecordings.mockResolvedValue({ results: [], next: null });

    isLoggedIn.mockReturnValue(true);
    getApp.mockReturnValue({ globalData: { userInfo: { primary_dialect: { id: 5 } } } });
    const wrapper = mountFeed();
    await flushPromises();

    expect(wrapper.get('[data-feed-state="empty"]').text()).toContain('等你开声');
    expect(entryRecording.listRecordings).toHaveBeenCalledWith({
      page: 1, page_size: 12, public: true,
    });
    wrapper.get('[data-feed-state="empty"]').getComponent(BaseButton).vm.$emit('click');
    await wrapper.vm.$nextTick();

    expect(requireAuth).toHaveBeenCalledWith('record_recording', { page: 'listen' });
    expect(goRecord).toHaveBeenCalledWith();
    wrapper.unmount();
  });

  it.each([
    ['following', false, '登录后查看关注的声音'],
  ])('shows scope guidance for %s (signed in: %s) before requesting recordings', async (tab, auth, title) => {
    isLoggedIn.mockReturnValue(auth);
    const wrapper = mountFeed(tab);
    await flushPromises();
    expect(entryRecording.listRecordings).not.toHaveBeenCalled();
    expect(wrapper.get('[data-feed-state="scope"]').text()).toContain(title);
    wrapper.findAllComponents(BaseButton).at(-1).vm.$emit('click');
    expect(wrapper.emitted('listen-all')).toHaveLength(1);
    wrapper.unmount();
  });

  it('lets a guest hear a chosen subtree across pages and phrase filtering', async () => {
    entryRecording.listRecordings.mockResolvedValue({ results: [], next: 'page2' });
    const wrapper = mountFeed('phrase', { id: 7, name: '江口' });
    await flushPromises();
    await wrapper.vm.loadMore();
    [1, 2].forEach((page) => {
      expect(entryRecording.listRecordings).toHaveBeenCalledWith({
        page,
        page_size: 12,
        public: true,
        recording_type: 'phrase',
        dialect_id: 7,
        dialect_scope: 'subtree',
      });
    });
    wrapper.unmount();
  });

  it('offers discovery when the followed feed is empty', async () => {
    isLoggedIn.mockReturnValue(true);
    entryRecording.listRecordings.mockResolvedValue({ results: [] });
    const wrapper = mountFeed('following');
    await flushPromises();
    expect(entryRecording.listRecordings).toHaveBeenCalledWith(
      expect.objectContaining({ following: true }),
    );
    expect(wrapper.text()).toContain('暂无新录音');
    wrapper.unmount();
  });

  it('keeps a visible retry path when loading fails', async () => {
    entryRecording.listRecordings.mockRejectedValue(new Error('offline'));

    const wrapper = mountFeed();
    await flushPromises();

    expect(wrapper.get('[data-feed-state="error"]').attributes('role')).toBe('alert');
    expect(wrapper.text()).toContain('录音加载失败，请稍后重试');
    wrapper.get('[data-feed-state="error"]').getComponent(BaseButton).vm.$emit('click');
    await flushPromises();

    expect(entryRecording.listRecordings).toHaveBeenCalledTimes(2);
    wrapper.unmount();
  });

  it('shows the recording list without claiming playback before a tap', async () => {
    entryRecording.listRecordings.mockResolvedValue({
      results: [{ id: 11, entry_links: [] }],
      next: null,
    });

    const wrapper = mountFeed();
    await flushPromises();

    expect(wrapper.get('.recording-feed__list-title').text()).toContain('真人录音');
    expect(wrapper.get('[data-feed-state="normal"]').getComponent(EntryRecordingCard).props('listenFeed')).toBe(true);
    expect(wrapper.text()).not.toContain('已载入');
    expect(wrapper.findAllComponents(EntryRecordingCard)).toHaveLength(1);
    await wrapper.setData({ featured: { id: 11, entry_links: [] } });
    expect(wrapper.findAllComponents(EntryRecordingCard)).toHaveLength(1);
    expect(wrapper.get('.recording-feed__discovery').findComponent(EntryRecordingCard).exists()).toBe(true);
    wrapper.unmount();
  });

  it('renders paginated recordings through the same themed card component', async () => {
    entryRecording.listRecordings
      .mockResolvedValueOnce({
        results: [{ id: 11, entry_links: [] }],
        next: '/recordings/?page=2',
      })
      .mockResolvedValueOnce({
        results: [{ id: 12, entry_links: [] }],
        next: null,
      });

    const wrapper = mountFeed();
    await flushPromises();
    await wrapper.vm.loadMore();
    await flushPromises();

    expect(wrapper.findAllComponents(EntryRecordingCard)).toHaveLength(2);
    expect(wrapper.vm.items.map((item) => item.id)).toEqual([11, 12]);
    wrapper.unmount();
  });

  it('turns off the looping skeleton animation for reduced motion', () => {
    const source = readFileSync(
      resolve(process.cwd(), 'src/components/home/RecordingFeed.vue'),
      'utf8',
    );

    expect(source).toContain('@media (prefers-reduced-motion: reduce)');
    expect(source).toMatch(/recording-feed__skeleton-line,[\s\S]*animation: none/);
  });
});

describe('listening maintenance state', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    globalThis.uni = {
      $off: vi.fn(),
      $on: vi.fn(),
      getStorageSync: vi.fn(() => ''),
    };
    globalThis.getApp = vi.fn(() => ({ globalData: { userInfo: {} } }));
  });

  it('keeps search available when the recording stream is disabled', async () => {
    const wrapper = shallowMount(HomePage, {
      global: { stubs: { DualPaneFrame: scrollViewStub } },
    });

    expect(wrapper.get('[data-feed-state="maintenance"]').text()).toContain('录音流正在维护');
    expect(wrapper.findComponent(RecordingFeed).exists()).toBe(false);
    wrapper.get('[data-feed-state="maintenance"]').getComponent(BaseButton).vm.$emit('click');
    await wrapper.vm.$nextTick();

    expect(goSearch).toHaveBeenCalledWith();
    wrapper.unmount();
  });

  it('discards a previous login session’s slower catalog without reopening its picker', async () => {
    let complete;
    let check;
    listAllDialects.mockImplementationOnce((current) => new Promise((resolveCatalog) => {
      complete = resolveCatalog;
      check = current;
    }));
    const wrapper = shallowMount(HomePage, { global: { stubs: { DualPaneFrame: scrollViewStub } } });
    const opened = wrapper.vm.openScopePicker();
    uni.getStorageSync.mockImplementation((key) => ({ token: 'second-session', id: 42 }[key] || ''));
    const next = [{ id: 9, qualified_code: 'B', name: '乙' }];
    listAllDialects.mockResolvedValueOnce(next);
    wrapper.vm.syncListenScope();
    expect(check()).toBe(false);
    complete([{ id: 4, qualified_code: 'A', name: '甲' }]);
    await opened;
    await flushPromises();
    expect(wrapper.vm.dialects).toEqual(next);
    expect(wrapper.vm.scopePickerVisible).toBe(false);
    wrapper.unmount();
  });

  it('updates outfit variables without rebuilding cached feeds', async () => {
    getAppliedOutfitVars.mockReturnValue({
      '--dress-card-background': 'var(--accent-subtle-color)',
    });
    const wrapper = shallowMount(HomePage, {
      global: { stubs: { DualPaneFrame: scrollViewStub } },
    });
    wrapper.vm.visitedTabs = ['today', 'recommended'];
    wrapper.vm.feedRevision = 3;

    wrapper.vm.handleThemeChange({ accent: 'tea' });
    await wrapper.vm.$nextTick();

    expect(wrapper.vm.feedRevision).toBe(3);
    expect(wrapper.vm.visitedTabs).toEqual(['today', 'recommended']);
    expect(wrapper.vm.outfitVars).toEqual({
      '--dress-card-background': 'var(--accent-subtle-color)',
    });
    wrapper.unmount();
  });
});

describe('listening range on this device', () => {
  it('uses only the five published zone IDs in the station tree and retains historical points in the precise picker', () => {
    const root = '闽.莆仙';
    const zones = ['洋面', '山海', '仙溪', '北山', '下路'].map((name, index) => ({
      name, qualified_code: root + '.' + name, id: 100 + index,
    }));
    const point = { name: '点甲', qualified_code: root + '.旧关联.点甲', id: 7 };
    const other = { name: '乙', qualified_code: root + '乙', id: 8 };
    const rows = stationListenDialects([...zones, point, other], root);
    expect(rows.map((row) => row.id)).toEqual([100, 101, 102, 103, 104, 7]);
    expect(listenTreeDialects(rows)).toEqual(zones);
    expect(listenTreeDialects(stationListenDialects([point], root))).toEqual([point]);
  });

  it('isolates the active station, accounts and guests and resets to the whole station', () => {
    const originalStation = productProfile.key;
    const originalDialect = productProfile.default_dialect;
    const values = new Map();
    globalThis.uni = {
      getStorageSync: (key) => values.get(key),
      setStorageSync: (key, value) => values.set(key, value),
      removeStorageSync: (key) => values.delete(key),
    };
    try {
      productProfile.key = 'pxm';
      productProfile.default_dialect = '闽.莆仙';
      const dialect = { id: 7, name: '江口', qualified_code: '闽.莆仙.莆田.江口' };
      values.set('token', 'session-a');
      values.set('id', 100);
      expect(readListenScope()).toBeNull();
      expect(defaultListenName()).toBe('莆仙话');
      saveListenScope(dialect);
      expect(readListenScope()).toEqual({ id: 7, name: '江口' });
      values.set('id', 101);
      expect(readListenScope()).toBeNull();
      values.delete('token');
      expect(readListenScope()).toBeNull();
      values.set('token', 'session-a');
      values.set('id', 100);
      productProfile.key = 'general';
      productProfile.default_dialect = '';
      expect(readListenScope()).toBeNull();
      expect(defaultListenName()).toBe('全部地区');
      productProfile.key = 'pxm';
      productProfile.default_dialect = '闽.莆仙';
      expect(readListenScope().id).toBe(7);
      saveListenScope({ id: 4, name: '城里', qualified_code: '闽.莆仙.莆田.城里' });
      expect(readListenScope().name).toBe('莆田城里');
      saveListenScope({ id: 3, name: '莆仙话', qualified_code: '闽.莆仙' });
      expect(readListenScope()).toBeNull();
    } finally {
      productProfile.key = originalStation;
      productProfile.default_dialect = originalDialect;
    }
  });
});
