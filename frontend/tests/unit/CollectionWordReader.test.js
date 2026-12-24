import { flushPromises, mount, shallowMount } from '@vue/test-utils';
import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';
import CollectionDetails from '@/components/details/CollectionDetailBody.vue';
import CollectionRecordingCard from '@/components/collections/CollectionRecordingCard.vue';
import CollectionBoxCard from '@/components/collections/CollectionBoxCard.vue';
import CollectionBoxView from '@/components/collections/CollectionBoxView.vue';
import CollectionConceptPanel from '@/components/collections/CollectionConceptPanel.vue';
import CollectionHeaderCard from '@/components/collections/CollectionHeaderCard.vue';
import { publicationLabel } from '@/components/collections/publication';
import { getCollection } from '@/services/collections';
import { getLexiconTopic, listExpressions } from '@/services/lexicon';
import { layoutState } from '@/services/layoutState';

vi.mock('@/services/collections', async (importOriginal) => ({
  ...await importOriginal(), getCollection: vi.fn(),
}));
vi.mock('@/services/lexicon', async (importOriginal) => ({
  ...await importOriginal(), getLexiconTopic: vi.fn(), listExpressions: vi.fn(),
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
  id: 9, title: '菜单', is_public: true, sections, pending: [], entry_count: sections.length,
});

function mountPage(sections) {
  return mount(CollectionDetails, {
    data: () => ({ box: box(sections), loading: false, id: 9 }),
    global: {
      stubs: {
        PageShell: { template: '<main><slot /></main>' },
        BaseField: true,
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
const button = (page, label) => page.findAll('button, [role="button"]').find(
  (el) => el.text() === label || el.attributes('aria-label') === label,
);

describe('逐词阅读', () => {
  beforeEach(() => { vi.clearAllMocks(); });

  it('opens the selected word on its own reading route', async () => {
    globalThis.uni = { navigateTo: vi.fn() };
    const page = mountPage([section(7, '面线'), section(5, '红团')]);
    await button(page, '红团').trigger('click');
    expect(uni.navigateTo).toHaveBeenCalledWith({ url: '/pages/collections/details?id=9&section=5' });
    expect(page.vm.readingSection).toBeUndefined();
    expect(uni.navigateTo).toHaveBeenCalledTimes(1);
    await page.findAll('.box-section-panel')[1].get('.directory-row__word').trigger('click');
    expect(uni.navigateTo).toHaveBeenCalledTimes(2);
    page.unmount();
  });

  it('switches directly to another word without returning to the directory', async () => {
    globalThis.uni = { navigateTo: vi.fn() };
    const page = mountPage([section(7, '面线'), section(3, '春卷'), section(5, '红团')]);
    await page.vm.readSection(7);
    await button(page, '红团').trigger('click');
    expect(page.vm.readingSection.id).toBe(5);
    expect(button(page, '红团').attributes('aria-pressed')).toBe('true');
    expect(uni.navigateTo).not.toHaveBeenCalled();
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
    await page.get('[aria-label="返回目录"]').trigger('click');
    expect(button(page, '面线')).toBeDefined();
  });

  it('uses only confirmed recordings from this section and preserves the real reading target', async () => {
    globalThis.uni = { navigateTo: vi.fn() };
    const dialect = { id: 51, name: '城里' };
    const row = section(7, '行', [
      { id: 1, recording: { id: 31, pronunciation_id: 21, usage_dialect: dialect } },
      {
        id: 2,
        needs_review: true,
        recording: { id: 32, pronunciation_id: 21, usage_dialect: dialect },
      },
    ]);
    row.entry.pronunciation_variants = [{ id: 21, romanization: 'gia2', dialect }];
    row.entry.public_recordings = [{ id: 33, pronunciation_id: 21, usage_dialect: dialect }];
    const page = mountPage([row]);
    await page.vm.readSection(7);
    const card = page.findComponent({ name: 'CompactReadings' });
    expect(card.vm.groups[0].lead.matchedRecordings.map((voice) => voice.id)).toEqual([31]);
    await button(page, '打开词条').trigger('click');
    expect(uni.navigateTo).toHaveBeenCalledWith({ url: '/pages/entries/details?id=17&reading=21' });
    page.unmount();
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

describe('集盒内资料的发布状态', () => {
  beforeEach(() => { vi.clearAllMocks(); });

  it.each([
    ['private', '私有'], ['pending', '待审'], ['rejected', '已退回'], ['withdrawn', '已撤回'],
  ])('shows %s once and keeps restricted clips out of URL playback', (state, label) => {
    const recording = {
      id: 1,
      media_id: 2,
      status: 'draft',
      publication_state: state,
      visibility: true,
      audio_url: 'https://example.test/ignored',
      entry_links: [],
    };
    const card = mount(CollectionRecordingCard, {
      props: { item: { recording } }, global: { stubs: { BaseButton: true, AvatarFrame: true } },
    });
    expect(card.get('.box-publication').text()).toBe(label);
    expect(card.text().match(/私有|待审|已退回|已撤回|已公开|未公开/gu)).toEqual([label]);
    expect(card.vm.recording).toMatchObject({ media_id: 2, visibility: false, audio_url: '' });
    expect(recording.visibility).toBe(true);
    card.unmount();
  });

  it('does not offer an unauthenticated fallback for private recordings without managed audio', () => {
    const item = { id: 1, publication_state: 'private', audio_url: 'https://example.test/ignored' };
    const card = mount(CollectionRecordingCard, {
      props: { item }, global: { stubs: { BaseButton: true, AvatarFrame: true } },
    });
    expect(card.text()).toContain('暂无可播放的录音');
    expect(card.vm.recording.audio_url).toBe('');
    card.unmount();
  });

  it('uses legacy status only when the server omits publication state', () => {
    const draft = { visibility: false, status: 'draft' };
    expect(publicationLabel({ recording: { ...draft, media_id: 2 } })).toBe('待审');
    expect(publicationLabel({ entry: draft })).toBe('私有');
    expect(publicationLabel({ ...draft, status: 'withdrawn' })).toBe('已撤回');
    expect(publicationLabel({ ...draft, status: 'rejected' })).toBe('已退回');
    expect(publicationLabel({ ...draft, publication_state: 'public' })).toBe('');
  });

  it('marks each private item once for a read-only viewer and shares only the public box', async () => {
    const voice = {
      id: 21, publication_state: 'private', visibility: true, original_gloss: '受限音频',
    };
    const row = section(7, '受限词', [
      { id: 10, recording: voice },
      {
        id: 11,
        recording: {
          id: 22, publication_state: 'public', visibility: true, original_gloss: '普通音频',
        },
      },
    ]);
    row.entry.publication_state = 'private';
    const page = mountPage([row, section(8, '普通词')]);
    expect(page.findAll('.box-publication')).toHaveLength(1);
    expect(page.get('.directory-row__open').attributes('aria-label')).toBe('受限词，私有');
    expect(button(page, '整理目录')).toBeUndefined();
    expect(button(page, '编辑盒签')).toBeUndefined();
    await page.vm.readSection(7);
    expect(page.get('.box-reader').findAll('.box-publication')).toHaveLength(1);
    const cards = page.findAll('.collection-recording');
    expect(cards[0].text()).toContain('私有');
    expect(cards[1].text()).not.toContain('私有');
    expect(page.vm.readingEntry.public_recordings.map((clip) => clip.id)).toEqual([22]);
    expect(voice.visibility).toBe(true);
    expect(page.vm.shareMessage).toMatchObject({
      path: '/pages/collections/details?id=9', query: 'id=9',
    });
    const appMessage = CollectionDetails.methods.shareAppMessage.call(page.vm);
    const timeline = CollectionDetails.methods.shareTimeline.call(page.vm);
    expect(JSON.stringify([appMessage, timeline])).not.toMatch(/受限|section=|recording=/u);
    await page.vm.readSection(8);
    expect(page.get('.box-reader').find('.box-publication').exists()).toBe(false);
    await page.setData({ box: { ...page.vm.box, is_public: false } });
    expect(page.vm.shareMessage).toBeNull();
    expect(CollectionDetails.methods.shareAppMessage.call(page.vm).path).toBe('/pages/index');
    page.unmount();
  });

  it('keeps the owner controls, marks original private records, candidates and pending clips', async () => {
    const row = section(7, '待归类词', [
      { id: 8, recording: { id: 24, visibility: false, original_gloss: '原录音' } },
    ]);
    row.entry.visibility = false;
    const pending = [{
      id: 9,
      recording: {
        id: 26,
        publication_state: 'withdrawn',
        original_gloss: '待归类录音',
        entry_links: [{ id: 1, publication_state: 'private', entry: { id: 3, display_writing: '目标词' } }],
      },
    }];
    const page = mountPage([row]);
    await page.setData({
      box: { ...box([row]), editable: true, pending },
      organizing: true,
      expanded: { 7: true },
      pendingOpen: true,
      pickingSection: row,
      candidates: [{ id: 4, publication_state: 'pending', display_writing: '候选词' }],
      recordings: [{
        id: 25, visibility: false, publication_state: 'rejected', original_gloss: '候选录音',
      }],
    });
    expect(button(page, '移出词条')).toBeDefined();
    expect(button(page, '移出录音')).toBeDefined();
    expect(page.get('.directory-row__open').attributes('aria-label')).toBe('待归类词，私有');
    const cards = page.findAll('.collection-recording');
    expect(cards).toHaveLength(3);
    expect(cards.map((card) => card.get('.box-publication').text())).toEqual(['私有', '已退回', '已撤回']);
    expect(button(page, '归入：目标词，私有')).toBeDefined();
    expect(page.text()).toContain('待审');
    await page.setData({ pendingRoute: true, organizing: false });
    expect(page.findAll('.box-publication')).toHaveLength(1);
    expect(page.text()).toContain('待归类录音');
    expect(page.text()).not.toContain('候选录音');
    await page.setData({
      box: {
        ...page.vm.box,
        is_public: false,
        pending: [{ id: 10, recording: { id: 27, visibility: true } }],
      },
    });
    expect(page.get('.box-publication').text()).toBe('私有');
    page.unmount();
  });

  it('restores the picker after editing but requests fresh authorized results', async () => {
    const row = section(7, '可见词');
    const page = mountPage([row]);
    await page.setData({
      box: { ...box([row]), editable: true },
      organizing: true,
      pickingSection: row,
      entrySearched: true,
      keyword: '可见',
      candidates: [{ id: 5, summary: '旧词' }],
      recordings: [{ id: 8, original_gloss: '旧录音' }],
    });
    const find = vi.spyOn(page.vm, 'findEntries').mockResolvedValue();
    const pick = vi.spyOn(page.vm, 'chooseRecordings').mockResolvedValue();
    getCollection.mockResolvedValueOnce({ ...box([row]), editable: true });
    await page.vm.mutate(vi.fn());
    expect(page.vm.keyword).toBe('可见');
    expect(page.vm.candidates).toEqual([]);
    expect(page.vm.recordings).toEqual([]);
    expect(find).toHaveBeenCalledTimes(1);
    expect(pick).toHaveBeenCalledWith(row);
    getCollection.mockResolvedValueOnce(box([row]));
    await page.vm.load();
    expect(page.vm.keyword).toBe('');
    expect(page.vm.pickingSection).toBeNull();
    expect(find).toHaveBeenCalledTimes(1);
    expect(pick).toHaveBeenCalledTimes(1);
    page.unmount();
  });

  it('does not restore privileged rows from an earlier request after the viewer changes', async () => {
    const page = mountPage([]);
    let finish;
    getCollection.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    getCollection.mockResolvedValueOnce(box([section(8, '普通词')]));
    const old = page.vm.load();
    await page.vm.load();
    finish({ ...box([{ ...section(7, '受限词'), publication_state: 'private' }]), editable: true });
    await old;
    expect(page.text()).toContain('普通词');
    expect(page.text()).not.toContain('受限词');
    expect(page.text()).not.toContain('私有');
    expect(button(page, '整理目录')).toBeUndefined();
    page.unmount();
  });

  it('clears the previous recording, form and private picks even if the refresh fails', async () => {
    const clip = { id: 99, original_gloss: '受限音频', visibility: true };
    const row = section(7, '受限词', [{ id: 3, publication_state: 'private', recording: clip }]);
    const page = mountPage([row]);
    await page.setData({
      readingSectionId: 7,
      form: { title: '上个用户的标题' },
      candidates: [row.entry],
      recordings: [clip],
      pickingSection: row,
    });
    const player = page.getComponent(CollectionRecordingCard);
    expect(player.vm.recording.visibility).toBe(false);
    expect(clip.visibility).toBe(true);
    getCollection.mockRejectedValueOnce(new Error('denied'));
    await page.vm.load();
    expect(stopPlayback).toHaveBeenCalled();
    expect(page.vm.box).toBeNull();
    expect(page.vm.shareMessage).toBeNull();
    expect(page.vm.form).toEqual({});
    expect(page.vm.pickingSection).toBeNull();
    expect(page.vm.candidates).toEqual([]);
    expect(page.vm.recordings).toEqual([]);
    expect(page.text()).not.toContain('受限');
    page.unmount();
  });

  it('shows coverage slots only for valid concept counts', async () => {
    const sampleBox = { title: '示例集盒', recorded_concept_count: 4, concept_count: 6 };
    const card = mount(CollectionBoxCard, { props: { box: sampleBox } });
    expect(card.findAll('.case__slot')).toHaveLength(6);
    expect(card.findAll('.case__slot--covered')).toHaveLength(4);
    expect(card.text()).toContain('有录音 4/6');
    await card.setProps({ box: { ...sampleBox, recorded_concept_count: 0 } });
    expect(card.findAll('.case__slot--covered')).toHaveLength(0);
    expect(card.text()).toContain('有录音 0/6');
    await card.setProps({ box: { ...sampleBox, concept_count: undefined } });
    expect(card.findAll('.case__slot')).toHaveLength(0);
    await card.setProps({ box: { ...sampleBox, recorded_concept_count: 7 } });
    expect(card.findAll('.case__slot')).toHaveLength(0);
    card.unmount();
  });

  it('only marks a box itself when it is explicitly private', async () => {
    const card = mount(CollectionBoxCard, { props: { box: { title: '示例集盒' } } });
    expect(card.text()).not.toContain('私有');
    await card.setProps({ box: { title: '示例集盒', is_public: false } });
    expect(card.text()).toContain('私有');
    expect(card.get('.case__line').attributes('aria-label')).toContain('私有');
    await card.setProps({ box: { title: '示例集盒', is_public: true } });
    expect(card.text()).not.toContain('私有');
    card.unmount();
  });

  it('applies traditional tone classes and decorative icons without changing labels', async () => {
    const iconStub = { props: ['name', 'ariaHidden'], template: '<i class="t-icon-stub" :data-name="name" :aria-hidden="String(ariaHidden)" />' };
    const card = mount(CollectionBoxCard, {
      props: {
        box: {
          slug: 'official-sky',
          title: '天文',
          concept_count: 5,
          recorded_concept_count: 2,
        },
      },
      global: { stubs: { TIcon: iconStub } },
    });
    expect(card.classes()).toContain('case--themed');
    expect(card.classes()).toContain('case--tone-sky');
    expect(card.get('.case__line').attributes('aria-label')).toBe('天文，5 个概念，有录音 2/5');
    expect(card.get('.t-icon-stub').attributes('data-name')).toBe('cloudy-sunny');
    expect(card.get('.t-icon-stub').attributes('aria-hidden')).toBe('true');
    expect(card.findAll('.case__slot')).toHaveLength(5);
    expect(card.findAll('.case__slot--covered')).toHaveLength(2);

    await card.setProps({ box: { title: '天文私集', is_public: false } });
    expect(card.classes()).not.toContain('case--themed');
    expect(card.get('.t-icon-stub').attributes('data-name')).toBe('folder');
    card.unmount();
  });

  it('themes official header cards and keeps custom header cards neutral', () => {
    const iconStub = { props: ['name', 'ariaHidden'], template: '<i class="t-icon-stub" :data-name="name" :aria-hidden="String(ariaHidden)" />' };
    const official = mount(CollectionHeaderCard, {
      props: {
        title: '亲属称谓',
        slug: 'hinghwa-kinship',
        presentation: { kind: 'kinship' },
        official: true,
        recorded: 2,
        total: 5,
      },
      global: { stubs: { TIcon: iconStub } },
    });
    expect(official.classes()).toContain('box-cover-card--themed');
    expect(official.classes()).toContain('box-cover-card--tone-kin');
    expect(official.text()).toContain('有录音 2/5');
    expect(official.get('.t-icon-stub').attributes('data-name')).toBe('usergroup');
    expect(official.get('.t-icon-stub').attributes('aria-hidden')).toBe('true');
    official.unmount();

    const custom = mount(CollectionHeaderCard, {
      props: {
        title: '天文笔记',
        official: false,
        restricted: true,
      },
      global: { stubs: { TIcon: iconStub } },
    });
    expect(custom.classes()).not.toContain('box-cover-card--themed');
    expect(custom.get('.t-icon-stub').attributes('data-name')).toBe('folder');
    custom.unmount();
  });
});

it('forwards slug, preset, and presentation from CollectionBoxView to CollectionHeaderCard', async () => {
  const topic = {
    id: 21,
    slug: 'official-food',
    title: '饮食',
    concept_count: 3,
    recorded_concept_count: 1,
    presentation: { kind: 'kinship', dialect: 'sample' },
  };
  getLexiconTopic.mockResolvedValueOnce({ topic, results: [], next: null });
  const view = shallowMount(CollectionBoxView, {
    props: { topicId: 21, preset: 'kinship', dialect: 'all' },
    global: { renderStubDefaultSlot: true },
  });
  await flushPromises();
  const header = view.getComponent(CollectionHeaderCard);
  expect(header.props('slug')).toBe('official-food');
  expect(header.props('preset')).toBe('kinship');
  expect(header.props('presentation')).toEqual({ kind: 'kinship', dialect: 'sample' });
  view.unmount();
});

it('ignores an outstanding restoration page after the topic dialect changes', async () => {
  const previous = { width: layoutState.width, isSplitView: layoutState.isSplitView };
  Object.assign(layoutState, { width: 840, isSplitView: true });
  const initial = { id: 1, code: 'initial', label: '甲区首页' };
  const saved = { id: 2, code: 'saved', label: '甲区原选' };
  const local = { id: 3, code: 'local', label: '乙区首页' };
  const topic = { id: 17, title: '示例集盒' };
  let finish;
  const oldPage = new Promise((resolve) => { finish = resolve; });
  getLexiconTopic.mockImplementation((id, page, query, dialect) => {
    if (dialect === '乙区') return Promise.resolve({ topic, results: [local], next: null });
    if (page === 2) return oldPage;
    return Promise.resolve({ topic, results: [initial], next: 2 });
  });
  listExpressions.mockResolvedValue({ results: [] });
  const view = shallowMount(CollectionBoxView, {
    props: {
      topicId: 17, mode: 'list', dialect: '甲区', initialConcept: saved.code,
    },
    global: { renderStubDefaultSlot: true },
  });
  try {
    await vi.waitFor(() => expect(getLexiconTopic).toHaveBeenCalledWith(17, 2, '', '甲区'));
    expect(view.vm.current).toBeNull();
    await view.setProps({ dialect: '乙区' });
    await flushPromises();
    expect(view.vm.current).toEqual(local);
    finish({ topic, results: [saved], next: null });
    await flushPromises();
    expect(view.vm.visibleConcepts).toEqual([local]);
    expect(view.vm.current).toEqual(local);
    expect(listExpressions).not.toHaveBeenCalledWith(saved.id, 1);
  } finally {
    finish({ topic, results: [saved], next: null });
    view.unmount();
    Object.assign(layoutState, previous);
  }
});

describe('风物图文词卡集成', () => {
  const sampleMedia = {
    url: 'https://media.example.test/files/assets/33333333-3333-3333-3333-333333333333/',
    thumb_url: 'https://media.example.test/files/assets/33333333-3333-3333-3333-333333333333/?variant=thumb',
    alt: '红团礼饼',
    credit: '乡土摄',
    license: 'cc-by-4.0',
    license_label: 'CC BY 4.0',
    license_note: '',
  };

  it('shows thumbnail in CollectionBoxCard without altering aria-label or triggering open', async () => {
    const card = mount(CollectionBoxCard, {
      props: {
        box: {
          title: '年节食俗',
          concept_count: 4,
          recorded_concept_count: 2,
          media: sampleMedia,
        },
      },
      global: {
        stubs: {
          CulturalMediaFigure: {
            props: ['media', 'variant'],
            template: '<div class="media-stub" :data-variant="variant" @click.stop>{{ media.alt }}</div>',
          },
        },
      },
    });
    expect(card.get('.case__line').attributes('aria-label')).toBe('年节食俗，4 个概念，有录音 2/4');
    const thumb = card.get('.media-stub');
    expect(thumb.attributes('data-variant')).toBe('thumb');
    await thumb.trigger('click');
    expect(card.emitted('open')).toBeUndefined();
    card.unmount();
  });

  it('renders CulturalMediaFigure above CompactReadings in CollectionConceptPanel only when media exists', async () => {
    const panel = mount(CollectionConceptPanel, {
      props: {
        concept: { id: 1, code: 'hongtuan', label: '红团' },
        state: { loading: false, error: false },
        sounds: [{
          key: 's1', headword: '红团', readings: [], recordings: [],
        }],
      },
      global: {
        stubs: {
          CompactReadings: { template: '<div class="readings-stub" />' },
          CulturalMediaFigure: {
            props: ['media', 'variant'],
            template: '<div class="media-stub" :data-variant="variant">{{ media.alt }}</div>',
          },
        },
      },
    });
    expect(panel.find('.media-stub').exists()).toBe(false);
    await panel.setProps({
      concept: {
        id: 1, code: 'hongtuan', label: '红团', media: sampleMedia,
      },
    });
    expect(panel.get('.media-stub').attributes('data-variant')).toBe('inline');
    expect(panel.find('.readings-stub').exists()).toBe(true);
    panel.unmount();
  });

  it('passes topic media to CollectionHeaderCard and concept media to rows in CollectionBoxView', async () => {
    getLexiconTopic.mockResolvedValueOnce({
      topic: { id: 21, title: '传统食俗', media: sampleMedia },
      results: [{
        id: 5, code: 'hongtuan', label: '红团', media: sampleMedia,
      }],
      next: null,
    });
    const view = mount(CollectionBoxView, {
      props: { topicId: 21, mode: 'list' },
      global: {
        stubs: {
          BaseButton: true,
          BaseField: true,
          BaseLoading: true,
          EmptyState: true,
          CulturalMediaFigure: {
            props: ['media', 'variant'],
            template: '<div class="media-stub" :data-variant="variant">{{ media.alt }}</div>',
          },
        },
      },
    });
    await flushPromises();
    const stubs = view.findAll('.media-stub');
    expect(stubs.map((node) => node.attributes('data-variant'))).toEqual(['banner', 'thumb']);
    view.unmount();
  });
});
