import { flushPromises, mount } from '@vue/test-utils';
import {
  describe, expect, it, vi,
} from 'vitest';

vi.mock('station-materials.json', () => import('../fixtures/stationExample'));


vi.mock('@/services/entryRecording', () => ({
  bookmarkEntry: vi.fn(),
  createUsageAttestation: vi.fn(),
  entryTitle: vi.fn((entry) => entry?.display_writing || entry?.summary || '待整理词条'),
  getEntry: vi.fn(),
  listRecordings: vi.fn(),
  pageResults: vi.fn((response) => response?.results || response || []),
  unbookmarkEntry: vi.fn(),
}));

vi.mock('@/services/authGuard', () => ({
  peekResumedTask: vi.fn(() => null),
  requireAuth: vi.fn(() => true),
}));
vi.mock('@/services/feedback', () => ({ notifySuccess: vi.fn(), notify: vi.fn() }));
vi.mock('@/services/navigation', async (importOriginal) => ({
  ...await importOriginal(),
  goEntryDetail: vi.fn(),
  goRecordingDetail: vi.fn(),
  goRecordingDrafts: vi.fn(),
  goBack: vi.fn(),
  goRecord: vi.fn(),
}));
vi.mock('@/services/capabilities', () => ({
  CAPABILITIES: { USAGE_ATTESTATION: 'usage_attestation' },
  ensureCapability: vi.fn(() => true),
  stationActionEnabled: vi.fn(() => true),
  observeStationActions: vi.fn(() => () => {}),
  refreshStationActionOnDenial: vi.fn(() => false),
}));
vi.mock('@/services/productAnalytics', () => ({
  PRODUCT_EVENTS: { EVIDENCE_SUBMIT: 'evidence_submit' },
  trackProductEvent: vi.fn(),
}));

const { bookmarkEntry, getEntry, listRecordings } = await import('@/services/entryRecording');
const { requireAuth } = await import('@/services/authGuard');
const { goRecord } = await import('@/services/navigation');

const EntryDetails = (await import('@/components/details/EntryDetailBody.vue')).default;
const EntryLexicon = (await import('@/components/lexicon/EntryLexicon.vue')).default;
const ReadingDoubt = (await import('@/components/lexicon/ReadingDoubt.vue')).default;

const entry = {
  id: 21,
  display_writing: '行',
  summary: '走；步行',
  usage_dialect: { id: 3, name: '莆仙方言' },
  status: 'reviewed',
  identity_note: '本条只收录步行义。',
  recording_count: 1,
  attestation_count: 7,
  evidence_count: 4,
  needs_audio: false,
  is_bookmarked: false,
  senses: [{
    id: 1,
    sense_number: 1,
    gloss: '走路',
    examples: [{ content: '本义项的原文例句', explain: '本义项的原文解释', type: '例' }],
    concepts: [],
  }],
  writings: [{ id: 2, writing: { text: '行', form_type: 'orthographic' } }],
  pronunciation_variants: [{
    id: 3,
    dialect: { id: 3, name: '莆仙方言' },
    surface_romanization: 'giang',
    ipa: 'kiaŋ',
  }],
};

function setLocalAccent(dialect) {
  const stored = { id: 4, token: 'test' };
  vi.stubGlobal('uni', { ...globalThis.uni, getStorageSync: (key) => stored[key] });
  vi.stubGlobal('getApp', () => ({ globalData: { userInfo: { id: 4, primary_dialect: dialect } } }));
}

function mountPage() {
  return mount(EntryDetails, {
    global: {
      stubs: {
        PageShell: { template: '<main><slot /></main>' },
        BaseButton: {
          props: ['text'],
          emits: ['click'],
          template: '<button @click="$emit(\'click\')">{{ text }}<slot /></button>',
        },
        BaseLoading: true,
        DiscussionThread: true,
        EmptyState: true,
        DialectLabel: {
          props: ['dialect'],
          template: '<span>{{ dialect && dialect.name }}</span>',
        },
        EntryRecordingCard: {
          name: 'EntryRecordingCard', template: '<div />', methods: { stopPlayback: vi.fn() },
        },
      },
    },
    data: () => ({
      loading: false,
      errorMessage: '',
      entry,
      recordingPage: 1,
      recordings: [{ id: 11, usage_dialect: entry.usage_dialect }],
    }),
  });
}

describe('entry detail information hierarchy', () => {
  it('keeps meanings independent of sound, with scoped claims, examples and explicit bindings', async () => {
    const wrapper = mountPage();
    const variants = [31, 32].map((id) => ({
      id, dialect: { id, name: '地方' + id }, status: 'reviewed', base_romanization: 'a' + id,
    }));
    await wrapper.setData({
      entry: {
        ...entry, visibility: true, pronunciation_variants: variants,
        senses: [
          {
            id: 70, sense_number: 1, gloss: '通用', status: 'reviewed', bound_pronunciation_id: null,
            public_example_recording_ids: [88],
            evidence_summary: {
              supports: [{ id: 41, citation: '示例资料', source_type: 'book', original_text: '原话甲' }],
              disputes: [{ id: 42, source_type: 'oral', original_text: '原话乙' }],
            },
          },
          { id: 71, sense_number: 2, gloss: '限定', status: 'reviewed', bound_pronunciation_id: 32 },
        ],
      },
    });
    const common = () => wrapper.get('#entry-sense-70');
    expect(common().find('.sense-row__binding').exists()).toBe(false);
    expect(common().findComponent(ReadingDoubt).exists()).toBe(false);
    expect(common().getComponent({ name: 'InlinePhonetic' }).props('recordingId')).toBe(88);
    expect(common().text()).not.toContain('原话');
    expect(common().text()).toContain('1 处依据 · 1 条差异');
    await common().get('.proof__toggle').trigger('click');
    expect(common().text()).toContain('示例资料');
    expect(common().text()).toContain('原话甲');
    expect(common().get('.proof__differences').text()).toContain('原话乙');
    expect(wrapper.get('#entry-sense-71').text()).not.toContain('原话');
    await common().get('.sense-row__choice').trigger('click');
    await wrapper.get('.sense-row__binding').trigger('click');
    expect(wrapper.vm.activeReadingGroup.variant.id).toBe(32);
    expect(common().text()).toContain('原话甲');
    expect(wrapper.vm.shareMessage.query).toBe('id=21&sense=70');
    expect(wrapper.findAll('.sense-row')).toHaveLength(2);
    await wrapper.get('#entry-sense-71 .sense-row__choice').trigger('click');
    expect(wrapper.vm.shareMessage.query).toBe('id=21&reading=32&sense=71');
    wrapper.vm.onEntryScroll({ scrollTop: 121 });
    await wrapper.vm.$nextTick();
    expect(wrapper.get('.stage__mini').text()).toContain('行');
    await wrapper.get('[data-sheet="regions"]').trigger('click');
    expect(wrapper.find('.stage__mini').exists()).toBe(false);
    expect(wrapper.get('.region-summary').text()).toContain('地方32');
    expect(wrapper.vm.comparisonTabs.map((tab) => tab.value.variant.id)).toEqual([32]);
    await wrapper.get('[data-sheet="senses"]').trigger('click');
    await wrapper.get('#entry-sense-71 .sense-row__choice').trigger('click');
    await wrapper.get('[data-sheet="regions"]').trigger('click');
    expect(wrapper.get('.region-summary [role="tablist"]').attributes('aria-label')).toBe('各地读音');
    await wrapper.get('[data-sheet="senses"]').trigger('click');
    expect(common().text()).toContain('原话甲');
    wrapper.unmount();
  });

  it('preserves unassigned readings and compares only explicit links for a bound sense', async () => {
    const wrapper = mountPage();
    const variants = [31, 32, 33].map((id) => ({
      id,
      status: 'reviewed',
      dialect: { id, name: `地方${id}` },
      base_romanization: `a${id}`,
    }));
    const senses = [null, 31, 32, 33].map((binding, index) => ({
      id: 70 + index,
      sense_number: index + 1,
      gloss: `例义${index}`,
      status: 'reviewed',
      bound_pronunciation_id: binding,
      concepts: [{ id: [7, 8, 8, 9][index], relation_type: 'exact' }],
    }));
    await wrapper.setData({
      entry: {
        ...entry,
        visibility: true,
        pronunciation_variants: variants,
        senses,
      },
      anchorSenseId: 70,
    });
    await wrapper.get('[data-sheet="regions"]').trigger('click');
    const tabs = () => wrapper.vm.comparisonTabs.map((tab) => tab.value.variant.id);
    const mapped = () => wrapper.vm.entryFamily.members.map((member) => member.variant.id);
    expect(tabs()).toEqual([31, 32, 33]);
    expect(mapped()).toEqual(tabs());
    expect(wrapper.get('.region-summary').text()).not.toContain('暂无读音资料');
    expect(wrapper.text()).toContain('尚未区分此义的读法');
    expect(wrapper.vm.entryFamily.members.every((member) => (
      member.senses.every((sense) => sense.id !== 70)
    ))).toBe(true);
    await wrapper.setData({ anchorSenseId: 71 });
    expect(tabs()).toEqual([31, 32]);
    expect(wrapper.text()).not.toContain('尚未区分此义的读法');
    expect(mapped()).toEqual(tabs());
    await wrapper.setData({ anchorSenseId: 73 });
    expect(tabs()).toEqual([33]);
    expect(mapped()).toEqual(tabs());
    wrapper.unmount();
  });

  it('keeps the regions sheet useful with one or no documented readings', async () => {
    const wrapper = mountPage();
    await wrapper.setData({ sheet: 'regions', recordings: [] });
    expect(wrapper.get('.region-summary').text()).toContain('giang');
    await wrapper.setData({ entry: { ...entry, pronunciation_variants: [] } });
    expect(wrapper.get('.region-summary').text()).toContain('暂无读音资料');
    wrapper.unmount();
  });

  it('names the documented accent and keeps its sound available when local data is missing', async () => {
    const city = { id: 21, name: '城里', qualified_code: '闽.莆仙.莆田.城里' };
    const local = { id: 22, name: '枫亭', qualified_code: '闽.莆仙.仙游.枫亭' };
    setLocalAccent(local);
    const wrapper = mountPage();
    try {
      await wrapper.setData({
        entry: {
          ...entry,
          usage_dialect: city,
          pronunciation_variants: [{
            id: 19, dialect: city, status: 'reviewed', plan_version: 'v1', plan_romanization: 'gia1',
          }],
        },
        recordings: [{ id: 12, usage_dialect: city, pronunciation_id: 19 }],
      });
      expect(wrapper.get('.entry-hero').text()).toContain('下路 · 枫亭暂无读音资料');
      expect(wrapper.get('.entry-hero').text()).toContain('这里显示洋面 · 城里的读法');
      expect(wrapper.vm.displayedRecordings).toEqual([]);
      expect(wrapper.findAllComponents({ name: 'EntryRecordingCard' })).toHaveLength(0);
      const group = wrapper.get('.phonetic-group');
      expect(group.getComponent({ name: 'InlinePhonetic' }).props('recordingId')).toBe(12);
      expect(group.text()).toContain('gia1');
      expect(group.text()).toContain('洋面 · 城里');
    } finally {
      wrapper.unmount();
      vi.unstubAllGlobals();
    }
  });

  it('looks up preferred recordings beyond the ordinary page and deduplicates the lists', async () => {
    const city = { id: 21, name: '城里', qualified_code: '闽.莆仙.莆田.城里' };
    const local = { id: 22, name: '枫亭', qualified_code: '闽.莆仙.仙游.枫亭' };
    setLocalAccent(local);
    const wrapper = mountPage();
    try {
      listRecordings.mockResolvedValueOnce({
        results: [
          { id: 15, usage_dialect: local, pronunciation_id: 19 },
          { id: 16, usage_dialect: local, pronunciation_id: 19 },
        ],
      });
      await wrapper.setData({
        id: 21,
        entry: {
          ...entry,
          usage_dialect: city,
          pronunciation_variants: [{
            id: 19, dialect: local, ipa: 'gia13', status: 'reviewed',
          }],
        },
        hasMoreRecordings: true,
        recordings: [
          { id: 12, usage_dialect: city }, { id: 15, usage_dialect: local, pronunciation_id: 19 },
        ],
      });
      await flushPromises();
      expect(listRecordings).toHaveBeenLastCalledWith({
        entry_id: 21, dialect_id: 22, dialect_scope: 'subtree', page: 1, page_size: 50,
      });
      expect(wrapper.vm.candidateRecordings.map(({ id }) => id)).toEqual([12, 15, 16]);
      expect(wrapper.vm.displayedRecordings.map(({ id }) => id)).toEqual([15, 16]);
    } finally {
      wrapper.unmount();
      vi.unstubAllGlobals();
    }
  });

  it('keeps a shared sense and reading together and folds repeated evidence into the entry', async () => {
    const wrapper = mountPage();
    const book = { title: '示例词典', locator: '第245页' };
    const source = { id: 6144, source: { id: 1, title: book.title }, locator: book.locator };
    const senses = ['月亮', '月份', '另义'].map((term, i) => ({
      id: 70 + i,
      status: 'reviewed',
      sense_number: i + 1,
      pronunciation_id: i === 1 ? 91 : 90,
      gloss: `${term}。`,
      concepts: [{
        id: i + 1,
        label: term,
        relation_type: 'exact',
        note: i === 2 ? '限某地使用' : '示例词典 · 第 245 页',
      }],
    }));
    const variants = ['闽.莆仙.莆田.城里', '闽.莆仙.仙游.城关'].map((code, i) => ({
      id: 90 + i,
      dialect: { id: 30 + i, qualified_code: code },
      plan_version: 'v1',
      plan_romanization: i ? 'guoi2' : 'ga2',
      status: 'reviewed',
    }));
    const item = {
      ...entry,
      display_writing: '月',
      summary: '月亮。',
      visibility: true,
      senses,
      book_sources: [book],
      pronunciation_variants: variants,
      evidence_count: 0,
    };
    getEntry.mockResolvedValueOnce(item);
    listRecordings.mockResolvedValueOnce({ results: [] });
    await wrapper.setData({ id: item.id, selectedReading: 91, anchorSenseId: 71 });
    await wrapper.vm.load();
    await wrapper.setData({
      readerSenses: {
        70: { sources: [{ ...source, source_sense_number: 1 }] },
        71: { sources: [{ ...source, source_sense_number: 2 }] },
        72: { sources: [{ ...source, source_sense_number: 3 }] },
      },
    });
    expect(wrapper.vm.senseAnchor).toBe('');
    const selectedReading = wrapper.get('.phonetic-group');
    expect(selectedReading.text()).not.toContain('月份');
    expect(wrapper.get('#entry-sense-71').text()).toContain('月份');
    expect(selectedReading.text()).toContain('guoi2');
    expect(wrapper.text()).not.toContain('大词典');
    expect(wrapper.findAll('.citation')).toHaveLength(0);
    await wrapper.get('.entry-hero__source-toggle').trigger('click');
    expect(wrapper.findAll('.citation')).toHaveLength(1);
    expect(wrapper.get('.citation').text()).toContain('第 245 页');
    expect(wrapper.get('.citation').text()).not.toContain('义');
    expect(wrapper.vm.shareMessage.query).toBe('id=21&reading=91&sense=71&basis=1');
    expect(wrapper.vm.shareMessage.title).toContain('月份');
    await wrapper.setData({
      readerSenses: {
        70: { sources: [source] }, 71: { sources: [] }, 72: { sources: [source] },
      },
    });
    expect(wrapper.get('.citation').text()).toContain('第 1、3 义');
    expect(selectedReading.isVisible()).toBe(true);
    expect(wrapper.findAll('.phonetic-group')).toHaveLength(1);
    expect(wrapper.vm.comparisonTabs.map((tab) => tab.value.variant.id)).toEqual([91]);
    await wrapper.get('#entry-sense-71 .sense-row__choice').trigger('click');
    await wrapper.get('[data-sheet="regions"]').trigger('click');
    await wrapper.get('[role=tablist] [aria-selected=false]').trigger('click');
    await wrapper.get('[data-sheet="senses"]').trigger('click');
    expect(wrapper.get('.phonetic-group').text()).toContain('ga2');
    expect(wrapper.get('.phonetic-group').text()).not.toContain('月份');
    expect(wrapper.text()).toContain('限某地使用');
    expect(wrapper.vm.shareMessage.query).toBe('id=21&reading=90&basis=1');
    wrapper.unmount();
  });

  it('shows an unassigned sense on its reading tabs and shares the sense without a reading', async () => {
    const wrapper = mountPage();
    const [original] = entry.pronunciation_variants;
    const variants = [
      { ...original, status: 'reviewed' },
      {
        ...original, id: 4, surface_romanization: 'hong', ipa: 'haŋ', status: 'reviewed',
      },
    ];
    const ambiguous = {
      id: 72,
      status: 'reviewed',
      sense_number: 2,
      gloss: '往来',
      usage_note: '保留原释义备注',
      examples: [{ content: '示例原句', explain: '示例的解释', type: '例' }],
      concepts: [{ id: 55, label: '原有概念', relation_type: 'exact' }],
      revision: { questionable: true, labels: ['原有校记'] },
    };
    await wrapper.setData({
      selectedReading: 3,
      recordings: [
        { id: 101, pronunciation_id: 3, usage_dialect: original.dialect },
        {
          id: 102,
          usage_dialect: original.dialect,
          entry_links: [{
            entry_id: entry.id,
            sense_id: ambiguous.id,
            role: 'primary',
            status: 'accepted',
            is_current: true,
          }],
        },
      ],
      entry: {
        ...entry,
        visibility: true,
        pronunciation_variants: variants,
        senses: [
          {
            ...entry.senses[0], id: 71, status: 'reviewed', pronunciation_id: 3,
          },
          ambiguous,
          {
            id: 73, status: 'draft', sense_number: 3, gloss: '未定的草稿释义',
          },
          {
            id: 74,
            status: 'reviewed',
            sense_number: 4,
            gloss: '另一明确读音的释义',
            pronunciation_id: 99,
          },
        ],
      },
    });
    const tabs = () => wrapper.findAll('[role=tablist] [role=tab]');
    const sense = (id) => wrapper.get(`#entry-sense-${id}`);
    expect(tabs()).toHaveLength(0);
    await wrapper.get('[data-sheet="regions"]').trigger('click');
    expect(tabs()).toHaveLength(2);
    await wrapper.get('[data-sheet="senses"]').trigger('click');
    expect(wrapper.vm.availableRecordings.map(({ id }) => id)).toEqual([101]);
    expect(sense(71).findComponent(ReadingDoubt).exists()).toBe(false);
    expect(sense(72).findComponent(ReadingDoubt).exists()).toBe(true);
    expect(sense(72).text()).toContain('保留原释义备注');
    expect(sense(72).text()).toContain('示例原句');
    expect(sense(72).text()).toContain('原有概念');
    expect(sense(73).findComponent(ReadingDoubt).exists()).toBe(true);
    expect(sense(73).find('button.sense-row__choice').exists()).toBe(false);
    expect(sense(74).findComponent(ReadingDoubt).exists()).toBe(false);
    const uncertain = wrapper.vm.senseRows.find(({ sense }) => sense.id === 72).sense;
    expect(uncertain.revision).toEqual(ambiguous.revision);
    expect(wrapper.vm.phoneticGroups[0].senses.some(({ id }) => id === 72)).toBe(false);

    await sense(72).get('.sense-row__choice').trigger('click');
    expect(wrapper.vm.shareMessage.query).toBe('id=21&sense=72');
    await wrapper.get('[data-sheet="regions"]').trigger('click');
    await wrapper.get('[role=tablist] [aria-selected=false]').trigger('click');
    await wrapper.get('[data-sheet="senses"]').trigger('click');
    expect(wrapper.get('#entry-sense-71').isVisible()).toBe(true);
    expect(wrapper.vm.availableRecordings).toEqual([]);
    expect(sense(72).findComponent(ReadingDoubt).exists()).toBe(true);
    expect(sense(72).classes()).toContain('sense-row--highlight');
    expect(sense(73).text()).toContain('未定的草稿释义');
    expect(sense(74).text()).toContain('另一明确读音的释义');
    expect(wrapper.vm.shareMessage.query).toBe('id=21&sense=72');
    wrapper.unmount();
  });

  it('selects a public meaning without hiding the numbered gloss, and can share the whole entry again', async () => {
    const wrapper = mountPage();
    await wrapper.setData({
      entry: {
        ...entry,
        visibility: true,
        senses: [
          {
            id: 71, status: 'reviewed', sense_number: 1, gloss: '走路',
          },
          {
            id: 72, status: 'reviewed', sense_number: 2, gloss: '离开',
          },
          {
            id: 73, status: 'draft', sense_number: 3, gloss: '待考',
          },
        ],
      },
    });
    const choices = wrapper.findAll('.sense-row__choice');
    expect(choices).toHaveLength(2);
    await choices[1].trigger('click');
    expect(wrapper.vm.shareMessage.path).toContain('sense=72');
    expect(wrapper.vm.heroSummary).toBe('离开');
    expect(wrapper.get('#entry-sense-72').text()).toContain('离开');
    expect(wrapper.get('#entry-sense-71').text()).toContain('走路');
    expect(wrapper.get('#entry-sense-72').classes()).toContain('sense-row--highlight');
    await choices[1].trigger('click');
    expect(wrapper.vm.shareMessage.path).not.toContain('sense=');
    expect(wrapper.vm.anchorSenseId).toBeNull();
    wrapper.unmount();
  });
  it('keeps its rendered content when returning from inline lookup', async () => {
    const wrapper = mountPage();
    await wrapper.setData({ id: entry.id, readerLookupPending: true });
    const load = vi.spyOn(wrapper.vm, 'load');
    EntryDetails.methods.showDetail.call(wrapper.vm);
    await wrapper.vm.$nextTick();
    expect(load).not.toHaveBeenCalled();
    expect(wrapper.vm.readerLookupPending).toBe(false);
    expect(wrapper.find('.sense-row').text()).toContain('本义项的原文例句');
    wrapper.unmount();
  });

  it('serializes bookmark clicks and permits retry after failure', async () => {
    const wrapper = mountPage();
    let reject;
    bookmarkEntry.mockImplementationOnce(() => new Promise((done, fail) => { reject = fail; }));
    const pending = wrapper.vm.toggleBookmark();
    await wrapper.vm.toggleBookmark();
    expect(bookmarkEntry).toHaveBeenCalledTimes(1);
    reject(new Error('网络中断'));
    await pending;
    expect(wrapper.vm.entry.is_bookmarked).toBe(false);
    bookmarkEntry.mockResolvedValueOnce({ bookmarked: true });
    await wrapper.vm.toggleBookmark();
    expect(wrapper.vm.entry.is_bookmarked).toBe(true);
    wrapper.vm.entry.is_bookmarked = false;
  });

  it('presents the headword, pronunciation with meanings, recordings, evidence, then actions', () => {
    const wrapper = mountPage();
    const sections = wrapper.findAll('[data-detail-section]').map(
      (section) => section.attributes('data-detail-section'),
    );

    expect(sections).toEqual([
      'meaning',
      'pronunciation',
      'recordings',
      'evidence',
      'actions',
    ]);
  });

  it('keeps identity evidence and contribution actions out of the hero', async () => {
    const wrapper = mountPage();

    expect(wrapper.find('.sense-row').text()).toContain('本义项的原文例句');
    expect(wrapper.find('.sense-row').text()).toContain('本义项的原文解释');
    expect(wrapper.find('[data-detail-section="meaning"]').text()).not.toContain('辨识说明');
    expect(wrapper.find('.entry-hero').text()).not.toContain('查依据');
    expect(wrapper.find('[data-detail-section="evidence"]').text()).not.toContain('辨识说明');
    await wrapper.get('[data-detail-section="evidence"] button').trigger('click');
    expect(wrapper.find('[data-detail-section="evidence"]').text()).toContain('辨识说明');
    expect(wrapper.find('[data-detail-section="evidence"]').text()).toContain('已整理');
    expect(wrapper.find('[data-detail-section="actions"]').text()).toContain('录下我这边的说法');
    expect(wrapper.find('[data-detail-section="actions"] [aria-label="收藏词条"]').exists()).toBe(true);
  });

  it('shows the single meaning below the phonetic group and folds book details separately', async () => {
    const wrapper = mountPage();
    const regionalEntry = {
      ...entry,
      display_writing: '甲禾',
      summary: '月亮',
      recording_count: 0,
      evidence_count: 1,
      senses: [{
        id: 4,
        sense_number: 1,
        gloss: '月亮。',
        examples: [],
        concepts: [],
      }],
      writings: [],
      book_sources: [{ title: '示例词典', locator: '第 246 页' }],
      pronunciation_variants: [{
        id: 5,
        dialect: { id: 5, name: '城里', qualified_code: '闽.莆仙.莆田.城里' },
        plan_version: 'pxm-plan-test',
        plan_romanization: 'ga2 na2',
        ipa: 'ka21na13',
        ipa_context: 'connected',
      }],
    };
    await wrapper.setData({
      entry: regionalEntry,
      recordings: [],
      recordingPage: 1,
      recordingsLoading: false,
    });

    expect(wrapper.get('.sense-row__gloss').text()).toBe('月亮。');
    expect(wrapper.findAll('.sense-row')).toHaveLength(1);
    expect(wrapper.text()).not.toContain('1 个义项');
    expect(wrapper.text()).not.toContain('示例词典');
    const pronunciation = wrapper.get('[data-detail-section="pronunciation"]');
    expect(pronunciation.text()).toContain('实际连读');
    expect(pronunciation.text()).toContain('/ka21na13/');
    expect(pronunciation.text()).not.toContain('IPA');
    expect(pronunciation.text()).toContain('ga2');
    expect(pronunciation.text().match(/ga2/gu)).toHaveLength(1);
    expect(wrapper.get('#entry-evidence').get('button').text()).toBe('查依据');
    const recordingSection = wrapper.get('[data-detail-section="recordings"]');
    expect(recordingSection.text()).toContain('暂无真人录音');
    expect(recordingSection.text()).toContain('补第一段录音');
    expect(recordingSection.text()).not.toContain('关联录音');

    await wrapper.get('.entry-hero__source-toggle').trigger('click');
    expect(wrapper.get('.entry-hero__source-toggle').attributes('aria-expanded')).toBe('true');
    expect(wrapper.get('.entry-hero__source-line').text()).toBe('《示例词典》 第 246 页');
    await wrapper.get('.entry-hero__source-toggle').trigger('click');
    const source = {
      id: 12, source: { title: '示例词典', id: 9 }, locator: '第246页',
    };
    const concept = {
      id: 1,
      code: 'hinghwa-moon',
      label: '月亮',
      relation_type: 'exact',
      note: '示例词典 · 第246页',
    };
    await wrapper.setData({
      entry: { ...regionalEntry, senses: [{ ...regionalEntry.senses[0], concepts: [concept] }] },
      readerSenses: { 4: { sources: [source], gloss: { text: '月亮。' } } },
      readerSources: { 12: { ...source, original_text: '月亮。' } },
    });
    expect(wrapper.findAll('.sense-row')).toHaveLength(1);
    expect(wrapper.get('.entry-hero__compare').attributes('aria-label')).toContain('月亮');
    const graph = wrapper.getComponent(EntryLexicon);
    const same = { concept: { id: '1', label: '月亮' }, sense_number: '1', relation_type: 'exact' };
    await graph.setData({ concepts: [same] });
    expect(wrapper.text()).not.toContain('义 1 · 月亮');
    expect(wrapper.text()).not.toContain('方言说法与概念');
    await graph.setData({
      concepts: [
        same, { ...same, sense_number: 2 },
        { ...same, concept: { id: 7, label: '月光' } },
        { ...same, relation_type: 'related' },
      ],
    });
    expect(graph.vm.visibleConcepts).toHaveLength(3);
    expect(graph.text()).toContain('第 2 义 · 月亮');
    expect(graph.text()).toContain('第 1 义 · 月光');
    expect(wrapper.text()).not.toContain('大词典');
    await wrapper.get('.entry-hero__source-toggle').trigger('click');
    expect(wrapper.findAll('.citation')).toHaveLength(1);
    expect(wrapper.get('.citation').text()).toContain('第 246 页');
    expect(wrapper.get('.citation').text()).toContain('看原文');
    await wrapper.setData({
      entry: {
        ...regionalEntry,
        senses: [{ ...regionalEntry.senses[0], concepts: [{ ...concept, note: '只在当地使用' }] }],
      },
    });
    expect(wrapper.find('.entry-hero__compare').exists()).toBe(false);
    expect(wrapper.get('.sense-row').text()).toContain('只在当地使用');
    wrapper.unmount();
  });

  it('keeps a disputed reading visible and does not call isolated IPA connected speech', async () => {
    const wrapper = mountPage();
    const variant = {
      id: 7,
      status: 'disputed',
      plan_version: 'v1',
      plan_romanization: 'gang1',
      ipa: 'kaŋ13',
      ipa_context: 'citation',
    };
    await wrapper.setData({ entry: { ...entry, pronunciation_variants: [variant] } });
    const section = wrapper.get('[data-detail-section="pronunciation"]');
    expect(section.text()).toContain('读音有分歧');
    expect(section.text()).not.toContain('实际连读');
    expect(section.text()).toContain('gang1');
    const reading = section.get('.phonetic-group__reading');
    expect(reading.attributes('aria-expanded')).toBe('false');
    await reading.trigger('keydown', { key: 'Enter' });
    expect(reading.attributes('aria-expanded')).toBe('true');
    expect(section.text()).toContain('kaŋ13');
    expect(section.text()).not.toContain('实际连读');
    await wrapper.setData({
      entry: { ...entry, pronunciation_variants: [{ ...variant, plan_romanization: '' }] },
    });
    expect(section.text()).toContain('kaŋ13');
    expect(section.text()).not.toContain('读音细节');
    wrapper.unmount();
  });

  it('opens a shared source directly at the expanded evidence', async () => {
    const wrapper = mountPage();
    const item = { ...entry, book_sources: [{ title: '方言辞典', locator: '第12页' }] };
    getEntry.mockResolvedValueOnce(item);
    listRecordings.mockResolvedValueOnce({ results: [] });
    EntryDetails.methods.loadDetail.call(wrapper.vm, { id: String(entry.id), basis: '1' });
    await flushPromises();
    expect(wrapper.vm.senseAnchor).toBe('entry-evidence');
    expect(wrapper.get('#entry-evidence').text()).toContain('方言辞典');
    expect(wrapper.get('.entry-hero').text()).not.toContain('方言辞典');
    wrapper.unmount();
  });

  it('keeps examples and explanations inside their own sense when senses reorder', async () => {
    const wrapper = mountPage();
    const first = entry.senses[0];
    const second = {
      id: 2,
      sense_number: 2,
      gloss: '另一义项',
      concepts: [],
      examples: [{ content: '第二义项例句', explain: '第二义项解释', type: '俗' }],
    };
    const checkOrder = async (senses) => {
      await wrapper.setData({ entry: { ...entry, senses } });
      const rows = wrapper.findAll('.sense-row');
      expect(rows).toHaveLength(2);
      senses.forEach((sense, index) => {
        const own = sense.examples[0];
        const other = senses[1 - index].examples[0];
        expect(rows[index].text()).toContain(own.content);
        expect(rows[index].text()).toContain(own.explain);
        expect(rows[index].text()).not.toContain(other.content);
        expect(rows[index].text()).not.toContain(other.explain);
      });
    };
    await checkOrder([first, second]);
    await checkOrder([second, first]);
  });
});

describe.each([['guest', false], ['signed-in user', true]])('entry recording actions for a %s', (_, signedIn) => {
  it('continues in the selected recording’s dialect and leaves generic actions unscoped', async () => {
    const wrapper = mountPage();
    await wrapper.setData({
      id: entry.id,
      entry: {
        ...entry,
        pronunciation_variants: [
          { id: 5, dialect: { id: 5 }, ipa: 'ga1' },
          { id: 8, dialect: { id: 8 }, ipa: 'ga2' },
        ],
      },
      recordings: [
        { id: 11, usage_dialect: { id: 5 }, pronunciation_id: 5 },
        { id: 12, usage_dialect: { id: 8 }, pronunciation_id: 8 },
      ],
    });
    const cards = wrapper.findAllComponents({ name: 'EntryRecordingCard' });
    requireAuth.mockReturnValueOnce(signedIn);
    cards[1].vm.$emit('continue', entry.id);

    requireAuth.mockReturnValueOnce(signedIn);
    await wrapper.findAll('button').find((button) => button.text() === '录下我这边的说法').trigger('click');

    await wrapper.setData({ recordings: [] });
    requireAuth.mockReturnValueOnce(signedIn);
    wrapper.get('[data-detail-section="recordings"]').getComponent({ name: 'EmptyState' }).vm.$emit('action');

    const entryContext = { page: 'entry_detail', entryId: entry.id };
    expect(requireAuth.mock.calls).toEqual([
      ['record_recording', { ...entryContext, dialectId: 8 }],
      ['record_recording', entryContext],
      ['record_recording', entryContext],
    ]);
    expect(goRecord.mock.calls).toEqual(signedIn ? [
      [{ entry_id: entry.id, dialect_id: 8 }],
      [{ entry_id: entry.id }],
      [{ entry_id: entry.id }],
    ] : []);
    wrapper.unmount();
  });
});

describe('entry recordings pagination', () => {
  it('opens the canonical word and its audio from an exact transcription deep link', async () => {
    const wrapper = mountPage();
    await wrapper.setData({
      id: 12,
      entry: null,
      recordings: [],
      anchorSenseId: 100,
      selectedReading: 150,
    });
    getEntry.mockResolvedValueOnce({
      ...entry, transcription_alias: { entry: 12, sense: [100, 1], reading: [150, 22] },
    }).mockResolvedValueOnce(entry);
    listRecordings.mockResolvedValueOnce({ results: [] })
      .mockResolvedValueOnce({ results: [{ id: 32 }] });
    await wrapper.vm.load();
    expect(wrapper.vm.id).toBe(21);
    expect(wrapper.vm.anchorSenseId).toBe(1);
    expect(wrapper.vm.selectedReading).toBe(22);
    expect(listRecordings).toHaveBeenLastCalledWith(expect.objectContaining({ entry_id: 21 }));
    expect(wrapper.text()).toContain('本义项的原文例句');
    wrapper.unmount();
  });

  it('keeps the definition readable when the first recording page fails and retries just audio', async () => {
    const wrapper = mountPage();
    await wrapper.setData({ id: 21, entry: null, recordings: [] });
    getEntry.mockClear();
    getEntry.mockResolvedValue(entry);
    listRecordings.mockRejectedValueOnce(new Error('network'));
    await wrapper.vm.load();

    expect(wrapper.text()).toContain('本义项的原文例句');
    const section = wrapper.get('[data-detail-section="recordings"]');
    const retry = section.getComponent({ name: 'EmptyState' });
    expect(retry.props('title')).toBe('乡音暂时无法读取');
    listRecordings.mockResolvedValueOnce({ results: [{ id: 12 }], next: '/recordings/?page=2' });
    retry.vm.$emit('action');
    await vi.waitFor(() => expect(wrapper.vm.recordings.map((item) => item.id)).toEqual([12]));
    expect(getEntry).toHaveBeenCalledTimes(1);
    expect(listRecordings).toHaveBeenLastCalledWith({ entry_id: 21, page: 1, page_size: 50 });
    expect(section.find('[data-testid="load-more-recordings"]').exists()).toBe(true);
    wrapper.unmount();
  });

  it('keeps additional regional recordings accessible after the first page', async () => {
    getEntry.mockResolvedValue(entry);
    listRecordings.mockResolvedValueOnce({ results: [{ id: 11 }], next: '/recordings/?page=2' });
    const wrapper = mountPage();
    await wrapper.setData({ id: 21 });
    await wrapper.vm.load();
    const recordingSection = wrapper.find('[data-detail-section="recordings"]');
    expect(recordingSection.find('[data-testid="load-more-recordings"]').exists()).toBe(true);
    listRecordings.mockResolvedValueOnce({
      results: [{ id: 11 }, { id: 12 }, { id: 12 }], next: null,
    });
    await wrapper.vm.loadMoreRecordings();
    expect(listRecordings).toHaveBeenLastCalledWith({ entry_id: 21, page: 2, page_size: 50 });
    expect(wrapper.vm.recordings.map((item) => item.id)).toEqual([11, 12]);
    expect(recordingSection.find('[data-testid="load-more-recordings"]').exists()).toBe(false);
  });

  it('preserves playable recordings and retries the same failed page', async () => {
    const wrapper = mountPage();
    await wrapper.setData({ id: 21, hasMoreRecordings: true });
    listRecordings.mockRejectedValueOnce(new Error('network'));
    await wrapper.vm.loadMoreRecordings();
    expect(wrapper.vm.recordings.map((item) => item.id)).toEqual([11]);
    expect(wrapper.vm.recordingPage).toBe(1);
    const recordings = wrapper.get('[data-detail-section="recordings"]');
    expect(recordings.text()).toContain('已显示的录音仍可播放');
    expect(recordings.find('[data-testid="load-more-recordings"]').exists()).toBe(true);
    expect(wrapper.get('[data-detail-section="pronunciation"]').text()).not.toContain('重试加载更多乡音');
    listRecordings.mockResolvedValueOnce({ results: [{ id: 12 }], next: null });
    await wrapper.vm.loadMoreRecordings();
    expect(listRecordings).toHaveBeenLastCalledWith({ entry_id: 21, page: 2, page_size: 50 });
    expect(wrapper.vm.recordingsError).toBe('');
  });

  it('does not start duplicate loads or append a stale page after refresh', async () => {
    const wrapper = mountPage();
    await wrapper.setData({ id: 21, hasMoreRecordings: true });
    let resolvePage;
    listRecordings.mockImplementationOnce(() => new Promise((resolve) => {
      resolvePage = resolve;
    }));
    const pending = wrapper.vm.loadMoreRecordings();
    await wrapper.vm.loadMoreRecordings();
    expect(listRecordings).toHaveBeenCalledTimes(1);
    getEntry.mockResolvedValue(entry);
    listRecordings.mockResolvedValueOnce({ results: [{ id: 15 }], next: null });
    await wrapper.vm.load();
    resolvePage({ results: [{ id: 12 }], next: null });
    await pending;
    expect(wrapper.vm.recordings.map((item) => item.id)).toEqual([15]);
    expect(wrapper.vm.recordingsLoading).toBe(false);
  });

  it('handles an unpaginated response without inventing another page', async () => {
    const wrapper = mountPage();
    await wrapper.setData({ id: 21 });
    getEntry.mockResolvedValue(entry);
    listRecordings.mockResolvedValueOnce([{ id: 11 }]);
    await wrapper.vm.load();
    expect(wrapper.vm.hasMoreRecordings).toBe(false);
  });
});

describe('entry pagination lifecycle', () => {
  it.each(['unload', 'entry change'])('ignores a late page after %s', async (reason) => {
    const wrapper = mountPage();
    await wrapper.setData({ id: 21, hasMoreRecordings: true });
    let resolvePage;
    listRecordings.mockImplementationOnce(() => new Promise((resolve) => {
      resolvePage = resolve;
    }));
    const pending = wrapper.vm.loadMoreRecordings();
    if (reason === 'unload') EntryDetails.methods.disposeDetail.call(wrapper.vm);
    else {
      await wrapper.setData({ id: 22 });
      getEntry.mockResolvedValue({ ...entry, id: 22 });
      listRecordings.mockResolvedValueOnce({ results: [{ id: 22 }], next: null });
      await wrapper.vm.load();
    }
    resolvePage({ results: [{ id: 99 }], next: null });
    await pending;
    expect(wrapper.vm.recordings.map((item) => item.id)).toEqual(reason === 'unload' ? [11] : [22]);
    expect(wrapper.vm.recordingPage).toBe(1);
    if (reason === 'entry change') expect(wrapper.vm.recordingsLoading).toBe(false);
    wrapper.unmount();
  });
});

it('keeps the source readings and sense bindings while selecting a region without playback', async () => {
  const page = mountPage();
  const variants = ['样本.东.岸', '样本.西.岸', '样本.西.村', '样本.西侧'].map((code, i) => ({
    id: 31 + i, dialect: { id: 71 + i, name: code.split('.').pop(), qualified_code: code },
    status: 'reviewed', base_romanization: 'pa' + (i + 1),
  }));
  const item = {
    ...entry, visibility: true, pronunciation_variants: variants,
    senses: [
      { id: 88, status: 'reviewed', gloss: '限定', bound_pronunciation_id: 31 },
    ],
  };
  await page.setData({ entry: item, selectedReading: 31, pendingPlay: 'stale' });
  expect(page.vm.canFilterRegions).toBe(true);
  const play = vi.spyOn(page.vm, 'playCurrent');
  page.vm.filterRegions('样本.西');
  await page.vm.$nextTick();
  expect(page.vm.regionalTabs.map((tab) => tab.value.variant.id)).toEqual([32, 33]);
  expect(page.vm.activeReadingGroup.variant.id).toBe(32);
  expect(page.vm.pendingPlay).toBeNull();
  expect(page.vm.senseRows[0].binding.value.variant.id).toBe(31);
  expect(page.vm.entryFamily.members).toHaveLength(4);
  page.vm.filterRegions('未分配');
  page.vm.selectMapDialect('未分配');
  expect(page.vm.activePrefix).toBe('样本.西');
  page.vm.chooseReading(page.vm.readingTabs.find((tab) => tab.value.variant.id === 33).value);
  page.vm.selectMapDialect('样本.西.村');
  expect(page.vm.regionalTabs.map((tab) => tab.value.variant.id)).toEqual([33]);
  page.vm.pickSense(88);
  expect(page.vm.activePrefix).toBe('');
  expect(page.vm.activeReadingGroup.variant.id).toBe(31);
  expect(play).not.toHaveBeenCalled();
  await page.setData({ entry: { ...item, visibility: false } });
  expect(page.vm.canFilterRegions).toBe(false);
  page.vm.filterRegions('样本.西');
  expect(page.vm.activePrefix).toBe('');
  page.unmount();
});
