import { mount } from '@vue/test-utils';
import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';
import CollectionDetails from '@/pages/collections/details.vue';
import { getCollection } from '@/services/collections';

vi.mock('@/services/collections', async (importOriginal) => ({
  ...await importOriginal(), getCollection: vi.fn(),
}));

const stopPlayback = vi.fn();
const section = (id, word, recordings = []) => ({
  id,
  entry: {
    id: id + 10, display_writing: word, summary: word, pronunciation_variants: [],
  },
  recordings,
  recording_count: recordings.length,
});
const box = (sections) => ({
  title: '菜单', is_public: true, sections, pending: [], entry_count: sections.length,
});

function mountPage(sections) {
  return mount(CollectionDetails, {
    data: () => ({ box: box(sections), loading: false, id: 9 }),
    global: {
      stubs: {
        PageShell: { template: '<main><slot /></main>' },
        BaseButton: { props: ['text'], emits: ['click'], template: '<button @click="$emit(\'click\')">{{ text }}</button>' },
        EntryRecordingCard: {
          props: ['recording'],
          methods: { stopPlayback },
          template: '<span>{{ recording.original_gloss }}</span>',
        },
        EmptyState: true,
      },
    },
  });
}
const button = (page, label) => page.findAll('button').find((el) => el.text() === label);

describe('逐词阅读', () => {
  beforeEach(() => { vi.clearAllMocks(); });

  it('opens the selected word on its own reading route', async () => {
    globalThis.uni = { navigateTo: vi.fn() };
    const page = mountPage([section(7, '面线'), section(5, '红团')]);
    await button(page, '红团').trigger('click');
    expect(uni.navigateTo).toHaveBeenCalledWith({ url: '/pages/collections/details?id=9&section=5' });
    expect(page.vm.readingSection).toBeUndefined();
    page.unmount();
  });

  it('reads in directory order, stops playback and keeps unconfirmed audio out of the word', async () => {
    const page = mountPage([
      section(7, '面线', [
        { id: 1, recording: { original_gloss: '甲录音', usage_dialect: { id: 51, name: '莆田城里' } } },
        { id: 2, needs_review: true, recording: { original_gloss: '待核的旧关联' } },
        { id: 3, recording: { original_gloss: '乙录音', usage_dialect: { id: 52, name: '仙游' } } },
      ]),
      section(5, '红团'),
    ]);
    await page.vm.readSection(7);
    expect(page.text()).toContain('第 1 / 2 个词');
    const recordings = page.findAll('.box-directory');
    expect(recordings).toHaveLength(2);
    expect(recordings[0].text()).toContain('莆田城里');
    expect(recordings[0].text()).toContain('甲录音');
    expect(recordings[1].text()).toContain('仙游');
    expect(recordings[1].text()).toContain('乙录音');
    expect(page.text()).not.toContain('待核的旧关联');
    await button(page, '上一个词').trigger('click');
    expect(stopPlayback).toHaveBeenCalled();
    expect(page.text()).toContain('第 2 / 2 个词');
    expect(page.text()).toContain('红团');
    expect(page.text()).toContain('暂未收录');
    await button(page, '下一个词').trigger('click');
    expect(page.text()).toContain('第 1 / 2 个词');
    await button(page, '返回目录').trigger('click');
    expect(button(page, '面线')).toBeDefined();
  });

  it('follows the same visible section on returning from details and releases a removed section', async () => {
    const one = section(17, '面线');
    const two = section(23, '红团');
    const page = mountPage([one, two]);
    await page.vm.readSection(17);
    await button(page, '下一个词').trigger('click');
    getCollection.mockResolvedValueOnce(box([two, one]));
    await page.vm.load();
    expect(page.text()).toContain('第 1 / 2 个词');
    expect(page.text()).toContain('红团');
    getCollection.mockResolvedValueOnce(box([one]));
    await page.vm.load();
    expect(button(page, '面线')).toBeDefined();
    expect(page.text()).not.toContain('红团');
    await page.vm.readSection(17);
    expect(button(page, '下一个词')).toBeUndefined();
    expect(page.text()).toContain('第 1 / 1 个词');
    getCollection.mockResolvedValueOnce(box([]));
    await page.vm.load();
    expect(button(page, '面线')).toBeUndefined();
  });
});
