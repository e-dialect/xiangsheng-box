import { flushPromises, mount } from '@vue/test-utils';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import WordPage from '@/pages/concepts/word.vue';

vi.mock('@/services/lexicon', async (original) => ({
  ...await original(),
  listWrittenForms: vi.fn(),
}));
vi.mock('@/components/lexicon/wordPresentation', async (original) => ({
  ...await original(),
  wordReadings: vi.fn(),
}));

const { listWrittenForms } = await import('@/services/lexicon');
const { wordReadings } = await import('@/components/lexicon/wordPresentation');

const listeners = new Map();
let storedFontSize = 'standard';

function installUni() {
  listeners.clear();
  storedFontSize = 'standard';
  vi.stubGlobal('uni', {
    getStorageSync: vi.fn((key) => (key === 'ui_font_size' ? storedFontSize : '')),
    $on: vi.fn((event, handler) => {
      const set = listeners.get(event) || new Set();
      set.add(handler);
      listeners.set(event, set);
    }),
    $off: vi.fn((event, handler) => {
      listeners.get(event)?.delete(handler);
    }),
    $emit: vi.fn((event, payload) => {
      listeners.get(event)?.forEach((handler) => handler(payload));
    }),
  });
}

function makeSounds() {
  const dialect = { id: 11, name: '城里', qualified_code: '示例.城里' };
  const variant = {
    id: 101,
    dialect,
    region: dialect,
    base_romanization: 'a1',
    ipa: 'a55',
    ipa_context: 'citation',
    status: 'reviewed',
  };
  return [
    {
      key: 'sound-1',
      point: dialect.id,
      dialect,
      accentPriority: 1,
      writing: '甲禾',
      region: '城里',
      reading: 'a1',
      variant,
      entry: { id: 1, display_writing: '甲禾', usage_dialect: dialect },
      originals: [{
        id: 1, reading: 101, key: '1-101', variant,
      }],
      recordings: [],
      forms: [
        {
          key: 'f1', label: '实际连读', ipa: 'a21', meanings: [1],
        },
        {
          key: 'f2', label: '原记', ipa: 'a35', meanings: [2],
        },
      ],
      meanings: [1, 2, 3, 4].map((num) => ({
        key: `m-${num}`,
        entryId: num * 10,
        sourceSenseIds: [100 + num, 200 + num],
        entries: [num * 10],
        text: `释义 ${num}`,
        tokens: [],
        examples: [],
        compounds: [],
        concepts: [],
      })),
    },
  ];
}

function mountWord() {
  return mount(WordPage, {
    global: {
      stubs: {
        PageShell: { template: '<main><slot /></main>' },
        BaseButton: {
          props: ['text', 'expanded'],
          emits: ['click'],
          template: '<button :aria-expanded="expanded === undefined ? undefined : String(expanded)" @click="$emit(\'click\')">{{ text }}</button>',
        },
        BaseLoading: true,
        EmptyState: true,
        SpeechSynthesizerSheet: true,
        ReadingFamilyAtlas: true,
        ReadingLanguages: true,
        ReadingSeries: true,
        ReadingTabs: true,
        RegisterSuggestion: true,
        AccentRecordings: true,
        ExampleAttestations: true,
        InlinePhonetic: { props: ['ipa'], template: '<span class="ipa-stub">{{ ipa }}</span>' },
        ReaderText: { props: ['text'], template: '<span>{{ text }}</span>' },
        SenseExamples: true,
      },
    },
  });
}

describe('word page reading comfort progressive disclosure', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    installUni();
    listWrittenForms.mockResolvedValue({ writing: '甲禾', results: [], senses: [] });
    wordReadings.mockReturnValue(makeSounds());
  });
  afterEach(() => { vi.unstubAllGlobals(); });

  it('folds extra secondary forms in standard mode and extra senses in large mode', async () => {
    const wrapper = mountWord();
    await WordPage.onLoad.call(wrapper.vm, { writing: '甲禾' });
    await flushPromises();

    // Standard mode keeps all 4 senses visible; 2 secondary forms fold to 1 visible + toggle.
    expect(wrapper.findAll('.word-meaning')).toHaveLength(4);
    expect(wrapper.findAll('.word-sound')).toHaveLength(1);
    const formToggle = wrapper.findAll('button.word-disclosure')
      .find((btn) => btn.text().includes('标音'));
    expect(formToggle.attributes('aria-expanded')).toBe('false');
    await formToggle.trigger('click');
    expect(formToggle.attributes('aria-expanded')).toBe('true');
    expect(wrapper.findAll('.word-sound')).toHaveLength(2);

    // Switching to large mode collapses senses > 3 and marks the comfort class.
    globalThis.uni.$emit('theme-change', { fontSize: 'large' });
    await wrapper.vm.$nextTick();
    expect(wrapper.get('.word-page').classes()).toContain('word-page--comfort');
    expect(wrapper.findAll('.word-meaning')).toHaveLength(3);
    const senseToggle = wrapper.findAll('button.word-disclosure')
      .find((btn) => btn.text().includes('释义'));
    expect(senseToggle.attributes('aria-expanded')).toBe('false');
    expect(senseToggle.text()).toBe('展开其余 1 条释义');

    await senseToggle.trigger('click');
    expect(senseToggle.attributes('aria-expanded')).toBe('true');
    expect(wrapper.findAll('.word-meaning')).toHaveLength(4);
    wrapper.unmount();
  });

  it('keeps senses expanded when deep-linked to a sense in large reading mode', async () => {
    storedFontSize = 'xlarge';
    const wrapper = mountWord();
    await WordPage.onLoad.call(wrapper.vm, { writing: '甲禾', sense: '204' });
    await flushPromises();

    expect(wrapper.get('.word-page').classes()).toContain('word-page--comfort');
    expect(wrapper.findAll('.word-meaning')).toHaveLength(4);
    expect(wrapper.findAll('button.word-disclosure').some((btn) => btn.text().includes('释义')))
      .toBe(false);
    // In large mode, unexpanded secondary forms fold completely until expanded.
    expect(wrapper.findAll('.word-sound')).toHaveLength(0);
    const formToggle = wrapper.findAll('button.word-disclosure')
      .find((btn) => btn.text().includes('标音'));
    expect(formToggle.attributes('aria-expanded')).toBe('false');
    expect(formToggle.text()).toBe('展开其他标音（2）');
    wrapper.unmount();
  });
});
