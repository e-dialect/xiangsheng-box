import { flushPromises, shallowMount } from '@vue/test-utils';
import {
  afterEach, expect, it, vi,
} from 'vitest';
import ArticleReader from '@/components/details/ArticleReader.vue';
import ArticleWord from '@/components/details/ArticleWord.vue';
import ArticleComparison from '@/components/details/ArticleComparison.vue';
import Suggestions from '@/pages/recordings/components/ArticleEntrySuggestions.vue';
import rawRequest from '@/utils/rawRequest';

vi.mock('@/utils/rawRequest', () => ({ default: { get: vi.fn() } }));
afterEach(() => { vi.useRealTimers(); vi.resetAllMocks(); });

it('sends only the trailing word and inserts a reviewed selection without overwriting earlier prose', async () => {
  vi.useFakeTimers();
  const row = {
    id: 21, display_writing: '样本', status: 'reviewed', usage_dialect: {},
  };
  rawRequest.get.mockResolvedValue({ results: [row, { ...row, id: 22, status: 'draft' }] });
  const view = shallowMount(Suggestions, { props: { content: '保留正文 #样' } });
  await vi.advanceTimersByTimeAsync(250);
  await flushPromises();
  expect(rawRequest.get).toHaveBeenCalledWith('/heritage/article-words/', {
    search: '样', mode: 'literal', status: 'reviewed', page_size: 5,
  }, { auth: false, loading: false });
  const buttons = view.findAllComponents({ name: 'BaseButton' });
  expect(buttons).toHaveLength(1);
  buttons[0].vm.$emit('click');
  expect(view.emitted('insert')).toEqual([['保留正文 #样本[entry:21]']]);
  view.unmount();
});

it('ignores a stale result after the author deletes the hashtag', async () => {
  vi.useFakeTimers();
  let complete;
  rawRequest.get.mockReturnValue(new Promise((resolve) => { complete = resolve; }));
  const view = shallowMount(Suggestions, { props: { content: '#样' } });
  await vi.advanceTimersByTimeAsync(250);
  await view.setProps({ content: '改写' });
  complete({ results: [{ id: 1, display_writing: '过时', status: 'reviewed' }] });
  await flushPromises();
  expect(view.vm.rows).toEqual([]);
  view.unmount();
});

it('reads the inserted word 对比 as a card and keeps a standalone multi-entry comparison', async () => {
  vi.useFakeTimers();
  rawRequest.get.mockResolvedValueOnce({
    results: [{
      id: 123, display_writing: '对比', status: 'reviewed', usage_dialect: {},
    }],
  }).mockResolvedValue({ ids: [123] });
  const editor = shallowMount(Suggestions, { props: { content: '#对' } });
  await vi.advanceTimersByTimeAsync(250);
  await flushPromises();
  editor.getComponent({ name: 'BaseButton' }).vm.$emit('click');
  const [[inserted]] = editor.emitted('insert');
  expect(inserted).toBe('#对比[entry:123]');
  editor.unmount();

  const content = `${inserted}\n请读${inserted}。\n#对比[entry:123,entry:456]`;
  const reader = shallowMount(ArticleReader, { props: { content } });
  await flushPromises();
  const words = reader.findAllComponents(ArticleWord);
  expect(words).toHaveLength(2);
  words.forEach((word) => {
    expect(word.props()).toMatchObject({ entryId: '123', label: '对比', playable: true });
  });
  expect(reader.getComponent(ArticleComparison).props('ids')).toEqual(['123', '456']);
  reader.unmount();
});
