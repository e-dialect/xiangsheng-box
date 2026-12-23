import { flushPromises, shallowMount } from '@vue/test-utils';
import {
  afterEach, expect, it, vi,
} from 'vitest';
import ConceptCatalog from '@/pages/concepts/index.vue';
import CollectionBoxView from '@/components/collections/CollectionBoxView.vue';
import CollectionDetails from '@/components/details/CollectionDetailBody.vue';
import DialectTreeFilterBar from '@/components/DialectTreeFilterBar.vue';
import RegionalSoundPreviews from '@/components/lexicon/RegionalSoundPreviews.vue';
import { getLexiconTopic, listExpressions, searchConcepts } from '@/services/lexicon';
import { layoutState } from '@/services/layoutState';

vi.mock('@/services/lexicon', async (importOriginal) => ({
  ...await importOriginal(),
  getLexiconTopic: vi.fn(),
  listExpressions: vi.fn(),
  searchConcepts: vi.fn(),
}));
vi.mock('@/services/dialectCapabilities', async (importOriginal) => ({
  ...await importOriginal(),
  useDialectCapabilities: () => ({}),
}));

const local = { id: 2, qualified_code: '甲.乙.丙.丁', name: '丁' };
const remote = { id: 3, qualified_code: '甲.乙.丙外.丁', name: '丁' };
const sample = (dialect, id) => ({
  dialect, headword: '甲', featured_recording_id: id, ipa: 'pa',
});
const mixed = {
  id: 11, code: 'both', label: '甲乙', preview_variants: [sample(local, 5), sample(remote, 6)],
};
const legacy = { id: 12, code: 'old', label: '旧词', preview_variants: [sample({ name: '丁' }, 7)] };
const silent = { id: 13, code: 'none', label: '没有录音' };
const more = { id: 14, code: 'more', label: '后页', preview_variants: [sample(local, 9)] };
const topic = { id: 15, title: '测试集盒' };
const first = { topic, results: [mixed, legacy, silent], next: 2 };
const next = { topic, results: [more], next: null };
const layout = { isSplitView: layoutState.isSplitView, width: layoutState.width };
const global = { renderStubDefaultSlot: true, stubs: { DialectTreeFilterBar: false } };

function deferred() {
  let resolve;
  const promise = new Promise((accept) => { resolve = accept; });
  return { promise, resolve };
}

afterEach(() => {
  Object.assign(layoutState, layout);
  vi.clearAllMocks();
});

it('filters sounds, keeps a matching concept and preserves unclassified rows when cleared', async () => {
  searchConcepts.mockResolvedValueOnce(first).mockResolvedValueOnce(next);
  const page = shallowMount(ConceptCatalog, { global });
  await page.vm.openConceptIndex();
  await flushPromises();
  expect(searchConcepts.mock.calls.map(([{ page: number }]) => number)).toEqual([1, 2]);
  expect(page.vm.page).toBe(1);
  const bar = page.getComponent(DialectTreeFilterBar);
  expect(bar.props('dialects')).toEqual([local, remote]);
  expect(page.vm.resultRows).toEqual(first.results);
  await bar.get('[aria-label="甲 · 乙 · 丙 · 丁"]').trigger('keydown', { key: 'Enter' });
  expect(page.vm.resultRows.map((row) => row.id)).toEqual([11]);
  expect(page.getComponent(RegionalSoundPreviews).props('variants')).toEqual([sample(local, 5)]);
  expect(page.vm.hasMore).toBe(true);
  await page.vm.load(2);
  expect(page.vm.resultRows.map((row) => row.id)).toEqual([11, 14]);
  expect(searchConcepts).toHaveBeenCalledTimes(2);
  await bar.get('[aria-label="清除方言筛选"]').trigger('tap');
  expect(page.vm.resultRows).toEqual([...first.results, more]);
  expect(page.vm.hasMore).toBe(false);
  page.unmount();
});

it('retains topic scope across pages and restores all rows for an older response', async () => {
  layoutState.isSplitView = false;
  getLexiconTopic.mockResolvedValueOnce(first).mockResolvedValueOnce(next)
    .mockResolvedValueOnce({ topic, results: [legacy], next: null });
  const view = shallowMount(CollectionBoxView, {
    props: { topicId: 15, mode: 'list', dialect: '甲' }, global,
  });
  await flushPromises();
  view.getComponent(DialectTreeFilterBar).vm.$emit('update:modelValue', '甲.乙.丙');
  await view.vm.$nextTick();
  expect(view.getComponent(RegionalSoundPreviews).props('variants')).toEqual([sample(local, 5)]);
  await view.vm.loadPage(view.vm.nextPage);
  expect(getLexiconTopic).toHaveBeenLastCalledWith(15, 2, '', '甲');
  expect(view.vm.visibleConcepts.map((row) => row.id)).toEqual([11, 14]);
  await view.vm.search();
  expect(view.findComponent(DialectTreeFilterBar).exists()).toBe(false);
  expect(view.vm.visibleConcepts).toEqual([legacy]);
  view.unmount();
});

it('does not start restoration for an excluded selection when the next page is prefetched', async () => {
  Object.assign(layoutState, { isSplitView: true, width: 840 });
  getLexiconTopic.mockResolvedValueOnce(first).mockResolvedValueOnce(next);
  listExpressions.mockResolvedValue({ results: [] });
  const view = shallowMount(CollectionBoxView, {
    props: { topicId: 15, mode: 'list', initialConcept: legacy.code }, global,
  });
  await flushPromises();
  expect(view.vm.current.id).toBe(legacy.id);
  await view.setData({ activePrefix: local.qualified_code });
  await flushPromises();
  expect(view.vm.current.id).toBe(mixed.id);
  expect(view.vm.restoring).toBe(false);
  expect(getLexiconTopic.mock.calls.map(([, page]) => page)).toEqual([1, 2]);
  expect(view.vm.concepts).toEqual(first.results);
  view.unmount();
});

it('discards a prefetched catalog page on query change and preserves a failed next-page retry', async () => {
  const old = deferred();
  searchConcepts.mockResolvedValueOnce(first).mockReturnValueOnce(old.promise)
    .mockResolvedValueOnce({ results: [silent], next: 2 })
    .mockRejectedValueOnce(new Error('prefetch failed'))
    .mockRejectedValueOnce(new Error('append failed'))
    .mockResolvedValueOnce({ results: [more], next: null });
  const page = shallowMount(ConceptCatalog, { global });
  await page.vm.openConceptIndex();
  await flushPromises();
  await page.setData({ query: '新查询' });
  await page.vm.search();
  await flushPromises();
  old.resolve(next);
  await flushPromises();
  expect(page.vm.rows).toEqual([silent]);
  expect(page.vm.error).toBe(false);
  await page.vm.load(2);
  expect(page.vm.error).toBe(true);
  expect(page.vm.page).toBe(1);
  await page.vm.load(2);
  expect(page.vm.rows).toEqual([silent, more]);
  expect(searchConcepts.mock.calls.map(([{ q, page: number }]) => [q, number]))
    .toEqual([['', 1], ['', 2], ['新查询', 1], ['新查询', 2], ['新查询', 2], ['新查询', 2]]);
  page.unmount();
});

it('never applies a prefetched topic page from an earlier list mode or bearer', async () => {
  let token = 'fixture-original';
  const old = deferred();
  const stale = deferred();
  vi.stubGlobal('uni', {
    getStorageSync: (key) => (key === 'id' ? '7' : key === 'token' ? token : ''),
  });
  getLexiconTopic.mockResolvedValueOnce(first).mockReturnValueOnce(old.promise)
    .mockReturnValueOnce(stale.promise).mockResolvedValueOnce({ topic, results: [silent], next: null });
  const wrapper = shallowMount(CollectionBoxView, {
    props: { topicId: 15, mode: 'comparison' }, global,
  });
  try {
    await flushPromises();
    await wrapper.setProps({ mode: 'list' });
    await flushPromises();
    const reading = wrapper.vm.loadPage(2);
    old.resolve(next);
    token = 'fixture-replacement';
    stale.resolve(next);
    await reading;
    await flushPromises();
    expect(wrapper.vm.concepts).toEqual([silent]);
    expect(getLexiconTopic.mock.calls.map(([, page]) => page)).toEqual([1, 2, 2, 1]);
  } finally {
    wrapper.unmount();
    vi.unstubAllGlobals();
  }
});

it('filters confirmed collection audio without changing editing order or private playback', async () => {
  layoutState.isSplitView = false;
  const voice = (id, place, status = {}) => ({
    id, recording: { id, usage_dialect: place, ...status },
  });
  const items = [
    voice(1, local), voice(2, remote), voice(3, local, { visibility: false }),
    { ...voice(4, { qualified_code: '待核' }), needs_review: true },
  ];
  const sections = [
    { id: 1, entry: { id: 34, display_writing: '示例' }, recordings: items },
    { id: 2, entry: { id: 35, display_writing: '空' }, recordings: [] },
  ];
  const view = shallowMount(CollectionDetails, {
    data: () => ({
      box: { id: 62, title: '示例', sections, editable: true, pending: [] },
      loading: false,
      id: 62,
    }),
    global,
  });
  expect(view.vm.dialects).toEqual([local, remote, local]);
  expect(view.vm.visibleSections).toEqual(sections);
  await view.setData({ activePrefix: '甲.乙.丙' });
  expect(view.vm.visibleSections).toHaveLength(1);
  view.vm.openSection(1);
  await view.vm.$nextTick();
  expect(view.vm.readingSection.recordings.map(({ id }) => id)).toEqual([1, 3]);
  expect(view.vm.readingEntry.public_recordings.map(({ id }) => id)).toEqual([1]);
  await view.setData({ organizing: true, readingSectionId: null });
  expect(view.vm.dialects).toEqual([]);
  expect(view.vm.visibleSections).toEqual(sections);
  expect(view.vm.box.sections[0].recordings).toHaveLength(4);
  view.unmount();
});
