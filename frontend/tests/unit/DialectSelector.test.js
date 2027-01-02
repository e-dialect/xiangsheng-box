import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import BaseButton from '@/components/BaseButton.vue';
import DialectLabel from '@/components/DialectLabel.vue';
import DialectSelector from '@/components/DialectSelector.vue';
import rawRequest from '@/utils/rawRequest';
import { loadAccentCatalog } from '@/services/accentCatalog';
import { fallbackProductProfile, productProfile } from '@/services/productProfile';
import { hydrateAppSessionFromStorage } from '@/services/session';
import {
  dialectBreadcrumb,
  dialectCardLabel,
  findDialectByCode,
  registerDialectCatalog,
} from '@/utils/dialectTree';

vi.mock('station-materials.json', () => import('../fixtures/stationExample'));


vi.mock('@/utils/rawRequest', () => ({ default: { get: vi.fn() } }));
vi.mock('@/services/accentCatalog', () => ({
  loadAccentCatalog: vi.fn(),
}));

function setProfile(app, id, dialect = null) {
  const { globalData } = app;
  uni.getStorageSync.mockImplementation((key) => ({ token: id && 'current', id }[key]));
  hydrateAppSessionFromStorage(globalData);
  globalData.userInfo = id && dialect ? { id, primary_dialect: dialect } : null;
  hydrateAppSessionFromStorage(globalData);
}

const dialects = [
  {
    id: 1, name: '闽语', code: '闽', qualified_code: '闽', sort_order: 1,
  },
  {
    id: 2,
    name: '莆仙片（兴化方言）',
    code: '莆仙',
    qualified_code: '闽.莆仙',
    sort_order: 1,
  },
  {
    id: 3, name: '莆田', code: '莆田', qualified_code: '闽.莆仙.莆田', sort_order: 1,
  },
  {
    id: 4,
    name: '城里',
    code: '城里',
    qualified_code: '闽.莆仙.莆田.城里',
    sort_order: 1,
  },
];

const west = {
  id: 30, name: '东海西片', qualified_code: '闽.莆仙.莆田.界外.东海西片',
};
const east = {
  id: 31, name: '东海东片', qualified_code: '闽.莆仙.莆田.界外.东海东片',
};
const unsplit = {
  id: 32, name: '东海', qualified_code: '闽.莆仙.莆田.东海',
};
const fixture = {
  branches: [],
  places: [
    {
      code: 'pxm-350302001',
      name: '龙桥街道',
      full_name: '福建省莆田市城厢区龙桥街道',
      prefecture: '莆田市',
      county: '城厢区',
      level: 'town',
      default_dialect: dialects[3].qualified_code,
      sub_areas: [],
    },
    {
      code: 'pxm-350302103',
      name: '东海镇',
      full_name: '福建省莆田市城厢区东海镇',
      prefecture: '莆田市',
      county: '城厢区',
      level: 'town',
      default_dialect: west.qualified_code,
      sub_areas: [
        {
          key: 'west',
          label: '赖溪以西',
          dialect_slice: '莆田 › 界外 › 东海罗屿片',
          dialect_leaf: west.qualified_code,
          hint: '撮口展唇',
          is_default: true,
        },
        {
          key: 'east',
          label: '赖溪以东',
          dialect_slice: '莆田 › 界外 › 海湾主流片',
          dialect_leaf: east.qualified_code,
        },
        { key: 'unsure', label: '不确定，选全镇口音', dialect_leaf: unsplit.qualified_code },
      ],
    },
  ],
  dialects: [
    {
      id: 9999, code: west.qualified_code, label: west.name, slice_key: 'luoyu',
    },
    {
      id: east.id, code: east.qualified_code, label: east.name, slice_key: 'luoyu',
    },
  ],
};
const getButton = (wrapper, prop, name) => wrapper.findAllComponents(BaseButton)
  .find((button) => button.props(prop) === name);
const click = async (wrapper, name, prop = 'text') => {
  getButton(wrapper, prop, name).vm.$emit('click');
  await flushPromises();
};

describe('hierarchical dialect selection and labels', () => {
  beforeEach(() => {
    loadAccentCatalog.mockReset().mockResolvedValue(fixture);
    registerDialectCatalog(dialects);
    globalThis.uni = {
      getStorageSync: vi.fn(() => ''),
      setStorageSync: vi.fn(),
    };
    globalThis.getApp = vi.fn(() => ({ globalData: { userInfo: null } }));
  });

  it('uses natural card and detail labels without exposing qualified codes', () => {
    expect(dialectCardLabel(dialects[1], dialects)).toBe('闽语 · 莆仙话');
    expect(dialectCardLabel(dialects[3], dialects)).toBe('莆仙话 · 洋面大片 · 城里小片 · 荔城微片 · 城里');
    expect(dialectBreadcrumb(dialects[3], dialects)).toBe('莆仙话 › 洋面大片 › 城里小片 › 荔城微片 › 城里');

    const card = mount(DialectLabel, { props: { dialect: dialects[3], dialects } });
    expect(card.text()).toBe('莆仙话 · 洋面大片 · 城里小片 · 荔城微片 · 城里');
    expect(card.text()).not.toContain('闽.莆仙');
  });

  it('preserves parent scope and intermediate regions from API names or fallback codes', () => {
    expect(dialectCardLabel(dialects[0], dialects)).toBe('闽语');
    expect(dialectCardLabel(dialects[2], dialects)).toBe('闽语 · 莆仙话 · 莆田');
    expect(dialectCardLabel({
      name: '福州', path_names: ['闽语', '闽东片', '侯官片', '福州'],
    })).toBe('闽语 · 闽东方言 · 侯官方言 · 福州');
    expect(dialectCardLabel({
      name: '厦门', qualified_code: '闽.闽南.泉漳.厦门',
    }, [])).toBe('闽语 · 闽南 · 泉漳 · 厦门');
    expect(dialectCardLabel({
      name: '同名镇', path_names: ['某语言', '某方言', '甲地区', '乙地区', '同名镇'],
    })).toBe('某语言 · 某方言 · 甲地区 · 乙地区 · 同名镇');
    expect(dialectCardLabel({ path_names: ['蒙古语', '某地'] }, [])).toBe('蒙古语 · 某地');
    expect(dialectCardLabel({ name: '独立名称' }, [])).toBe('独立名称');
    expect(dialectCardLabel(null, [])).toBe('地区待补充');
  });

  it('lets a contributor stop at a parent node or continue to a locality', async () => {
    const wrapper = mount(DialectSelector, {
      props: { visible: true, dialects, ownerScope: 7 },
    });

    wrapper.vm.openNode(wrapper.vm.tree[0]);
    await wrapper.vm.$nextTick();
    wrapper.vm.openNode(wrapper.vm.childNodes[0]);
    await wrapper.vm.$nextTick();
    expect(wrapper.text()).toContain('当前已知范围');
    expect(wrapper.text()).toContain('莆仙话');

    wrapper.vm.selectNode(wrapper.vm.currentNode);
    expect(wrapper.emitted('change')[0][0]).toMatchObject({ value: 2 });

    await wrapper.setProps({ visible: true, value: 4 });
    await wrapper.vm.$nextTick();
    expect(wrapper.vm.currentNode.id).toBe(4);
    expect(wrapper.text()).toContain('莆仙话 › 洋面大片 › 城里小片 › 荔城微片 › 城里');
  });

  it('reads a profile and returns to the same results without saving a choice', async () => {
    rawRequest.get.mockResolvedValueOnce({
      ...dialects[3],
      description: '公开简介',
      external_refs: {
        other: '无关的外部引用',
        profile: { distribution: '示例地域', features: ['示例特点'], sources: ['公开出处'] },
      },
    });
    const wrapper = mount(DialectSelector, {
      props: { visible: true, dialects, value: 3 },
    });
    await wrapper.setData({ query: '城里' });
    await click(wrapper, '查看城里的方言介绍', 'ariaLabel');
    expect(rawRequest.get).toHaveBeenCalledWith('/dialects/4/', { expand: 'children' }, {
      auth: false, visitor: false, loading: false,
    });
    const profile = wrapper.get('.dialect-profile');
    ['公开简介', '示例地域', '示例特点', '公开出处'].forEach((text) => {
      expect(profile.text()).toContain(text);
    });
    expect(profile.text()).not.toContain('无关的外部引用');
    await wrapper.get('[role="dialog"]').trigger('keydown', { key: 'Escape' });
    expect(wrapper.find('.dialect-profile').exists()).toBe(false);
    expect(wrapper.vm.query).toBe('城里');
    expect(wrapper.vm.currentNode.id).toBe(3);
    expect(wrapper.emitted('change')).toBeUndefined();
    expect(wrapper.emitted('close')).toBeUndefined();
    expect(uni.setStorageSync).not.toHaveBeenCalled();
    wrapper.unmount();
  });

  it('puts 江口 above 三江口 and names both choices unambiguously', async () => {
    const matches = ['三江口', '江口'].map((name, index) => ({
      id: 41 + index,
      name,
      code: name,
      qualified_code: `闽.莆仙.莆田.${name}`,
      parent_id: 3,
      sort_order: 2 + index,
    }));
    const wrapper = mount(DialectSelector, {
      props: { visible: true, dialects: [...dialects, ...matches] },
    });
    wrapper.vm.query = '江口';
    await wrapper.vm.$nextTick();
    expect(wrapper.vm.searchResults.map((item) => item.name)).toEqual(['江口', '三江口']);
    expect(wrapper.text()).toContain('选江口');
    expect(wrapper.text()).toContain('选三江口');
    await wrapper.find('.dialect-selector__result-copy').trigger('tap');
    expect(wrapper.emitted('change')[0][0].value).toBe(42);
    wrapper.unmount();
  });

  it('searches internal aliases but only renders human-facing paths', async () => {
    const wrapper = mount(DialectSelector, { props: { visible: true, dialects } });
    wrapper.vm.query = '闽.莆仙.莆田.城里';
    await wrapper.vm.$nextTick();

    expect(wrapper.vm.searchResults.map((item) => item.id)).toContain(4);
    expect(wrapper.text()).toContain('莆仙话 › 洋面大片 › 城里小片 › 荔城微片 › 城里');
  });

  it('shows local pronunciation defaults and keeps the parent available for unspecified townships', () => {
    const localDialects = [
      ...dialects,
      {
        id: 5, name: '山里', qualified_code: '闽.莆仙.山里', sort_order: 3,
      },
      {
        id: 6, name: '游洋', qualified_code: '闽.莆仙.山里.游洋', sort_order: 1,
      },
      {
        id: 7, name: '新县', qualified_code: '闽.莆仙.山里.新县', sort_order: 2,
      },
    ];
    Object.assign(productProfile, fallbackProductProfile('pxm.test.example.invalid'));
    const wrapper = mount(DialectSelector, {
      props: { visible: true, dialects: localDialects, value: 5 },
    });
    try {
      const nodes = wrapper.findAll('.dialect-selector__node');
      expect(nodes.map((node) => node.get('.dialect-selector__node-name').text())).toEqual(['游洋', '新县']);
      expect(nodes.map((node) => node.get('.dialect-selector__node-note').text())).toEqual(['默认口音', '常见口音']);
      expect(wrapper.text()).toContain('闽语 › 莆仙话 › 山里');
      expect(wrapper.emitted('change')).toBeUndefined();
      wrapper.vm.selectNode(wrapper.vm.currentNode);
      expect(wrapper.emitted('change')[0][0].value).toBe(5);

      expect(findDialectByCode(localDialects, '闽.莆仙.仙游.游洋').id).toBe(6);
      expect(findDialectByCode(localDialects, '闽.莆仙.莆田.新县').id).toBe(7);
      expect(findDialectByCode(localDialects, '闽.莆仙.莆田').id).toBe(3);
    } finally {
      wrapper.unmount();
      Object.assign(productProfile, fallbackProductProfile());
    }
  });

  it('refreshes the profile default when the sheet opens after app startup', async () => {
    const app = { globalData: { userInfo: null } };
    globalThis.getApp = vi.fn(() => app);
    const wrapper = mount(DialectSelector, {
      props: { visible: false, dialects, ownerScope: 7 },
    });

    setProfile(app, 7, dialects[3]);
    await wrapper.setProps({ visible: true });

    expect(wrapper.text()).toContain('默认 · 莆仙话 · 洋面大片 · 城里小片 · 荔城微片 · 城里');
  });
  it('keeps selecting a dialect when saving the optional recent shortcut fails', () => {
    uni.setStorageSync.mockImplementation(() => { throw new Error('storage quota exceeded'); });
    const wrapper = mount(DialectSelector, { props: { visible: true, dialects } });

    expect(() => wrapper.vm.selectNode(dialects[3])).not.toThrow();
    expect(wrapper.emitted('change')).toEqual([[{ value: 4, dialect: dialects[3] }]]);
    expect(wrapper.emitted('update:visible')).toEqual([[false]]);
    expect(wrapper.emitted('close')).toHaveLength(1);
    expect(wrapper.vm.recentIds).toEqual([4]);
  });

  it('keeps an assisted speaker choice out of the operator’s recent shortcuts', async () => {
    const key = 'dialect-selector:recent:7';
    uni.getStorageSync.mockImplementation((name) => (name === key ? '[4,3]' : ''));
    const wrapper = mount(DialectSelector, {
      props: { visible: true, dialects, ownerScope: 7, useRecent: false },
    });
    expect(uni.getStorageSync).not.toHaveBeenCalledWith(key);
    expect(wrapper.vm.recentIds).toEqual([]);
    wrapper.vm.selectNode(dialects[0]);
    expect(wrapper.emitted('change')).toEqual([[{ value: 1, dialect: dialects[0] }]]);
    expect(uni.setStorageSync).not.toHaveBeenCalled();
    await wrapper.setProps({ useRecent: true });
    expect(wrapper.vm.recentIds).toEqual([4, 3]);
    await wrapper.setProps({ useRecent: false });
    expect(wrapper.vm.recentIds).toEqual([]);
  });

  it('replaces recent shortcuts when the visible selector changes account scope', async () => {
    const storage = {
      'dialect-selector:recent:7': '[4,3]',
      'dialect-selector:recent:8': '[2]',
    };
    uni.getStorageSync.mockImplementation((key) => storage[key] || '');
    const wrapper = mount(DialectSelector, {
      props: { visible: true, dialects, ownerScope: 7 },
    });
    expect(wrapper.vm.recentIds).toEqual([4, 3]);

    await wrapper.setProps({ ownerScope: 8 });
    expect(wrapper.vm.recentIds).toEqual([2]);
    wrapper.vm.selectNode(dialects[0]);
    expect(uni.setStorageSync).toHaveBeenLastCalledWith('dialect-selector:recent:8', '[1,2]');

    await wrapper.setProps({ ownerScope: 'guest' });
    expect(wrapper.vm.recentIds).toEqual([]);
  });

  it('loads the new account history on reopen without changing the selected dialect', async () => {
    uni.getStorageSync.mockImplementation((key) => (
      key === 'dialect-selector:recent:7' ? '[4,3]' : '[2]'
    ));
    const wrapper = mount(DialectSelector, {
      props: {
        visible: true, dialects, ownerScope: 7, value: 4, defaultDialect: dialects[3],
      },
    });
    await wrapper.setProps({ visible: false });
    await wrapper.setProps({ ownerScope: 8 });
    expect(wrapper.emitted('change')).toBeUndefined();
    await wrapper.setProps({ visible: true });

    expect(wrapper.vm.recentIds).toEqual([2]);
    expect(wrapper.vm.currentNode.id).toBe(4);
    expect(wrapper.vm.resolvedDefaultDialect.id).toBe(4);
    expect(wrapper.emitted('change')).toBeUndefined();
  });

  it('isolates recent scopes from personal, recording and other users’ choices', () => {
    const storage = new Map([['dialect-selector:recent:7', '[1]']]);
    uni.getStorageSync.mockImplementation((key) => storage.get(key));
    uni.setStorageSync.mockImplementation((key, value) => storage.set(key, value));
    const sheet = (purpose, ownerScope = 7) => mount(DialectSelector, {
      props: { purpose, ownerScope, visible: true, dialects, allowProfileFallback: false },
    });
    sheet('scope').vm.selectNode(dialects[1]);
    sheet('accent').vm.selectNode(dialects[3]);
    expect(sheet('scope').vm.recentIds).toEqual([2]);
    expect(sheet('accent').vm.recentIds).toEqual([4]);
    expect(sheet('accent', 8).vm.recentIds).toEqual([]);
    expect(sheet('scope', 'guest').vm.recentIds).toEqual([]);
    expect(sheet('').vm.recentIds).toEqual([1]);
  });

  it('refreshes the profile default when the account changes while the sheet stays open', async () => {
    const app = { globalData: {} };
    globalThis.getApp = vi.fn(() => app);
    setProfile(app, 7, dialects[3]);
    const wrapper = mount(DialectSelector, {
      props: { visible: true, dialects, ownerScope: 7 },
    });
    expect(wrapper.vm.resolvedDefaultDialect.id).toBe(4);

    setProfile(app, 8, dialects[1]);
    await wrapper.setProps({ ownerScope: 8 });
    expect(wrapper.vm.resolvedDefaultDialect.id).toBe(2);

    setProfile(app, '');
    await wrapper.setProps({ ownerScope: 'guest' });
    expect(wrapper.vm.resolvedDefaultDialect).toBeNull();
    expect(wrapper.emitted('change')).toBeUndefined();
  });

  it('picks up a late global profile when the async dialect catalog arrives', async () => {
    const app = { globalData: { userInfo: null } };
    globalThis.getApp = vi.fn(() => app);
    const wrapper = mount(DialectSelector, {
      props: { visible: true, dialects: [], ownerScope: 7 },
    });
    expect(wrapper.vm.resolvedDefaultDialect).toBeNull();
    setProfile(app, 7, dialects[3]);
    await wrapper.setProps({ dialects });
    expect(wrapper.vm.resolvedDefaultDialect.id).toBe(4);
  });

  it('refreshes the global fallback after an explicit default is removed', async () => {
    const app = { globalData: {} };
    globalThis.getApp = vi.fn(() => app);
    setProfile(app, 7, dialects[1]);
    const wrapper = mount(DialectSelector, {
      props: {
        visible: true, dialects, ownerScope: 7, defaultDialect: dialects[3],
      },
    });
    expect(wrapper.vm.resolvedDefaultDialect.id).toBe(4);
    setProfile(app, 7, dialects[2]);
    await wrapper.setProps({ defaultDialect: null });
    expect(wrapper.vm.resolvedDefaultDialect.id).toBe(3);
  });

  it('does not use a stored profile default with a mismatched dialect code', () => {
    const app = { globalData: {} };
    globalThis.getApp = vi.fn(() => app);
    setProfile(app, 7, { ...dialects[3], qualified_code: '闽.莆仙.莆田.江口' });
    const wrapper = mount(DialectSelector, { props: { visible: true, dialects, ownerScope: 7 } });
    expect(wrapper.vm.resolvedDefaultDialect).toBeNull();
    wrapper.unmount();
  });

  it('recommends an eligible single-area dialect after drilling down to a township', async () => {
    const wrapper = mount(DialectSelector, { props: { visible: true, dialects } });
    expect(loadAccentCatalog).not.toHaveBeenCalled();
    await click(wrapper, '按地名找');
    await click(wrapper, '莆田市');
    await click(wrapper, '城厢区');
    expect(wrapper.text()).toContain('龙桥街道');
    expect(wrapper.text()).not.toContain('东海镇');
    await click(wrapper, '查看福建省莆田市城厢区龙桥街道的推荐口音', 'ariaLabel');
    expect(wrapper.text()).toContain('请确认这里的推荐口音');
    expect(wrapper.emitted('change')).toBeUndefined();
    await click(wrapper, '选这个口音');
    expect(wrapper.emitted('change')[0][0]).toMatchObject({ value: 4, dialect: dialects[3] });
    expect(uni.setStorageSync).toHaveBeenLastCalledWith('dialect-selector:recent:guest', '[4]');
  });

  it('switches townships before confirming and lets a new search replace the town', async () => {
    const wrapper = mount(DialectSelector, {
      props: { visible: true, dialects: [...dialects, west], initialMode: 'place' },
    });
    await flushPromises();
    await click(wrapper, '莆田市');
    await click(wrapper, '城厢区');
    await click(wrapper, '查看福建省莆田市城厢区龙桥街道的推荐口音', 'ariaLabel');
    await click(wrapper, '东海镇');
    expect(wrapper.text()).toContain('赖溪以西');
    expect(wrapper.text()).not.toContain('赖溪以东');
    expect(getButton(wrapper, 'text', '东海镇').props('variant')).toBe('primary');
    expect(wrapper.emitted('change')).toBeUndefined();
    expect(uni.setStorageSync).not.toHaveBeenCalled();
    const search = wrapper.findComponent({ name: 'BaseField' });
    search.vm.$emit('update:modelValue', '龙桥');
    await flushPromises();
    expect(wrapper.vm.selectedAccentPlace).toBeNull();
    expect(wrapper.text()).not.toContain('赖溪以西');
    await click(wrapper, '查看福建省莆田市城厢区龙桥街道的推荐口音', 'ariaLabel');
    await click(wrapper, '返回地点列表', 'ariaLabel');
    expect(wrapper.vm.placeQuery).toBe('龙桥');
    expect(wrapper.vm.placeCounty).toBe('城厢区');
  });

  it('offers eligible landmark and whole-town options without applying a default on search', async () => {
    const wrapper = mount(DialectSelector, {
      props: { visible: true, dialects: [...dialects, west, unsplit], value: 4 },
    });
    await click(wrapper, '按地名找');
    wrapper.vm.placeQuery = '东海';
    await flushPromises();
    await click(wrapper, '查看福建省莆田市城厢区东海镇的推荐口音', 'ariaLabel');
    expect(wrapper.text()).toContain('赖溪以西');
    expect(wrapper.text()).toContain('东海微片 · 东海西片 · 片区默认');
    expect(wrapper.text()).not.toContain('东海罗屿片');
    expect(wrapper.text()).toContain('不确定，选全镇口音');
    expect(wrapper.text()).not.toContain('赖溪以东');
    expect(wrapper.emitted('change')).toBeUndefined();
    await click(wrapper, '选择不确定，选全镇口音', 'ariaLabel');
    expect(wrapper.emitted('change')[0][0].value).toBe(unsplit.id);
  });

  it('keeps homonymous villages separate and uses the town only as a suggestion', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    const zone = { id: 601, name: '荔城微片', qualified_code: '闽.莆仙.洋面.城里.荔城' };
    const wrapper = mount(DialectSelector, {
      props: {
        visible: true, dialects: [...dialects, zone, west, east], initialMode: 'place',
      },
    });
    try {
      await flushPromises();
      const rows = fixture.places.map((p, i) => ({
        name: '示例村',
        full_name: `${p.full_name}示例村`,
        id: i + 1,
        town_code: p.code,
        dialect_ids: [],
      }));
      rawRequest.get.mockResolvedValueOnce({ results: rows });
      wrapper.vm.placeQuery = '示例村';
      await wrapper.vm.$nextTick();
      await vi.advanceTimersByTimeAsync(280);
      expect(rawRequest.get).toHaveBeenLastCalledWith(
        '/recordings/local-places/',
        { q: '示例村' },
        { auth: false, loading: false, visitor: false },
      );
      expect(wrapper.text()).toContain(rows[0].full_name);
      expect(wrapper.text()).toContain(rows[1].full_name);
      await click(wrapper, `查看${rows[1].full_name}的推荐口音`, 'ariaLabel');
      expect(wrapper.text()).toContain('按东海镇资料推荐');
      expect(wrapper.text()).toContain('赖溪以西');
      expect(wrapper.text()).toContain('赖溪以东');
      expect(wrapper.emitted('change')).toBeUndefined();
      await click(wrapper, '返回地点列表', 'ariaLabel');
      await wrapper.get(`[aria-label="${rows[0].full_name}"]`).trigger('click');
      await click(wrapper, '选这个口音');
      expect(wrapper.emitted('change')[0][0].value).toBe(zone.id);
    } finally {
      wrapper.unmount();
      vi.useRealTimers();
    }
  });

  it('does not assign the town default when a speaker declines to choose a side', async () => {
    const zone = { id: 610, name: '东海微片', qualified_code: '闽.莆仙.下路.枫亭.东海' };
    const wrapper = mount(DialectSelector, {
      props: {
        visible: true, dialects: [...dialects, west, east, unsplit, zone], initialMode: 'place',
      },
    });
    await flushPromises();
    wrapper.vm.placeQuery = '东海';
    await flushPromises();
    await click(wrapper, '查看福建省莆田市城厢区东海镇的推荐口音', 'ariaLabel');
    await click(wrapper, '选择不确定 · 只选莆仙话', 'ariaLabel');
    expect(wrapper.emitted('change')[0][0].value).toBe(dialects[1].id);
    wrapper.unmount();
  });

  it('offers the actual microzone first and keeps the individual locality IDs', async () => {
    const zone = { id: 500, name: '荔城', qualified_code: '闽.莆仙.洋面.城里.荔城' };
    const locality = { id: 31, name: '西天尾', qualified_code: '闽.莆仙.莆田.西天尾' };
    const wrapper = mount(DialectSelector, {
      props: { visible: true, dialects: [...dialects, locality, zone] },
    });
    await wrapper.setData({ query: '荔城' });
    expect(wrapper.vm.searchResults[0].id).toBe(500);
    expect(wrapper.vm.searchResults).toHaveLength(3);
    await click(wrapper, '按口音找');
    expect(wrapper.text()).not.toContain('西天尾');
    await click(wrapper, '查看荔城微片的地点', 'ariaLabel');
    expect(wrapper.vm.accentRows.slice(-3).map((item) => item.label)).toEqual(['荔城微片', '城里', '西天尾']);
    expect(wrapper.emitted('change')).toBeUndefined();
    await click(wrapper, '返回上一级', 'ariaLabel');
    await click(wrapper, '荔城微片');
    expect(wrapper.emitted('change')[0][0]).toMatchObject({ value: 500, dialect: zone });
    expect(loadAccentCatalog).not.toHaveBeenCalled();
  });

  it('includes newly created places below the zone alongside existing dialect points', async () => {
    const zone = { id: 500, name: '荔城', qualified_code: '闽.莆仙.洋面.城里.荔城' };
    const place = { id: 501, name: '东街', qualified_code: `${zone.qualified_code}.东街` };
    const wrapper = mount(DialectSelector, {
      props: { visible: true, dialects: [zone, dialects[3], place], initialMode: 'tree' },
    });
    await click(wrapper, '查看荔城微片的地点', 'ariaLabel');
    expect(wrapper.vm.childNodes.map((node) => node.id).sort()).toEqual([4, 501]);
    await click(wrapper, '按口音找');
    await click(wrapper, '查看荔城微片的地点', 'ariaLabel');
    await click(wrapper, '选择东街', 'ariaLabel');
    expect(wrapper.emitted('change')[0][0]).toMatchObject({ value: 501, dialect: place });
  });

  it('opens at the selected microzone, orders the tree and respects manual collapse', async () => {
    const zone = { id: 500, name: '荔城', qualified_code: '闽.莆仙.洋面.城里.荔城' };
    const other = { id: 501, name: '鲤城', qualified_code: '闽.莆仙.仙溪.城关.鲤城' };
    const wrapper = mount(DialectSelector, {
      props: { visible: true, value: 500, dialects: [other, ...dialects, zone] },
    });
    expect(wrapper.vm.mode).toBe('accent');
    expect(wrapper.vm.accentRows.map((row) => row.label))
      .toEqual(['洋面大片', '城里小片', '荔城微片', '仙溪大片']);
    const selected = getButton(wrapper, 'text', '荔城微片');
    expect(selected.props('variant')).toBe('primary');
    expect(selected.vm.$attrs['aria-pressed']).toBe('true');
    expect(selected.props('icon')).toBe('check');
    const info = getButton(wrapper, 'ariaLabel', '查看荔城微片的方言介绍');
    expect(info.props('icon')).toBe('info-circle');
    expect(info.vm.$attrs.title).toBe(info.props('ariaLabel'));
    rawRequest.get.mockResolvedValueOnce(zone);
    await click(wrapper, '查看荔城微片的方言介绍', 'ariaLabel');
    expect(wrapper.vm.inspecting.id).toBe(zone.id);
    expect(wrapper.emitted('change')).toBeUndefined();
    await click(wrapper, '返回选择', 'ariaLabel');
    expect(wrapper.vm.accentHeading).toBe('洋面大片 › 城里小片');
    await click(wrapper, '洋面大片');
    await click(wrapper, '全部方言');
    await click(wrapper, '按口音找');
    expect(wrapper.text()).not.toContain('荔城微片');
    await click(wrapper, '仙溪大片');
    await click(wrapper, '城关小片');
    await click(wrapper, '鲤城微片');
    expect(wrapper.emitted('change')[0][0].value).toBe(other.id);
  });

  it('switches adjacent microzones without inventing a selectable zone or representative ID', async () => {
    const locality = { id: 35, name: '涵江', qualified_code: '闽.莆仙.莆田.涵江' };
    const wrapper = mount(DialectSelector, {
      props: { visible: true, dialects: [...dialects, locality], initialMode: 'accent' },
    });
    await click(wrapper, '荔城微片');
    expect(wrapper.vm.accentRows.filter((row) => row.direct).map((row) => row.label)).toEqual(['城里']);
    await click(wrapper, '涵西微片');
    expect(wrapper.vm.accentHeading).toBe('洋面大片 › 城里小片 › 涵西微片');
    expect(wrapper.emitted('change')).toBeUndefined();
    await click(wrapper, '返回上一级', 'ariaLabel');
    expect(wrapper.vm.accentHeading).toBe('洋面大片 › 城里小片');
    await click(wrapper, '涵西微片');
    await click(wrapper, '选择涵江', 'ariaLabel');
    expect(wrapper.emitted('change')[0][0].value).toBe(locality.id);
  });

  it('finds the original Xianyou point without the place catalogue or any unrelated dialect', async () => {
    const point = { id: 36, name: '城关', qualified_code: '闽.莆仙.仙游.城关' };
    loadAccentCatalog.mockRejectedValueOnce(new Error('offline'));
    const wrapper = mount(DialectSelector, { props: { visible: true, dialects: [point] } });
    await click(wrapper, '按地名找');
    expect(wrapper.text()).toContain('暂时读不到莆仙口音资料');
    await click(wrapper, '按口音找');
    expect(wrapper.text()).not.toContain('洋面大片');
    expect(wrapper.vm.accentHeading).toBe('仙溪大片 › 城关小片 › 鲤城微片');
    await click(wrapper, '选择城关', 'ariaLabel');
    expect(wrapper.emitted('change')[0][0]).toMatchObject({ value: 36, dialect: point });
    await click(wrapper, '全部方言');
    await wrapper.setProps({ dialects: [dialects[0]] });
    expect(wrapper.text()).toContain('闽语');
    expect(wrapper.text()).not.toContain('按地名找');
    expect(wrapper.text()).not.toContain('按口音找');
  });

  it('opens in the requested regional mode once the dialect input arrives', async () => {
    const wrapper = mount(DialectSelector, {
      props: { visible: true, dialects: [], initialMode: 'place' },
    });
    expect(loadAccentCatalog).not.toHaveBeenCalled();
    await wrapper.setProps({ dialects });
    await flushPromises();
    expect(wrapper.vm.mode).toBe('place');
    expect(wrapper.text()).toContain('莆田市');
    expect(loadAccentCatalog).toHaveBeenCalledTimes(1);
  });
});
