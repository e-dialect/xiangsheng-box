import { readFileSync } from 'node:fs';
import path from 'node:path';
import { flushPromises, mount, shallowMount } from '@vue/test-utils';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import { lookupCode, selectLookupDialect } from '@/services/browsingContext';
import ReadingStratumBadge from '@/components/lexicon/ReadingStratumBadge.vue';
import PreferredAccentBar from '@/components/search/PreferredAccentBar.vue';
import { hydrateAppSessionFromStorage } from '@/services/session';
import { clearReadingAccent, primaryAccent } from '@/utils/readingPreference';

vi.mock('station-materials.json', () => import('../fixtures/stationExample'));

vi.mock('@/services/dialectCapabilities', async (original) => ({
  ...await original(),
  useDialectCapabilities: vi.fn(() => ({})),
}));

vi.mock('@/utils/request', () => ({
  default: {
    get: vi.fn(),
    post: vi.fn(),
  },
}));

vi.mock('@/utils/httpClient', () => ({
  request: vi.fn(() => Promise.resolve({ accepted: 1 })),
}));

vi.mock('@/services/guantou', () => ({
  listAllDialects: vi.fn(async () => []),
}));

const request = (await import('@/utils/request')).default;
const {
  browsingCode,
  selectBrowsingDialect,
  useDialectCapabilities,
} = await import('@/services/dialectCapabilities');
const { listAllDialects } = await import('@/services/guantou');
const { fallbackProductProfile, productProfile } = await import('@/services/productProfile');
const SearchPage = (await import('@/pages/search.vue')).default;

const station = { id: 20, name: '莆仙方言', qualified_code: '闽.莆仙' };
const city = { id: 23, name: '城里', qualified_code: '闽.莆仙.莆田.城里' };
const jiangkou = { id: 42, name: '江口', qualified_code: '闽.莆仙.莆田.江口' };
const xiamen = { id: 91, name: '厦门', qualified_code: '闽.闽南.厦门' };

function deferred() {
  let resolve;
  const promise = new Promise((done) => {
    resolve = done;
  });
  return { promise, resolve };
}

describe('search preferred hometown accent bar and inferred badge hint', () => {
  let storage;
  let globalData;
  let showToast;

  function mountSearch(data = {}) {
    return shallowMount(SearchPage, {
      global: {
        stubs: {
          AppShell: { props: ['scopeLabel'], template: '<main><slot /></main>' },
          BaseButton: {
            props: ['text', 'ariaLabel', 'icon', 'variant', 'size', 'loading'],
            emits: ['click'],
            template: '<button :aria-label="ariaLabel || text" @click="$emit(\'click\', $event)">{{ text }}</button>',
          },
          PreferredAccentBar: false,
          DialectSelector: {
            name: 'DialectSelector',
            props: ['visible', 'value', 'dialects', 'defaultDialect', 'title', 'ownerScope', 'purpose', 'resetLabel'],
            emits: ['change', 'update:visible', 'reset'],
            template: `<div v-if="visible" role="dialog" :aria-label="title">
              <button v-if="resetLabel" @click="$emit('reset'); $emit('update:visible', false)">
                {{ resetLabel }}
              </button>
            </div>`,
          },
          ResultHeadword: false,
          UniversalLexiconRow: false,
          ReadingHeadword: false,
          RubyWordBlock: false,
          ReadingStratumBadge: false,
        },
      },
      data: () => data,
    });
  }

  beforeEach(() => {
    vi.clearAllMocks();
    storage = new Map();
    globalData = { userInfo: null };
    showToast = vi.fn();
    vi.stubGlobal('getApp', () => ({ globalData }));
    vi.stubGlobal('uni', {
      getStorageSync: (key) => storage.get(key),
      setStorageSync: (key, value) => storage.set(key, value),
      removeStorageSync: (key) => storage.delete(key),
      showToast,
      navigateTo: vi.fn(),
    });
    hydrateAppSessionFromStorage();
    Object.assign(productProfile, fallbackProductProfile('pxm.test.example.invalid'));
    clearReadingAccent();
    listAllDialects.mockReset().mockResolvedValue([]);
    useDialectCapabilities.mockReturnValue({
      hasReadingScheme: true,
      hasAtlas: true,
      hasCharacterReadings: true,
      hasAccents: true,
    });
  });

  afterEach(() => {
    clearReadingAccent();
    selectBrowsingDialect(null);
    selectLookupDialect(null);
    Object.assign(productProfile, fallbackProductProfile());
    hydrateAppSessionFromStorage();
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('keeps scope, station browsing and personal accent independent across session changes', async () => {
    const wrapper = mountSearch({ dialects: [station, city, jiangkou] });
    const bar = wrapper.get('.preferred-accent-bar');
    const site = browsingCode.value;
    wrapper.vm.onDialectChange({ value: city.id });
    expect(lookupCode.value).toBe(city.qualified_code);
    expect(browsingCode.value).toBe(site);
    await bar.get('button').trigger('click');
    const selector = bar.getComponent({ name: 'DialectSelector' });
    selector.vm.$emit('change', { dialect: jiangkou });
    await flushPromises();
    expect(primaryAccent()).toEqual(jiangkou);
    expect(lookupCode.value).toBe(city.qualified_code);
    expect(wrapper.vm.filters.dialectId).toBe(city.id);
    wrapper.vm.clearDialect(false);
    expect(lookupCode.value).toBe('all');
    expect(primaryAccent()).toEqual(jiangkou);
    await bar.get('button').trigger('click');
    storage.set('id', 3);
    storage.set('token', 'member');
    globalData.userInfo = { id: 3, primary_dialect: city };
    hydrateAppSessionFromStorage();
    selector.vm.$emit('change', { dialect: jiangkou });
    await flushPromises();
    expect(bar.find('[role="dialog"]').exists()).toBe(false);
    expect(primaryAccent()).toEqual(city);
    expect(lookupCode.value).toBe('all');
    Object.assign(productProfile, fallbackProductProfile());
    expect(lookupCode.value).toBe(productProfile.default_dialect || 'all');
    wrapper.unmount();
  });

  it('hides PreferredAccentBar when accent capability is disabled and avoids forbidden selectors', () => {
    useDialectCapabilities.mockReturnValue({ hasReadingScheme: true, hasAccents: false });
    const hidden = mountSearch({ dialects: [station, city] });
    expect(hidden.find('.preferred-accent-bar').exists()).toBe(false);
    hidden.unmount();

    useDialectCapabilities.mockReturnValue({ hasReadingScheme: true, hasAccents: true });
    const wrapper = mountSearch({ dialects: [station, city] });
    const bar = wrapper.get('.entry-search__controls .preferred-accent-bar');
    expect(wrapper.findAll('.search-mode').map((node) => node.text())).toEqual([
      '综合', '字面', '概念', '读音', '例句',
    ]);
    expect(bar.html()).not.toContain('地区范围');
    expect(wrapper.vm.appliedFilterChips).toEqual([]);
    expect(listAllDialects).not.toHaveBeenCalled();
    wrapper.unmount();
  });

  it('switches guest and account preferred accents locally without changing search scope or re-querying /entries/', async () => {
    const filters = { ...SearchPage.data().filters, dialectId: station.id };
    const entries = [
      {
        id: 88,
        in_writing_index: true,
        display_writing: '甲禾',
        summary: '月亮',
        usage_dialect: city,
        pronunciation_variants: [{ id: 7, dialect: city, plan_romanization: 'gue3 nio2' }],
      },
      {
        id: 89,
        in_writing_index: true,
        display_writing: '甲禾',
        summary: '月亮',
        usage_dialect: jiangkou,
        pronunciation_variants: [{ id: 8, dialect: jiangkou, plan_romanization: 'ge3 nio5' }],
      },
    ];
    const initialScope = browsingCode.value;
    const wrapper = mountSearch({
      filters,
      appliedFilters: filters,
      dialects: [station, city, jiangkou, xiamen],
      searched: true,
      entries,
    });
    const bar = wrapper.get('.preferred-accent-bar');
    const buttonByText = (label) => bar.findAll('button').find((node) => node.text() === label);

    expect(buttonByText('设置')).toBeDefined();
    expect(buttonByText('不设首选')).toBeUndefined();
    expect(buttonByText('恢复账号默认口音')).toBeUndefined();
    expect(wrapper.get('.entry-result').text()).toContain('洋面 · 城里');

    await buttonByText('设置').trigger('click');
    const dialog = bar.get('[role="dialog"]');
    expect(dialog.attributes('aria-label')).toBe('设置首选口音');
    const selector = bar.getComponent({ name: 'DialectSelector' });
    expect(selector.props('dialects').map((row) => row.id)).toEqual([
      station.id, city.id, jiangkou.id,
    ]);

    selector.vm.$emit('change', { value: jiangkou.id, dialect: jiangkou });
    await wrapper.vm.$nextTick();

    expect(primaryAccent()).toEqual(jiangkou);
    expect(bar.get('.preferred-accent-bar__label').text()).toContain('首选口音 · 洋面 · 江口');
    expect(selector.props('purpose')).toBe('accent');
    expect(buttonByText('不设首选')).toBeDefined();
    expect(wrapper.get('.entry-result').text()).toContain('洋面 · 江口');
    expect(wrapper.get('.entry-result').text()).toContain('ge3');
    expect(wrapper.vm.filters.dialectId).toBe(station.id);
    expect(browsingCode.value).toBe(initialScope);
    expect(wrapper.vm.appliedFilterChips).toEqual([]);
    expect(request.get).not.toHaveBeenCalled();
    expect(listAllDialects).not.toHaveBeenCalled();

    await buttonByText('不设首选').trigger('click');
    expect(primaryAccent()).toBeNull();
    expect(buttonByText('设置')).toBeDefined();
    expect(buttonByText('不设首选')).toBeUndefined();
    expect(request.get).not.toHaveBeenCalled();

    storage.set('token', 'user-token');
    storage.set('id', 3);
    globalData.userInfo = { id: 3, primary_dialect: city };
    hydrateAppSessionFromStorage();
    await wrapper.vm.$nextTick();

    expect(bar.get('.preferred-accent-bar__label').text()).toContain('首选口音 · 洋面 · 城里');
    expect(buttonByText('恢复账号默认口音')).toBeUndefined();
    expect(buttonByText('不设首选')).toBeUndefined();

    await buttonByText('设置').trigger('click');
    selector.vm.$emit('change', { value: jiangkou.id, dialect: jiangkou });
    await wrapper.vm.$nextTick();
    expect(bar.get('.preferred-accent-bar__label').text()).toContain('首选口音 · 洋面 · 江口');
    expect(buttonByText('恢复账号默认口音')).toBeDefined();

    await buttonByText('恢复账号默认口音').trigger('click');
    expect(primaryAccent()).toEqual(city);
    expect(bar.get('.preferred-accent-bar__label').text()).toContain('首选口音 · 洋面 · 城里');
    expect(buttonByText('恢复账号默认口音')).toBeUndefined();
    expect(request.get).not.toHaveBeenCalled();
    wrapper.unmount();
  });

  it('preserves a signed-in microzone when switching a same-named survey and restoring the profile', async () => {
    const branch = { id: 47, name: '江口小片', qualified_code: '闽.莆仙.洋面.江口' };
    const home = { id: 48, name: '涵东微片', qualified_code: '闽.莆仙.洋面.江口.涵东' };
    const survey = { id: 49, name: '江口', qualified_code: '闽.莆仙.洋面.江口.蒜溪.江口' };
    storage.set('token', 'user-token');
    storage.set('id', 3);
    globalData.userInfo = { id: 3, primary_dialect: home };
    hydrateAppSessionFromStorage();
    const wrapper = mountSearch({ dialects: [station, branch, home, survey] });
    const bar = wrapper.get('.preferred-accent-bar');
    expect(bar.text()).toContain('江口 · 涵东微片');
    expect(bar.find('[role="dialog"]').exists()).toBe(false);
    await bar.get('button').trigger('click');
    expect(bar.get('[role="dialog"]').attributes('aria-label')).toBe('设置首选口音');
    const selector = bar.getComponent({ name: 'DialectSelector' });
    selector.vm.$emit('change', { dialect: survey });
    await wrapper.vm.$nextTick();
    expect(primaryAccent()).toEqual(survey);
    expect(bar.text()).toContain('蒜溪微片 · 江口');
    selector.vm.$emit('change', { dialect: branch });
    await wrapper.vm.$nextTick();
    expect(bar.text()).toContain('洋面 · 江口');
    const reset = bar.get('[role="dialog"]').get('button');
    expect(reset.text()).toBe('恢复账号默认口音');
    await reset.trigger('click');
    expect(bar.find('[role="dialog"]').exists()).toBe(false);
    expect(primaryAccent()).toEqual(home);
    expect(bar.text()).toContain('江口 · 涵东微片');
    expect(globalData.userInfo.primary_dialect).toEqual(home);
    wrapper.unmount();
  });

  it('lazy-loads dialects only on user click and notifies instead of opening an empty picker on failure', async () => {
    const wrapper = mountSearch({ dialects: [] });
    expect(listAllDialects).not.toHaveBeenCalled();

    listAllDialects.mockRejectedValueOnce(new Error('network error'));
    const bar = wrapper.get('.preferred-accent-bar');
    await bar.get('button').trigger('click');
    await flushPromises();

    expect(listAllDialects).toHaveBeenCalledTimes(1);
    expect(bar.find('[role="dialog"]').exists()).toBe(false);
    expect(showToast).toHaveBeenLastCalledWith(expect.objectContaining({
      title: '暂无可选口音，请稍后再试',
    }));

    const pendingCatalog = deferred();
    listAllDialects.mockReturnValueOnce(pendingCatalog.promise);
    const clickPromise = bar.get('button').trigger('click');
    await wrapper.vm.$nextTick();
    await bar.get('button').trigger('click');
    expect(listAllDialects).toHaveBeenCalledTimes(2);
    expect(bar.find('[role="dialog"]').exists()).toBe(false);

    pendingCatalog.resolve([station, city, xiamen]);
    await clickPromise;
    await flushPromises();

    const dialog = bar.get('[role="dialog"]');
    expect(dialog.attributes('aria-label')).toBe('设置首选口音');
    const selector = bar.getComponent({ name: 'DialectSelector' });
    expect(selector.props('dialects')).toEqual([station, city]);
    wrapper.unmount();
  });

  it('waits for an in-flight dialect load without emitting a duplicate request-dialects event', async () => {
    const bar = shallowMount(PreferredAccentBar, {
      props: { dialects: [], dialectsLoading: true },
      global: {
        stubs: {
          BaseButton: {
            props: ['text'],
            emits: ['click'],
            template: '<button @click="$emit(\'click\')">{{ text }}</button>',
          },
          DialectSelector: {
            name: 'DialectSelector',
            props: ['visible', 'title', 'dialects'],
            template: '<div v-if="visible" role="dialog" :aria-label="title" />',
          },
        },
      },
    });

    await bar.get('button').trigger('click');
    expect(bar.emitted('request-dialects')).toBeUndefined();
    expect(bar.find('[role="dialog"]').exists()).toBe(false);

    await bar.setProps({ dialects: [city, xiamen], dialectsLoading: false });
    await flushPromises();

    expect(bar.get('[role="dialog"]').attributes('aria-label')).toBe('设置首选口音');
    expect(bar.getComponent({ name: 'DialectSelector' }).props('dialects')).toEqual([city]);
    bar.unmount();
  });

  it('focuses the search input via $nextTick only when focus=1 arrives on the empty-query route', async () => {
    request.get.mockResolvedValue({ results: [] });

    const focused = mountSearch();
    await SearchPage.onLoad.call(focused.vm, { focus: '1' });
    await focused.vm.$nextTick();
    expect(focused.vm.focusSearch).toBe(true);
    focused.unmount();

    const plain = mountSearch();
    await SearchPage.onLoad.call(plain.vm, {});
    await plain.vm.$nextTick();
    expect(plain.vm.focusSearch).toBe(false);
    plain.unmount();

    const withKeyword = mountSearch();
    await SearchPage.onLoad.call(withKeyword.vm, { key: '行', focus: '1' });
    await withKeyword.vm.$nextTick();
    expect(withKeyword.vm.focusSearch).toBe(false);
    withKeyword.unmount();
  });

  it('keeps non-inferred stratum badges passive while giving inferred badges template-level .stop and debounced hints', async () => {
    const badgeSource = readFileSync(
      path.resolve(process.cwd(), 'src/components/lexicon/ReadingStratumBadge.vue'),
      'utf8',
    );
    const [, templateSource = ''] = badgeSource.match(/<template>([\s\S]*?)<\/template>/) || [];
    const [inferredBranch = '', passiveBranch = ''] = templateSource.split('<text\n        v-else');
    expect(inferredBranch).toContain('v-if="badge.kind === \'inferred\'"');
    expect(inferredBranch).toContain('@tap.stop="explainInferredBadge"');
    expect(inferredBranch).toContain('@click.stop="explainInferredBadge"');
    expect(inferredBranch).toContain('@keydown.enter.stop.prevent="explainInferredBadge"');
    expect(inferredBranch).toContain('@keydown.space.stop.prevent="explainInferredBadge"');
    expect(passiveBranch).not.toMatch(/@(?:tap|click|keydown)/);
    expect(passiveBranch).not.toContain('role="button"');
    expect(passiveBranch).not.toContain('tabindex');

    vi.useFakeTimers();
    vi.setSystemTime(new Date('2026-12-23T10:00:00Z'));

    const passiveParentTap = vi.fn();
    const passiveHost = mount({
      components: { ReadingStratumBadge },
      methods: { passiveParentTap },
      template: '<div @tap="passiveParentTap" @click="passiveParentTap"><ReadingStratumBadge stratum="白" /></div>',
    });
    const colloquial = passiveHost.get('.reading-stratum');
    expect(colloquial.attributes('role')).toBeUndefined();
    expect(colloquial.attributes('tabindex')).toBeUndefined();
    await colloquial.trigger('tap');
    await colloquial.trigger('click');
    expect(passiveParentTap).toHaveBeenCalledTimes(2);
    expect(showToast).not.toHaveBeenCalled();
    passiveHost.unmount();

    const cardOpen = vi.fn();
    const cardHost = mount({
      components: { ReadingStratumBadge },
      methods: { cardOpen },
      template: '<div @tap="cardOpen" @click="cardOpen" @keydown="cardOpen"><ReadingStratumBadge stratum="白" inferred /></div>',
    });
    const badges = cardHost.findAll('.reading-stratum');
    expect(badges.map((node) => node.text())).toEqual(['白', '推']);
    expect(badges[0].attributes('role')).toBeUndefined();
    expect(badges[0].attributes('tabindex')).toBeUndefined();
    expect(badges[1].attributes('role')).toBe('button');
    expect(badges[1].attributes('tabindex')).toBe('0');
    expect(badges[1].attributes('aria-label')).toBe('按口音规律推读');
    expect(badges[1].attributes('title')).toBe('按口音规律推读');

    await badges[1].trigger('tap');
    await badges[1].trigger('click');
    expect(cardOpen).not.toHaveBeenCalled();
    expect(showToast).toHaveBeenCalledTimes(1);
    const toastPayload = showToast.mock.calls[0][0];
    expect(toastPayload).toMatchObject({
      title: '「推」为按音系规律推算，暂缺当地实录',
      duration: 2200,
    });
    expect(toastPayload.title.length).toBeLessThanOrEqual(20);

    vi.advanceTimersByTime(150);
    await badges[1].trigger('keydown', { key: 'Enter' });
    expect(cardOpen).not.toHaveBeenCalled();
    expect(showToast).toHaveBeenCalledTimes(2);

    vi.advanceTimersByTime(150);
    await badges[1].trigger('keydown', { key: ' ' });
    expect(cardOpen).not.toHaveBeenCalled();
    expect(showToast).toHaveBeenCalledTimes(3);

    await badges[0].trigger('tap');
    expect(cardOpen).toHaveBeenCalledTimes(1);
    cardHost.unmount();

    vi.stubGlobal('uni', {});
    const withoutNativeToast = mount(ReadingStratumBadge, { props: { inferred: true } });
    vi.advanceTimersByTime(200);
    await expect(withoutNativeToast.get('.reading-stratum--inferred').trigger('tap')).resolves.toBeUndefined();
    withoutNativeToast.unmount();
  });
});
