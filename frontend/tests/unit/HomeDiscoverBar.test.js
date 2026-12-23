import { flushPromises, mount, shallowMount } from '@vue/test-utils';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';

import HomeDiscoverBar from '@/components/home/HomeDiscoverBar.vue';
import RecordingFeed from '@/components/home/RecordingFeed.vue';
import { selectBrowsingDialect } from '@/services/dialectCapabilities';
import { productProfile } from '@/services/productProfile';
import { request } from '@/utils/httpClient';

vi.mock('@/utils/httpClient', () => ({
  request: vi.fn(async () => ({ hasHeritage: true, hasKinship: true })),
}));

vi.mock('@/services/entryRecording', () => ({
  listRecordings: vi.fn(async () => ({ results: [], next: null })),
  pageResults: vi.fn((response) => response?.results || []),
  primaryEntryLink: vi.fn(() => null),
}));

vi.mock('@/services/navigation', async (importOriginal) => ({
  ...await importOriginal(),
  goCollections: vi.fn(),
  goCollectionDetail: vi.fn(),
  openPage: vi.fn(),
}));

const {
  ROUTES, goCollections, goCollectionDetail, openPage,
} = await import('@/services/navigation');

const iconStub = {
  props: ['name', 'size', 'ariaHidden'],
  template: '<i class="t-icon-stub" :data-name="name" :aria-hidden="String(ariaHidden)" />',
};

const scrollViewStub = {
  template: '<div><slot /></div>',
};

function mountDiscoverBar(props = {}) {
  return mount(HomeDiscoverBar, {
    props,
    global: {
      stubs: {
        TIcon: iconStub,
        'scroll-view': scrollViewStub,
      },
    },
  });
}

describe('HomeDiscoverBar', () => {
  const originalDefaultDialect = productProfile.default_dialect;
  const originalEnabledTools = [...productProfile.enabled_tools];

  beforeEach(() => {
    vi.clearAllMocks();
    productProfile.default_dialect = '';
    productProfile.enabled_tools = [...originalEnabledTools];
    selectBrowsingDialect(null);
    globalThis.uni = {
      getStorageSync: vi.fn(() => ''),
      navigateTo: vi.fn(),
      showToast: vi.fn(),
    };
    globalThis.getApp = vi.fn(() => ({ globalData: { userInfo: {} } }));
  });

  afterEach(() => {
    productProfile.default_dialect = originalDefaultDialect;
    productProfile.enabled_tools = [...originalEnabledTools];
    selectBrowsingDialect(null);
  });

  it('opens the search page with focus=1 on tap and keyboard activation without colliding labels', async () => {
    const wrapper = mountDiscoverBar({ caps: {} });
    const capsule = wrapper.get('.home-discover__search');

    expect(capsule.attributes('role')).toBe('button');
    expect(capsule.attributes('tabindex')).toBe('0');
    expect(capsule.attributes('aria-label')).toBe('快速查词，进入查词页');
    expect(capsule.attributes('aria-label')).not.toContain('查找词条');
    expect(capsule.attributes('aria-label')).not.toContain('查词条');
    expect(capsule.attributes('aria-label')).not.toContain('今日精选');
    expect(wrapper.find('.recording-card').exists()).toBe(false);
    expect(capsule.text()).toContain('搜普通话意思、方言字词或点菜怎么说…');

    await capsule.trigger('tap');
    await capsule.trigger('keydown', { key: 'Enter' });
    await capsule.trigger('keydown', { key: ' ' });

    expect(openPage).toHaveBeenCalledTimes(3);
    expect(openPage).toHaveBeenNthCalledWith(1, ROUTES.search, { focus: '1' });
    expect(openPage).toHaveBeenNthCalledWith(2, ROUTES.search, { focus: '1' });
    expect(openPage).toHaveBeenNthCalledWith(3, ROUTES.search, { focus: '1' });
    wrapper.unmount();
  });

  it('gates daily expressions and kinship cards on capabilities and enabled station tools', async () => {
    const base = mountDiscoverBar({
      caps: { hasHeritage: false, hasKinship: false },
    });
    expect(base.findAll('.home-discover__card').map((node) => node.attributes('aria-label'))).toEqual([
      '打开主题集盒图鉴',
      '打开有声地图图鉴',
      '打开各地说法图鉴',
    ]);
    base.unmount();

    const full = mountDiscoverBar({
      caps: { hasHeritage: true, hasKinship: true },
    });
    expect(full.findAll('.home-discover__card').map((node) => node.attributes('aria-label'))).toEqual([
      '打开主题集盒图鉴',
      '打开日常短语图鉴',
      '打开亲戚称谓图鉴',
      '打开有声地图图鉴',
      '打开各地说法图鉴',
    ]);
    expect(full.find('.home-discover__badge--craft').exists()).toBe(true);
    expect(full.find('.home-discover__badge--food').exists()).toBe(true);
    expect(full.find('.home-discover__badge--kin').exists()).toBe(true);
    expect(full.find('.home-discover__badge--earth').exists()).toBe(true);
    expect(full.find('.home-discover__badge--sky').exists()).toBe(true);

    productProfile.enabled_tools = ['pinyin', 'quiz'];
    await full.vm.$nextTick();
    expect(full.findAll('.home-discover__card').map((node) => node.attributes('aria-label'))).toEqual([
      '打开主题集盒图鉴',
      '打开日常短语图鉴',
      '打开有声地图图鉴',
      '打开各地说法图鉴',
    ]);
    full.unmount();
  });

  it('omits dialect query when scope is all and forwards dialect when a region is active', async () => {
    const globalWrapper = mountDiscoverBar({
      caps: { hasHeritage: true, hasKinship: true },
      scope: 'all',
    });

    await globalWrapper.get('[aria-label="打开主题集盒图鉴"]').trigger('tap');
    await globalWrapper.get('[aria-label="打开日常短语图鉴"]').trigger('tap');
    await globalWrapper.get('[aria-label="打开亲戚称谓图鉴"]').trigger('keydown', { key: 'Enter' });
    await globalWrapper.get('[aria-label="打开有声地图图鉴"]').trigger('tap');
    await globalWrapper.get('[aria-label="打开各地说法图鉴"]').trigger('keydown', { key: ' ' });

    expect(goCollections).toHaveBeenCalledWith({ shelf: 'official' });
    expect(goCollectionDetail).toHaveBeenNthCalledWith(1, { preset: 'daily-expressions' });
    expect(goCollectionDetail).toHaveBeenNthCalledWith(2, {
      preset: 'kinship',
      mode: 'calculator',
    });
    expect(openPage).toHaveBeenNthCalledWith(1, ROUTES.dialectAtlas);
    expect(openPage).toHaveBeenNthCalledWith(2, ROUTES.concepts);
    globalWrapper.unmount();

    vi.clearAllMocks();
    const scopedWrapper = mountDiscoverBar({
      caps: { hasHeritage: true, hasKinship: true },
      listenScope: { id: 7, name: '江口', qualified_code: '闽.莆仙.莆田.江口' },
    });

    await scopedWrapper.get('[aria-label="打开主题集盒图鉴"]').trigger('tap');
    await scopedWrapper.get('[aria-label="打开日常短语图鉴"]').trigger('tap');
    await scopedWrapper.get('[aria-label="打开亲戚称谓图鉴"]').trigger('tap');

    expect(goCollections).toHaveBeenCalledWith({
      shelf: 'official',
      dialect: '闽.莆仙.莆田.江口',
    });
    expect(goCollectionDetail).toHaveBeenNthCalledWith(1, {
      preset: 'daily-expressions',
      dialect: '闽.莆仙.莆田.江口',
    });
    expect(goCollectionDetail).toHaveBeenNthCalledWith(2, {
      preset: 'kinship',
      mode: 'calculator',
      dialect: '闽.莆仙.莆田.江口',
    });
    scopedWrapper.unmount();
  });

  it('never fetches lexicon topics or heritage expressions on mount', async () => {
    const wrapper = mountDiscoverBar({ scope: '闽.莆仙.测试零额外请求' });
    await flushPromises();

    const paths = request.mock.calls.map(([, path]) => path);
    expect(paths).not.toContain('/lexicon/topics/');
    expect(paths.some((path) => String(path).includes('/heritage/'))).toBe(false);
    expect(wrapper.find('[aria-label="打开日常短语图鉴"]').exists()).toBe(true);
    expect(wrapper.find('[aria-label="打开亲戚称谓图鉴"]').exists()).toBe(true);
    wrapper.unmount();
  });

  it('mounts inside RecordingFeed PlatformScroll before opening only on the recommended tab', () => {
    const recommended = shallowMount(RecordingFeed, {
      props: { tab: 'recommended' },
      global: { stubs: { PlatformScroll: scrollViewStub } },
    });
    expect(recommended.findComponent(HomeDiscoverBar).exists()).toBe(true);
    const html = recommended.html();
    expect(html.indexOf('home-discover-bar-stub')).toBeGreaterThan(-1);
    expect(html.indexOf('home-discover-bar-stub')).toBeLessThan(html.indexOf('recording-feed__opening'));
    recommended.unmount();

    const following = shallowMount(RecordingFeed, {
      props: { tab: 'following' },
      global: { stubs: { PlatformScroll: scrollViewStub } },
    });
    expect(following.findComponent(HomeDiscoverBar).exists()).toBe(false);
    following.unmount();
  });

  it('uses design tokens without raw controls, hex literals, or --td-* overrides and hides rail in short landscape', () => {
    const source = readFileSync(
      resolve(process.cwd(), 'src/components/home/HomeDiscoverBar.vue'),
      'utf8',
    );

    expect(source).toContain("import TIcon from '@tdesign/uniapp/icon/icon.vue';");
    expect(source).not.toMatch(/<(?:button|input)\b/i);
    expect(source).not.toMatch(/#[0-9a-fA-F]{3,8}\b/);
    expect(source).not.toMatch(/--td-[a-z0-9-]+\s*:/i);
    expect(source).toContain('@media screen and (max-height: 500px) and (orientation: landscape)');
  });
});
