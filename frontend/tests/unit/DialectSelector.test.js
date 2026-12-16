// Artificial district names and control records for the region selector.
import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import BaseButton from '@/components/BaseButton.vue';
import DialectLabel from '@/components/DialectLabel.vue';
import DialectSelector from '@/components/DialectSelector.vue';
import { loadAccentCatalog } from '@/services/accentCatalog';
import { fallbackProductProfile, productProfile } from '@/services/productProfile';
import { hydrateAppSessionFromStorage } from '@/services/session';
import {
  dialectBreadcrumb,
  dialectCardLabel,
  findDialectByCode,
  registerDialectCatalog,
} from '@/utils/dialectTree';

vi.mock('@/services/accentCatalog', () => ({
  loadAccentCatalog: vi.fn(),
}));

function setProfile(app, id, dialect = null) {
  uni.getStorageSync.mockImplementation((key) => ({ token: id && 'current', id }[key]));
  hydrateAppSessionFromStorage(app.globalData);
  app.globalData.userInfo = id && dialect ? { id, primary_dialect: dialect } : null;
  hydrateAppSessionFromStorage(app.globalData);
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
    id: 3, name: '试甲区', code: '试甲区', qualified_code: '闽.莆仙.试甲区', sort_order: 1,
  },
  {
    id: 4,
    name: '试庚镇',
    code: '试庚镇',
    qualified_code: '闽.莆仙.试甲区.试庚镇',
    sort_order: 1,
  },
];

const west = {
  id: 30, name: '东海西片', qualified_code: '闽.莆仙.试甲区.试片甲.东海西片',
};
const east = {
  id: 31, name: '东海东片', qualified_code: '闽.莆仙.试甲区.试片甲.东海东片',
};
const unsplit = {
  id: 32, name: '东海', qualified_code: '闽.莆仙.试甲区.东海',
};
const fixture = {
  branches: [{
    key: 'district-a',
    label: '试甲区',
    dialect_code: dialects[2].qualified_code,
    default_dialect: dialects[3].qualified_code,
    children: [{
      key: 'group-a',
      label: '试片甲',
      children: [{
        key: 'luoyu', label: '东海罗屿片', features: ['保留鼻化韵', '撮口展唇'], children: [],
      }],
    }],
  }],
  places: [
    {
      code: 'pxm-350302001',
      name: '龙桥街道',
      full_name: '福建省试甲区市城厢区龙桥街道',
      prefecture: '试甲区市',
      county: '城厢区',
      level: 'town',
      default_dialect: dialects[3].qualified_code,
      sub_areas: [],
    },
    {
      code: 'pxm-350302103',
      name: '东海镇',
      full_name: '福建省试甲区市城厢区东海镇',
      prefecture: '试甲区市',
      county: '城厢区',
      level: 'town',
      default_dialect: west.qualified_code,
      sub_areas: [
        {
          key: 'west', label: '赖溪以西', dialect_slice: '试甲区 › 试片甲 › 东海罗屿片',
          dialect_leaf: west.qualified_code, hint: '撮口展唇', is_default: true,
        },
        {
          key: 'east', label: '赖溪以东', dialect_slice: '试甲区 › 试片甲 › 海湾主流片',
          dialect_leaf: east.qualified_code,
        },
        { key: 'unsure', label: '不确定，选全镇口音', dialect_leaf: unsplit.qualified_code },
      ],
    },
  ],
  dialects: [
    { id: 9999, code: west.qualified_code, label: west.name, slice_key: 'luoyu' },
    { id: east.id, code: east.qualified_code, label: east.name, slice_key: 'luoyu' },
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
    expect(dialectCardLabel(dialects[1], dialects)).toBe('闽语 · 莆仙方言');
    expect(dialectCardLabel(dialects[3], dialects)).toBe('闽语 · 莆仙方言 · 试甲区 · 试庚镇');
    expect(dialectBreadcrumb(dialects[3], dialects)).toBe('闽语 › 莆仙方言 › 试甲区 › 试庚镇');

    const card = mount(DialectLabel, { props: { dialect: dialects[3], dialects } });
    expect(card.text()).toBe('闽语 · 莆仙方言 · 试甲区 · 试庚镇');
    expect(card.text()).not.toContain('闽.莆仙');
  });

  it('preserves parent scope and intermediate regions from API names or fallback codes', () => {
    expect(dialectCardLabel(dialects[0], dialects)).toBe('闽语');
    expect(dialectCardLabel(dialects[2], dialects)).toBe('闽语 · 莆仙方言 · 试甲区');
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
    expect(wrapper.text()).toContain('莆仙方言');

    wrapper.vm.selectNode(wrapper.vm.currentNode);
    expect(wrapper.emitted('change')[0][0]).toMatchObject({ value: 2 });

    await wrapper.setProps({ visible: true, value: 4 });
    await wrapper.vm.$nextTick();
    expect(wrapper.vm.currentNode.id).toBe(4);
    expect(wrapper.text()).toContain('闽语 › 莆仙方言 › 试甲区 › 试庚镇');
  });

  it('puts 试丁镇 above 三试丁镇 and names both choices unambiguously', async () => {
    const matches = ['三试丁镇', '试丁镇'].map((name, index) => ({
      id: 41 + index, name, code: name, qualified_code: `闽.莆仙.试甲区.${name}`,
      parent_id: 3, sort_order: 2 + index,
    }));
    const wrapper = mount(DialectSelector, {
      props: { visible: true, dialects: [...dialects, ...matches] },
    });
    wrapper.vm.query = '试丁镇';
    await wrapper.vm.$nextTick();
    expect(wrapper.vm.searchResults.map((item) => item.name)).toEqual(['试丁镇', '三试丁镇']);
    expect(wrapper.text()).toContain('选试丁镇');
    expect(wrapper.text()).toContain('选三试丁镇');
    await wrapper.find('.dialect-selector__result-copy').trigger('tap');
    expect(wrapper.emitted('change')[0][0].value).toBe(42);
    wrapper.unmount();
  });

  it('searches internal aliases but only renders human-facing paths', async () => {
    const wrapper = mount(DialectSelector, { props: { visible: true, dialects } });
    wrapper.vm.query = '闽.莆仙.试甲区.试庚镇';
    await wrapper.vm.$nextTick();

    expect(wrapper.vm.searchResults.map((item) => item.id)).toContain(4);
    expect(wrapper.text()).toContain('闽语 › 莆仙方言 › 试甲区 › 试庚镇');
  });

  it('shows local pronunciation defaults and keeps the parent available for unspecified townships', () => {
    const localDialects = [
      ...dialects,
      { id: 5, name: '试丙区', qualified_code: '闽.莆仙.试丙区', sort_order: 3 },
      { id: 6, name: '试甲镇', qualified_code: '闽.莆仙.试丙区.试甲镇', sort_order: 1 },
      { id: 7, name: '试乙镇', qualified_code: '闽.莆仙.试丙区.试乙镇', sort_order: 2 },
    ];
    Object.assign(productProfile, fallbackProductProfile('pxm.test.example.invalid'));
    const wrapper = mount(DialectSelector, {
      props: { visible: true, dialects: localDialects, value: 5 },
    });
    try {
      const nodes = wrapper.findAll('.dialect-selector__node');
      expect(nodes.map((node) => node.get('.dialect-selector__node-name').text())).toEqual(['试甲镇', '试乙镇']);
      expect(nodes.every((node) => !/默认口音|常见口音/u.test(node.text()))).toBe(true);
      expect(wrapper.text()).toContain('闽语 › 莆仙话 › 试丙区');
      expect(wrapper.emitted('change')).toBeUndefined();
      wrapper.vm.selectNode(wrapper.vm.currentNode);
      expect(wrapper.emitted('change')[0][0].value).toBe(5);

      expect(findDialectByCode(localDialects, '闽.莆仙.试乙区.试甲镇')).toBeUndefined();
      expect(findDialectByCode(localDialects, '闽.莆仙.试甲区.试乙镇')).toBeUndefined();
      expect(findDialectByCode(localDialects, '闽.莆仙.试甲区').id).toBe(3);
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

    expect(wrapper.text()).toContain('默认 · 闽语 · 莆仙方言 · 试甲区 · 试庚镇');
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
    setProfile(app, 7, { ...dialects[3], qualified_code: '闽.莆仙.试甲区.试丁镇' });
    const wrapper = mount(DialectSelector, { props: { visible: true, dialects, ownerScope: 7 } });
    expect(wrapper.vm.resolvedDefaultDialect).toBeNull();
    wrapper.unmount();
  });

  it('recommends an eligible single-area dialect after drilling down to a township', async () => {
    const wrapper = mount(DialectSelector, { props: { visible: true, dialects } });
    expect(loadAccentCatalog).not.toHaveBeenCalled();
    await click(wrapper, '按乡镇找');
    await click(wrapper, '试甲区市');
    await click(wrapper, '城厢区');
    expect(wrapper.text()).toContain('龙桥街道');
    expect(wrapper.text()).not.toContain('东海镇');
    await click(wrapper, '查看福建省试甲区市城厢区龙桥街道的推荐口音', 'ariaLabel');
    expect(wrapper.text()).toContain('请确认这里的推荐口音');
    expect(wrapper.emitted('change')).toBeUndefined();
    await click(wrapper, '选这个口音');
    expect(wrapper.emitted('change')[0][0]).toMatchObject({ value: 4, dialect: dialects[3] });
    expect(uni.setStorageSync).toHaveBeenLastCalledWith('dialect-selector:recent:guest', '[4]');
  });

  it('offers eligible landmark and whole-town options without applying a default on search', async () => {
    const wrapper = mount(DialectSelector, {
      props: { visible: true, dialects: [...dialects, west, unsplit], value: 4 },
    });
    await click(wrapper, '按乡镇找');
    wrapper.vm.placeQuery = '东海';
    await flushPromises();
    await click(wrapper, '查看福建省试甲区市城厢区东海镇的推荐口音', 'ariaLabel');
    expect(wrapper.text()).toContain('赖溪以西');
    expect(wrapper.text()).toContain('片区默认');
    expect(wrapper.text()).toContain('不确定，选全镇口音');
    expect(wrapper.text()).not.toContain('赖溪以东');
    expect(wrapper.emitted('change')).toBeUndefined();
    await click(wrapper, '选择不确定，选全镇口音', 'ariaLabel');
    expect(wrapper.emitted('change')[0][0].value).toBe(unsplit.id);
  });

  it('shows nested accent regions and selects a dialect ID from props', async () => {
    const wrapper = mount(DialectSelector, {
      props: { visible: true, dialects: [...dialects, west] },
    });
    await click(wrapper, '按口音找');
    await click(wrapper, '试甲区');
    await click(wrapper, '试片甲');
    await click(wrapper, '东海罗屿片');
    expect(wrapper.text()).toContain('保留鼻化韵');
    expect(wrapper.text()).toContain('撮口展唇');
    expect(wrapper.text()).not.toContain(east.name);
    await click(wrapper, '选择东海西片', 'ariaLabel');
    expect(wrapper.emitted('change')[0][0].value).toBe(west.id);
  });

  it('keeps the existing tree available when accent data fails and on other dialects', async () => {
    loadAccentCatalog.mockRejectedValueOnce(new Error('offline'));
    const wrapper = mount(DialectSelector, { props: { visible: true, dialects } });
    await click(wrapper, '按口音找');
    expect(wrapper.text()).toContain('暂时读不到莆仙口音资料');
    await click(wrapper, '全部方言');
    expect(wrapper.text()).toContain('闽语');
    await wrapper.setProps({ dialects: [dialects[0]] });
    expect(wrapper.text()).not.toContain('按乡镇找');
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
    expect(wrapper.text()).toContain('试甲区市');
    expect(loadAccentCatalog).toHaveBeenCalledTimes(1);
  });
});
