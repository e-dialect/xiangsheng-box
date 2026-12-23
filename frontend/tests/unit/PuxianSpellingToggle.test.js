import { flushPromises, mount } from '@vue/test-utils';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';

vi.mock('station-materials.json', () => import('../fixtures/stationExample'));

vi.mock('@/services/entryRecording', () => ({
  bookmarkEntry: vi.fn(),
  createUsageAttestation: vi.fn(),
  entryTitle: vi.fn((item) => item?.display_writing || item?.summary || '待整理词条'),
  getEntry: vi.fn(),
  listRecordings: vi.fn(() => Promise.resolve({ results: [] })),
  pageResults: vi.fn((response) => response?.results || response || []),
  unbookmarkEntry: vi.fn(),
}));

vi.mock('@/services/lexicon', async (importOriginal) => ({
  ...await importOriginal(),
  listWrittenForms: vi.fn(),
  getLexiconReader: vi.fn(() => Promise.resolve({ senses: [], sources: [] })),
}));

vi.mock('@/services/dialectCapabilities', () => ({
  useDialectCapabilities: () => ({
    hasReadingScheme: true,
    hasAccents: false,
    hasCorrections: false,
    hasCityTts: false,
    hasAccentTts: false,
  }),
}));

const { listWrittenForms } = await import('@/services/lexicon');
const { puxianSpelling, setPuxianSpelling } = await import('@/services/puxianSpelling');
const PuxianSpellingToggleModule = await import('@/components/lexicon/PuxianSpellingToggle.vue');
const PuxianSpellingToggle = PuxianSpellingToggleModule.default;
const { canUsePuxianBuc } = PuxianSpellingToggleModule;
const LexiconPoster = (await import('@/components/lexicon/LexiconPoster.vue')).default;
const EntryDetailBody = (await import('@/components/details/EntryDetailBody.vue')).default;
const WordPage = (await import('@/pages/concepts/word.vue')).default;

const BaseButtonStub = {
  name: 'BaseButton',
  props: ['text', 'size', 'variant', 'shape', 'icon', 'ariaLabel', 'loading'],
  emits: ['click'],
  template: `
    <button
      :data-size="size"
      :data-variant="variant"
      :data-shape="shape"
      :data-icon="icon"
      :aria-label="ariaLabel || text || undefined"
      @click="$emit('click')"
    >{{ text }}<slot /></button>
  `,
};

const puxianDialect = {
  id: 21,
  name: '城里',
  qualified_code: '闽.莆仙.莆田.城里',
};

const puxianVariant = {
  id: 51,
  status: 'reviewed',
  dialect: puxianDialect,
  plan_version: 'pxm-plan-1',
  plan_romanization: 'gua3',
};

const sampleDialect = {
  id: 9,
  name: '示例方言',
  qualified_code: '示例.甲',
};

const sampleVariant = {
  id: 3,
  status: 'reviewed',
  dialect: sampleDialect,
  region: sampleDialect,
  romanization: 'ab',
};

describe('PuxianSpellingToggle and LexiconPoster pill', () => {
  let store;

  beforeEach(() => {
    store = new Map();
    vi.stubGlobal('uni', {
      getStorageSync: vi.fn((key) => store.get(key) ?? ''),
      setStorageSync: vi.fn((key, value) => store.set(key, value)),
      $on: vi.fn(),
      $off: vi.fn(),
    });
    setPuxianSpelling('default');
  });

  afterEach(() => {
    vi.clearAllMocks();
    vi.unstubAllGlobals();
  });

  it('checks BUC eligibility strictly for reviewed Puxian readings', () => {
    expect(canUsePuxianBuc('我', puxianVariant)).toBe(true);
    expect(canUsePuxianBuc('我', [sampleVariant, puxianVariant])).toBe(true);
    expect(canUsePuxianBuc('', puxianVariant)).toBe(false);
    expect(canUsePuxianBuc('我', null)).toBe(false);
    expect(canUsePuxianBuc('我', sampleVariant)).toBe(false);
    expect(canUsePuxianBuc('我', { ...puxianVariant, status: 'draft' })).toBe(false);
    expect(canUsePuxianBuc('我', { ...puxianVariant, questionable: true })).toBe(false);
    expect(canUsePuxianBuc('我', { ...puxianVariant, inferred: true })).toBe(false);
    expect(canUsePuxianBuc('我', { ...puxianVariant, plan_note: '待核' })).toBe(false);
    expect(canUsePuxianBuc('甲禾', { ...puxianVariant, plan_romanization: 'ga2 na2' })).toBe(false);
  });

  it('hides toggle for non-Puxian or ineligible readings and toggles default <-> buc', async () => {
    const hidden = mount(PuxianSpellingToggle, {
      props: { writing: '例字', variants: [sampleVariant] },
      global: { stubs: { BaseButton: BaseButtonStub } },
    });
    expect(hidden.find('.puxian-spelling-toggle').exists()).toBe(false);
    hidden.unmount();

    const wrapper = mount(PuxianSpellingToggle, {
      props: { writing: '我', variants: puxianVariant },
      global: { stubs: { BaseButton: BaseButtonStub } },
    });
    const button = () => wrapper.get('button');
    expect(button().attributes('data-size')).toBe('extra-small');
    expect(button().attributes('data-variant')).toBe('ghost');
    expect(button().attributes('aria-pressed')).toBe('false');
    expect(button().text()).toBe('拼音 ⇄ 平话字');

    await button().trigger('click');
    expect(puxianSpelling()).toBe('buc');
    expect(button().attributes('aria-pressed')).toBe('true');
    expect(button().text()).toBe('平话字 · 切回拼音');
    expect(button().attributes('aria-label')).toContain('切回莆仙话拼音');

    await button().trigger('click');
    expect(puxianSpelling()).toBe('default');
    expect(button().attributes('aria-pressed')).toBe('false');
    expect(button().text()).toBe('拼音 ⇄ 平话字');
    wrapper.unmount();
  });

  it('restores contour scheme when toggling back from buc and defaults when mounted in buc', async () => {
    setPuxianSpelling('contour');
    const contourToggle = mount(PuxianSpellingToggle, {
      props: { writing: '我', variants: [puxianVariant] },
      global: { stubs: { BaseButton: BaseButtonStub } },
    });
    await contourToggle.get('button').trigger('click');
    expect(puxianSpelling()).toBe('buc');
    await contourToggle.get('button').trigger('click');
    expect(puxianSpelling()).toBe('contour');
    contourToggle.unmount();

    setPuxianSpelling('buc');
    store.set('token', 'fixture');
    store.set('id', 7);
    store.set('box:spelling:闽.莆仙:user-7', 'buc');
    const bucToggle = mount(PuxianSpellingToggle, {
      props: { writing: '我', variants: [puxianVariant] },
      global: { stubs: { BaseButton: BaseButtonStub } },
    });
    expect(bucToggle.get('button').attributes('aria-pressed')).toBe('true');
    await bucToggle.get('button').trigger('click');
    expect(puxianSpelling()).toBe('default');
    bucToggle.unmount();
    store.delete('token');
    store.delete('id');
    const next = mount(PuxianSpellingToggle, {
      props: { writing: '我', variants: [sampleVariant, puxianVariant] },
      global: { stubs: { BaseButton: BaseButtonStub } },
    });
    expect(next.get('button').attributes('aria-label')).toContain('全局首选标音');
    await next.get('button').trigger('click');
    expect(puxianSpelling()).toBe('contour');
    next.unmount();
  });

  it('renders LexiconPoster as a round ghost pill while preserving accessible names', () => {
    const entryPoster = mount(LexiconPoster, {
      props: { kind: 'entry', id: 12 },
      global: { stubs: { BaseButton: BaseButtonStub, TPopup: true } },
    });
    expect(entryPoster.classes()).toContain('lexicon-poster');
    const entryBtn = entryPoster.get('button');
    expect(entryBtn.text()).toBe('生成词卡');
    expect(entryBtn.attributes('data-shape')).toBe('round');
    expect(entryBtn.attributes('data-size')).toBe('small');
    expect(entryBtn.attributes('data-variant')).toBe('ghost');
    expect(entryBtn.attributes('data-icon')).toBe('image');
    expect(entryBtn.attributes('aria-label')).toBe('生成词条卡片');
    expect(entryBtn.attributes('title')).toBe('生成词条卡片');
    entryPoster.unmount();

    const conceptPoster = mount(LexiconPoster, {
      props: { kind: 'concept', id: 3 },
      global: { stubs: { BaseButton: BaseButtonStub, TPopup: true } },
    });
    const conceptBtn = conceptPoster.get('button');
    expect(conceptBtn.text()).toBe('生成词卡');
    expect(conceptBtn.attributes('aria-label')).toBe('生成各地说法卡片');
    expect(conceptBtn.attributes('title')).toBe('生成各地说法卡片');
    conceptPoster.unmount();
  });

  it('toggles headword spelling inline on EntryDetailBody only for eligible Puxian entries', async () => {
    const stubs = {
      PageShell: { template: '<main><slot /></main>' },
      BaseButton: BaseButtonStub,
      BaseLoading: true,
      DiscussionThread: true,
      CollectionPicker: true,
      UsageSignalNote: true,
      UsageSignalPicker: true,
      EmptyState: true,
      DialectLabel: true,
      EntryRecordingCard: true,
    };
    const wrapper = mount(EntryDetailBody, {
      global: { stubs },
      data: () => ({
        loading: false,
        errorMessage: '',
        recordingPage: 1,
        recordings: [],
        entry: {
          id: 21,
          display_writing: '例字',
          summary: '示例',
          status: 'reviewed',
          usage_dialect: sampleDialect,
          senses: [{
            id: 1, sense_number: 1, status: 'reviewed', gloss: '示例',
          }],
          pronunciation_variants: [sampleVariant],
        },
      }),
    });
    expect(wrapper.find('.puxian-spelling-toggle').exists()).toBe(false);

    await wrapper.setData({
      entry: {
        id: 22,
        display_writing: '我',
        summary: '第一人称',
        status: 'reviewed',
        usage_dialect: puxianDialect,
        senses: [{
          id: 2, sense_number: 1, status: 'reviewed', gloss: '第一人称',
        }],
        pronunciation_variants: [puxianVariant],
      },
    });
    expect(wrapper.find('.puxian-spelling-toggle').exists()).toBe(true);
    expect(wrapper.get('#entry-reading-panel').text()).toContain('gua3');

    await wrapper.get('.puxian-spelling-toggle button').trigger('click');
    expect(wrapper.get('#entry-reading-panel').text()).toContain('guâ');

    await wrapper.get('.puxian-spelling-toggle button').trigger('click');
    expect(wrapper.get('#entry-reading-panel').text()).toContain('gua3');
    wrapper.unmount();
  });

  it('toggles reading card spelling inline inside #word-reading-panel on WordPage', async () => {
    const stubs = {
      PageShell: { template: '<main><slot /></main>' },
      BaseButton: BaseButtonStub,
      BaseLoading: true,
      EmptyState: true,
      SpeechSynthesizerSheet: true,
      ReadingFamilyAtlas: true,
      ReadingLanguages: true,
      ReadingSeries: true,
      RegisterSuggestion: true,
      AccentRecordings: true,
      ExampleAttestations: true,
      SenseExamples: true,
    };

    listWrittenForms.mockResolvedValueOnce({
      writing: '例字',
      results: [{
        id: 5,
        entry_id: 5,
        writing: '例字',
        region: sampleDialect,
        gloss: '合成例词',
        recordings: [],
        pronunciations: [sampleVariant],
      }],
      senses: [],
    });
    const sampleWrapper = mount(WordPage, { global: { stubs } });
    await WordPage.onLoad.call(sampleWrapper.vm, { writing: '例字' });
    await flushPromises();
    expect(sampleWrapper.find('#word-reading-panel .puxian-spelling-toggle').exists()).toBe(false);
    sampleWrapper.unmount();

    listWrittenForms.mockResolvedValueOnce({
      writing: '我',
      results: [{
        id: 8,
        entry_id: 22,
        writing: '我',
        region: puxianDialect,
        gloss: '第一人称',
        recordings: [],
        pronunciations: [{ ...puxianVariant, region: puxianDialect }],
      }],
      senses: [],
    });
    const puxianWrapper = mount(WordPage, { global: { stubs } });
    await WordPage.onLoad.call(puxianWrapper.vm, { writing: '我' });
    await flushPromises();

    const panel = puxianWrapper.get('#word-reading-panel');
    expect(panel.find('.word-reading-panel__actions .puxian-spelling-toggle').exists()).toBe(true);
    expect(panel.text()).toContain('gua3');

    await panel.get('.puxian-spelling-toggle button').trigger('click');
    expect(panel.text()).toContain('guâ');

    await panel.get('.puxian-spelling-toggle button').trigger('click');
    expect(panel.text()).toContain('gua3');
    puxianWrapper.unmount();
  });
});
