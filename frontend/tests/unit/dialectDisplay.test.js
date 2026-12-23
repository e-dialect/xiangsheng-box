import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import DialectLabel from '@/components/DialectLabel.vue';
import DialectSelector from '@/components/DialectSelector.vue';
import DialectProfile from '@/components/DialectProfile.vue';
import BaseButton from '@/components/BaseButton.vue';
import { selectBrowsingDialect } from '@/services/browsingContext';
import { productProfile } from '@/services/productProfile';
import { dialectDisplayDetail, formatDialectLabel } from '@/utils/dialectDisplay';
import { readingLocation, registerDialectCatalog } from '@/utils/dialectTree';
import { readingPlace } from '@/utils/readingContext';
import rawRequest from '@/utils/rawRequest';

vi.mock('station-materials.json', () => import('../fixtures/stationExample'));
vi.mock('@/utils/rawRequest', () => ({ default: { get: vi.fn() } }));

const point = {
  id: 21,
  name: '甲微片',
  qualified_code: '示例.西.甲',
  path_names: ['示例语', '西小片', '甲微片'],
  common_name: '示例话',
  region_name: ['甲市', '东县'],
};
const neighbor = {
  ...point,
  id: 22,
  name: '乙微片',
  qualified_code: '示例.西.乙',
  path_names: ['示例语', '西小片', '乙微片'],
  region_name: ['甲市', '西县'],
};
const other = {
  ...point,
  id: 23,
  qualified_code: '另例.西.甲',
  common_name: '另例话',
  region_name: ['甲市', '北县'],
};
const scope = { name: '示例语', qualified_code: '示例', common_name: '示例话' };
const originalScope = productProfile.default_dialect;

function selector() {
  return mount(DialectSelector, {
    props: { visible: true, dialects: [point, neighbor, other] },
  });
}

async function choose(wrapper, text) {
  const button = wrapper.findAllComponents(BaseButton).find((row) => row.props('text') === text);
  button.vm.$emit('click');
  await flushPromises();
}

describe('public dialect names', () => {
  beforeEach(() => {
    productProfile.default_dialect = '';
    vi.stubGlobal('uni', { getStorageSync: vi.fn(), setStorageSync: vi.fn() });
    vi.stubGlobal('getApp', () => ({ globalData: {} }));
    rawRequest.get.mockReset();
  });
  afterEach(() => {
    selectBrowsingDialect(null);
    productProfile.default_dialect = originalScope;
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  it('keeps a recording label when the feed loads a conflicting directory ID', () => {
    const clip = { usage_dialect: { id: 3, name: '四川话' } };
    expect(formatDialectLabel(clip)).toBe('四川话');
    registerDialectCatalog([
      { id: 3, name: '莆仙方言', qualified_code: '闽.莆仙' },
      { id: 7, name: '示例语', qualified_code: '示' },
      { id: 8, name: '西小片', qualified_code: '示.西' },
    ]);
    try {
      expect(formatDialectLabel(clip)).toBe('四川话');
      expect(readingLocation({ id: 3, qualified_code: '示.西' })).toBe('示例语 · 西小片');
      expect(readingLocation({ id: 3, qualified_code: '另.东' })).toBe('另 · 东');
      expect(readingLocation({ id: 8, name: '西小片' })).toBe('示例语 · 西小片');
      expect(readingLocation({ id: 8 })).toBe('示例语 · 西小片');
    } finally {
      registerDialectCatalog([]);
    }
  });

  it('shortens verified labels only within the selected language or station', () => {
    const row = { usage_dialect: point, place: { name: '采录村' }, address: '某巷九号' };
    expect(formatDialectLabel(row, 'all')).toBe('示例话 · 甲市');
    expect(formatDialectLabel(row, scope)).toBe('甲市 · 东县');
    expect(formatDialectLabel(row, '示')).toBe('示例话 · 甲市');
    expect(formatDialectLabel(row, { ...scope, common_name: '他语' })).toBe('示例话 · 甲市');
    selectBrowsingDialect(scope);
    expect(formatDialectLabel(point)).toBe('甲市 · 东县');
    expect(readingPlace(point)).toBe('甲市 · 东县');
    expect(readingLocation(other)).toBe('另例话 · 甲市');
    selectBrowsingDialect(null);
    productProfile.default_dialect = '示例';
    expect(formatDialectLabel(row)).toBe('甲市 · 东县');
    expect(formatDialectLabel(row, 'all')).toBe('示例话 · 甲市');
    expect(rawRequest.get).not.toHaveBeenCalled();
  });

  it('does not infer accents from addresses, private metadata or malformed region names', () => {
    expect(formatDialectLabel({ usage_dialect: null, place: { name: '采录村' } })).toBe('');
    expect(formatDialectLabel({ name: '试音', place: '某巷' })).toBe('');
    expect(formatDialectLabel({ ...point, region_name: null })).toBe('示例话');
    expect(formatDialectLabel({ ...point, region_name: '甲市' })).toBe('示例话 · 甲市');
    expect(formatDialectLabel({ ...point, region_name: ['某镇', '乙县'] })).toBe('示例话');
    expect(formatDialectLabel({ ...point, region_name: ['甲市', '乙村'] }, scope)).toBe('甲市');
    const plain = { ...point, common_name: undefined, external_refs: { display: point } };
    expect(dialectDisplayDetail(plain)).toBeNull();
    expect(formatDialectLabel(plain)).toBe('示例语 · 西小片');
    expect(formatDialectLabel({
      usage_dialect: { qualified_code: '闽.莆仙.莆田.城里' }, place: { name: '村名' },
    })).toBe('荔城微片');
    expect(formatDialectLabel({
      usage_dialect: { qualified_code: '闽.莆仙.莆田' },
      pronunciation: { source: 'legacy_recording' },
    })).toBe('荔城微片');
  });

  it('keeps both display and academic labels in the detail view and rejects mismatched IDs', async () => {
    const card = mount(DialectLabel, { props: { dialect: point } });
    expect(card.text()).toBe('示例话 · 甲市');
    await card.setProps({ mode: 'detail' });
    expect(card.text()).toContain('示例话 › 甲市 › 东县');
    expect(card.text()).toContain('学术分片 · 示例语 · 西小片 · 甲微片');
    expect(card.text()).not.toContain(point.qualified_code);
    rawRequest.get.mockResolvedValueOnce({ ...other, id: point.id });
    const profile = mount(DialectProfile, { props: { dialect: point } });
    await flushPromises();
    expect(profile.text()).toContain('示例话 › 甲市 › 东县');
    expect(profile.text()).not.toContain('另例话');
    expect(profile.text()).toContain('方言资料暂时无法读取');
    card.unmount();
    profile.unmount();
  });

  it('offers city groups by language and keeps the academic tree and explicit choice', async () => {
    const wrapper = selector();
    expect(wrapper.text()).toContain('按市县找口音');
    expect(wrapper.text()).toContain('全部方言');
    await choose(wrapper, '示例话 · 甲市');
    expect(wrapper.vm.searchResults.map((row) => row.id)).toEqual([21, 22]);
    expect(wrapper.text()).toContain('示例话 › 甲市 › 西县');
    expect(wrapper.emitted('change')).toBeUndefined();
    await choose(wrapper, '返回全部方言');
    await wrapper.setData({ query: '西县' });
    expect(wrapper.vm.searchResults.map((row) => row.id)).toEqual([22]);
    await choose(wrapper, '就选这里');
    expect(wrapper.emitted('change')[0][0].value).toBe(22);
    wrapper.unmount();
  });

  it('limits directory suggestions to linked and selectable IDs, ignoring stale replies', async () => {
    vi.useFakeTimers();
    const wrapper = selector();
    let finish;
    rawRequest.get.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    await wrapper.setData({ query: '旧名' });
    await vi.advanceTimersByTimeAsync(300);
    rawRequest.get.mockResolvedValueOnce({
      results: [
        {
          name: '新名镇', full_name: '不应出现在列表里', level: 'town', dialect_ids: [21, 22, 99],
        },
        { name: '新名村', level: 'village', dialect_ids: [23] },
        { name: '无关县', level: 'district', dialect_ids: [23] },
      ],
    });
    await wrapper.setData({ query: '新名' });
    await vi.advanceTimersByTimeAsync(300);
    expect(rawRequest.get).toHaveBeenLastCalledWith('/lexicon/places/', {
      q: '新名', include_mapping: 'true',
    }, { auth: false, visitor: false, loading: false });
    finish({ results: [{ name: '旧名市', level: 'city', dialect_ids: [23] }] });
    await vi.advanceTimersByTimeAsync(1);
    expect(wrapper.vm.placeHits).toEqual(['21', '22']);
    expect(wrapper.vm.searchResults.map((row) => row.id)).toEqual([21, 22]);
    expect(wrapper.text()).not.toContain('不应出现在列表里');
    expect(wrapper.emitted('change')).toBeUndefined();
    await wrapper.setData({ query: '采录村' });
    await vi.advanceTimersByTimeAsync(300);
    expect(wrapper.vm.placeHits).toEqual([]);
    expect(rawRequest.get).toHaveBeenCalledTimes(2);
    wrapper.unmount();
  });
});
