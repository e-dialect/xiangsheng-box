import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { flushPromises, mount, shallowMount } from '@vue/test-utils';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';

vi.mock('station-materials.json', () => import('../fixtures/stationExample'));

vi.mock('@/services/entryRecording', async (importOriginal) => ({
  ...await importOriginal(),
  createRecording: vi.fn(),
  getEntry: vi.fn(),
  listRecordings: vi.fn(async () => ({ results: [], next: null })),
}));
vi.mock('@/services/authGuard', () => ({
  clearInterceptIntent: vi.fn(),
  peekInterceptIntent: vi.fn(() => null),
  peekResumedTask: vi.fn(() => null),
  registerAuthEditor: vi.fn(() => () => {}),
  requireAuth: vi.fn(() => true),
  saveInterceptIntent: vi.fn(),
  takeResumedEditor: vi.fn(() => null),
}));
vi.mock('@/services/capabilities', () => ({
  CAPABILITIES: {
    RECORDING: 'recording',
    USAGE_ATTESTATION: 'usage_attestation',
  },
  ensureCapability: vi.fn(() => true),
  stationActionEnabled: vi.fn(() => true),
  observeStationActions: vi.fn(() => () => {}),
  refreshStationActionOnDenial: vi.fn(() => false),
}));
vi.mock('@/services/recordingDrafts', () => ({
  createRecordingDraftId: vi.fn(() => 'quick-draft-1'),
  draftOwner: vi.fn(() => 'user:1'),
  listRecordingDrafts: vi.fn(() => []),
  restoreRecordingDraft: vi.fn(),
  saveInterruptedRecordingDraft: vi.fn(async () => {}),
  saveRecordingDraft: vi.fn(async (draft) => draft),
  deleteRecordingDraft: vi.fn(async () => true),
}));
vi.mock('@/services/guantou', () => ({
  listAllDialects: vi.fn(async () => [
    { id: 3, name: '莆仙方言', qualified_code: '闽.莆仙' },
    { id: 8, name: '仙游话', qualified_code: '闽.莆仙.仙游' },
  ]),
}));
vi.mock('@/services/feedback', () => ({
  confirm: vi.fn(async () => false),
  notify: vi.fn(),
  notifySuccess: vi.fn(),
}));
vi.mock('@/services/navigation', async (importOriginal) => ({
  ...await importOriginal(),
  goRecord: vi.fn(),
  goRecordingDetail: vi.fn(),
  goRecordingDrafts: vi.fn(),
}));
vi.mock('@/services/lexicon', async (importOriginal) => ({
  ...await importOriginal(),
  listWrittenForms: vi.fn(),
}));

const { getEntry } = await import('@/services/entryRecording');
const { requireAuth, takeResumedEditor } = await import('@/services/authGuard');
const { listRecordingDrafts, restoreRecordingDraft } = await import('@/services/recordingDrafts');
const { confirm } = await import('@/services/feedback');
const { goRecord, ROUTES } = await import('@/services/navigation');
const { listWrittenForms } = await import('@/services/lexicon');
const { resolveAuthDestination } = await import('@/services/authJourney');
const {
  detailQuery, PANEL_PATHS, presentDetail, registerPaneFrame, removePaneFrame,
  resizeLayout, setLayoutMode,
} = await import('@/services/layoutState');
const { productSwitchUrl } = await import('@/services/productProfile');

const RecordingCreate = (await import('@/pages/recordings/create.vue')).default;
const QuickFollowTargetCard = (
  await import('@/pages/recordings/components/QuickFollowTargetCard.vue')
).default;
const EntryDetails = (await import('@/components/details/EntryDetailBody.vue')).default;
const WordPage = (await import('@/pages/concepts/word.vue')).default;

let wrapper;

function mountCreatePage(pane = null) {
  const page = {
    ...RecordingCreate,
    components: {
      ...RecordingCreate.components,
      TCollapse: { name: 'TCollapse' },
      TCollapsePanel: { name: 'TCollapsePanel' },
    },
  };
  wrapper = shallowMount(page, {
    global: {
      provide: { detailPane: pane },
      stubs: {
        AppShell: { template: '<main><slot /></main>' },
        BaseForm: {
          template: '<form><slot /></form>',
          methods: { validate: vi.fn(async () => true) },
        },
        BaseButton: {
          props: ['text', 'expanded'],
          emits: ['click'],
          template: '<button :aria-expanded="expanded === undefined ? undefined : String(expanded)" @click="$emit(\'click\')">{{ text }}</button>',
        },
        QuickFollowTargetCard,
        TCollapse: {
          props: ['value'],
          template: '<section class="stub-collapse"><slot v-if="value && value.includes(\'optional\')" /></section>',
        },
        TCollapsePanel: { template: '<section><slot /></section>' },
      },
    },
  });
  return wrapper.vm;
}

beforeEach(() => {
  vi.clearAllMocks();
  requireAuth.mockReturnValue(true);
  takeResumedEditor.mockReturnValue(null);
  listRecordingDrafts.mockReturnValue([]);
  getEntry.mockResolvedValue({
    id: 42,
    display_writing: '日头',
    summary: '太阳',
    senses: [{ id: 1, gloss: '太阳；日光' }],
  });
  globalThis.uni = {
    getStorageSync: vi.fn((key) => (key === 'id' ? 1 : '')),
    setStorageSync: vi.fn(),
    showToast: vi.fn(),
    $on: vi.fn(),
    $off: vi.fn(),
  };
  globalThis.getApp = () => ({ globalData: { userInfo: { id: 1 } } });
  globalThis.getCurrentPages = vi.fn(() => []);
});

afterEach(() => {
  wrapper?.unmount();
  wrapper = null;
});

describe('quick synonym follow-record mode in create.vue', () => {
  it('activates quickFollowMode on quick=1, autofills gloss, completes gloss step and folds non-essential fields', async () => {
    const page = mountCreatePage();
    await RecordingCreate.onLoad.call(page, {
      entry_id: '42',
      dialect_id: '3',
      pron_id: '5',
      quick: '1',
    });
    await flushPromises();

    expect(page.quickFollowMode).toBe(true);
    expect(page.isQuickFollowActive).toBe(true);
    expect(page.quickFormExpanded).toBe(false);
    expect(page.form.original_gloss).toBe('太阳');

    const glossStep = page.requiredSteps.find((step) => step.key === 'gloss');
    expect(glossStep.complete).toBe(true);

    expect(wrapper.findComponent(QuickFollowTargetCard).exists()).toBe(true);
    expect(wrapper.find('.record-entry-context').exists()).toBe(false);
    expect(wrapper.get('.quick-follow-card').text()).toContain('太阳');
    expect(wrapper.get('.quick-follow-card').text()).toContain('请确认发声人的口音并核对大意');
    expect(wrapper.get('#record-required-gloss').element.style.display).toBe('none');
    expect(wrapper.get('.stub-collapse').element.style.display).toBe('none');
  });

  it('uses a general sense but requires input when only a headword exists', async () => {
    getEntry.mockResolvedValueOnce({
      id: 42,
      display_writing: '甲禾',
      summary: '   ',
      senses: [{ id: 9, gloss: '月亮' }],
    });
    const page = mountCreatePage();
    await RecordingCreate.onLoad.call(page, { entry_id: '42', quick: '1' });
    await flushPromises();
    expect(page.form.original_gloss).toBe('月亮');

    wrapper.unmount();
    getEntry.mockResolvedValueOnce({
      id: 43,
      display_writing: '落雨',
      summary: '',
      senses: [],
    });
    const second = mountCreatePage();
    await RecordingCreate.onLoad.call(second, { entry_id: '43', quick: '1' });
    await flushPromises();
    expect(second.form.original_gloss).toBe('');
    expect(second.quickFormExpanded).toBe(true);
    expect(wrapper.get('#record-required-gloss').element.style.display).not.toBe('none');
    expect(second.resolveEntryGloss({ summary: '待整理词条' })).toBe('');
    expect(await second.validateForm()).toBe(false);
    expect(second.fieldErrors.original_gloss).toBeTruthy();
  });

  it('resumes the chosen reading but requires each speaker to confirm their own region', async () => {
    uni.getStorageSync = (key) => ({ id: 1, token: 'fixture' }[key] || '');
    globalThis.getApp = () => ({
      globalData: { userInfo: { id: 1, primary_dialect: { id: 8, name: '仙游话' } } },
    });
    takeResumedEditor.mockReturnValueOnce({
      entryId: '42', pronId: '5', dialectId: 3, quick: '1',
    });
    getEntry.mockResolvedValueOnce({
      id: 42,
      display_writing: '甲',
      summary: '其他读音的大意',
      pronunciation_variants: [{ id: 5, dialect: { id: 3, name: '城里' } }],
      senses: [
        { bound_pronunciation_id: 2, gloss: '另一个读音' },
        { bound_pronunciation_id: 5, gloss: '未审定', status: 'draft' },
        { bound_pronunciation_id: 5, gloss: '目标大意', status: 'reviewed' },
      ],
    });
    const page = mountCreatePage();
    await RecordingCreate.onLoad.call(page, { entry_id: '42', pron_id: '5', quick: '1' });
    await flushPromises();
    expect(page.form.target_pron_id).toBe('5');
    expect(page.form.original_gloss).toBe('目标大意');
    expect(page.resolveEntryGloss({
      summary: '其他读音的大意', senses: [{ bound_pronunciation_id: 2, gloss: '其他读音的大意' }],
    })).toBe('');
    expect(page.form.usage_dialect_id).toBe('');
    expect(await page.validateForm()).toBe(false);
    expect(page.fieldErrors.usage_dialect_id).toBeTruthy();
    page.confirmPreferredDialect();
    expect(page.form.usage_dialect_id).toBe(8);
    page.toggleElderRecording();
    page.applyDefaultDialect();
    expect(page.form.usage_dialect_id).toBe('');
    expect(page.suggestedDialect).toBeNull();
    page.onDialectChange({ value: 3 });
    expect(page.form.usage_dialect_id).toBe(3);
    page.toggleElderRecording();
    expect(page.form.usage_dialect_id).toBe('');
  });

  it('preserves existing draft gloss and expands full form on toggle or missing gloss validation', async () => {
    listRecordingDrafts.mockReturnValueOnce([
      {
        id: 'draft-42',
        entryId: 42,
        updatedAt: 100,
        form: { target_pron_id: '' },
      },
    ]);
    restoreRecordingDraft.mockResolvedValueOnce({
      id: 'draft-42',
      entryId: 42,
      form: { usage_dialect_id: 3, original_gloss: '我们村专指晒太阳' },
      audio: { path: 'blob:draft', durationMs: 1200 },
    });

    const page = mountCreatePage();
    await RecordingCreate.onLoad.call(page, { entry_id: '42', quick: '1' });
    await flushPromises();

    expect(page.quickFollowMode).toBe(true);
    expect(page.form.original_gloss).toBe('我们村专指晒太阳');
    expect(wrapper.get('#record-required-gloss').element.style.display).not.toBe('none');
    expect(page.form.usage_dialect_id).toBe('');
    page.onDialectChange({ value: 8 });

    const expandButton = wrapper.get('.quick-follow-card').findAll('button')
      .find((btn) => btn.text() === '补充差异写法 / 修改大意');
    expect(expandButton.attributes('aria-expanded')).toBe('false');
    await expandButton.trigger('click');

    expect(page.quickFormExpanded).toBe(true);
    expect(page.optionalSections).toEqual(['optional']);
    expect(wrapper.get('#record-required-gloss').element.style.display).not.toBe('none');
    expect(wrapper.get('.stub-collapse').element.style.display).not.toBe('none');

    // Toggle back to collapsed minimal mode, then trigger validation with empty gloss.
    await wrapper.get('.quick-follow-card').findAll('button')
      .find((btn) => btn.text() === '收起补充项').trigger('click');
    expect(page.quickFormExpanded).toBe(false);
    expect(page.optionalSections).toEqual([]);

    page.form.original_gloss = '';
    page.form.speaker_consent_source = 'self';
    const valid = await page.validateForm();
    expect(valid).toBe(false);
    expect(page.quickFormExpanded).toBe(true);
    expect(page.optionalSections).toEqual(['optional']);
    expect(page.validationTarget).toBe('record-required-gloss');

    // Unlinking entry exits quickFollowMode back to standard form.
    await wrapper.get('.quick-follow-card').findAll('button')
      .find((btn) => btn.text() === '取消关联词条').trigger('click');
    expect(page.linkedEntryId).toBeNull();
    expect(page.quickFollowMode).toBe(false);
    expect(wrapper.findComponent(QuickFollowTargetCard).exists()).toBe(false);
    expect(wrapper.get('#record-required-gloss').element.style.display).not.toBe('none');
  });

  it('keeps a manually entered meaning visible after opting in and collapsing again', async () => {
    const page = mountCreatePage();
    await RecordingCreate.onLoad.call(page, { entry_id: '42' });
    await flushPromises();
    page.form.original_gloss = '晒太阳';
    await wrapper.get('.record-entry-context').findAll('button')
      .find((btn) => btn.text().includes('免填表跟录')).trigger('click');
    expect(page.quickFormExpanded).toBe(false);
    expect(page.form.original_gloss).toBe('晒太阳');
    expect(wrapper.get('#record-required-gloss').element.style.display).not.toBe('none');
    page.toggleQuickFormExpand();
    page.toggleQuickFormExpand();
    await flushPromises();
    expect(wrapper.get('#record-required-gloss').element.style.display).not.toBe('none');
  });

  it('never pollutes original_gloss without quick=1, while allowing opt-in quick follow from entry context', async () => {
    const page = mountCreatePage();
    await RecordingCreate.onLoad.call(page, { entry_id: '42', dialect_id: '3' });
    await flushPromises();

    expect(page.quickFollowMode).toBe(false);
    expect(page.form.original_gloss).toBe('');
    expect(wrapper.find('.record-entry-context').exists()).toBe(true);
    expect(wrapper.findComponent(QuickFollowTargetCard).exists()).toBe(false);
    expect(wrapper.get('#record-required-gloss').element.style.display).not.toBe('none');

    // First button inside loaded .record-entry-context remains "取消选词".
    const contextButtons = wrapper.get('.record-entry-context').findAll('button');
    expect(contextButtons[0].text()).toBe('取消选词');

    const optIn = contextButtons.find((btn) => btn.text() === '免填表跟录（沿用原词大意）');
    expect(optIn).toBeTruthy();
    await optIn.trigger('click');

    expect(page.quickFollowMode).toBe(true);
    expect(page.form.original_gloss).toBe('太阳');
    expect(wrapper.findComponent(QuickFollowTargetCard).exists()).toBe(true);
    expect(wrapper.get('#record-required-gloss').element.style.display).toBe('none');
  });

  it('preserves quick=1 across guest deep-link interception and mid-session auth expiry capture', async () => {
    requireAuth.mockReturnValueOnce(false);
    const guestPage = mountCreatePage();
    await RecordingCreate.onLoad.call(guestPage, {
      entry_id: '42',
      dialect_id: '3',
      quick: '1',
    });
    expect(requireAuth).toHaveBeenCalledWith('record_recording', {
      page: 'record',
      entryId: '42',
      quick: '1',
    });
    wrapper.unmount();

    const memberPage = mountCreatePage();
    await RecordingCreate.onLoad.call(memberPage, {
      entry_id: '42',
      dialect_id: '3',
      pron_id: '5',
      quick: '1',
    });
    await flushPromises();
    const captured = memberPage.captureRecordingEditor();
    expect(captured).toMatchObject({
      action: 'record_recording',
      context: {
        page: 'record',
        entryId: '42',
        dialectId: '',
        pronId: '5',
        quick: '1',
      },
    });
  });
});

describe('quick parameter allow-list across services', () => {
  it('forwards quick=1 in authJourney only for valid entry recording intents', () => {
    expect(resolveAuthDestination({
      action: 'record_recording',
      context: {
        page: 'entry_detail',
        entryId: 21,
        dialectId: 3,
        pronId: 5,
        quick: '1',
      },
    })).toEqual({
      kind: 'url',
      route: 'pages/recordings/create',
      url: '/pages/recordings/create?entry_id=21&pron_id=5&dialect_id=3&quick=1',
    });

    expect(resolveAuthDestination({
      action: 'record_recording',
      context: { page: 'entry_detail', entryId: 21, quick: '0' },
    }).url).toBe('/pages/recordings/create?entry_id=21');

    expect(resolveAuthDestination({
      action: 'record_recording',
      context: { page: 'record', quick: '1' },
    }).url).toBe('/pages/recordings/create');
  });

  it('allows quick=1 in layoutState record pane and productProfile query whitelist', () => {
    setLayoutMode('auto');
    resizeLayout(960);
    const frame = registerPaneFrame('search');
    frame.currentUrl = '';
    try {
      expect(presentDetail(PANEL_PATHS.record, {
        entry_id: 21,
        dialect_id: 3,
        pron_id: 5,
        quick: '1',
      })).toBe(true);
      expect(frame.detailTarget.params).toEqual({
        entry_id: '21',
        dialect_id: '3',
        pron_id: '5',
        quick: '1',
      });
      expect(detailQuery(frame.detailTarget)).toMatchObject({
        detail: 'record',
        detail_entry_id: '21',
        detail_quick: '1',
      });
    } finally {
      removePaneFrame(frame);
    }

    resizeLayout(960);
    const secondFrame = registerPaneFrame('search');
    secondFrame.currentUrl = '';
    try {
      expect(presentDetail(PANEL_PATHS.record, {
        entry_id: 21,
        quick: 'invalid',
      })).toBe(true);
      expect(secondFrame.detailTarget.params).toEqual({ entry_id: '21' });
    } finally {
      removePaneFrame(secondFrame);
    }

    const target = { key: 'pxm', name: '兴化语记', origin: 'https://pxm.test.example.invalid' };
    const switched = new URL(productSwitchUrl(target, {
      pathname: ROUTES.record,
      search: '?entry_id=21&pron_id=5&quick=1&private=secret',
    }));
    expect(Object.fromEntries(switched.searchParams)).toEqual({
      entry_id: '21',
      pron_id: '5',
      quick: '1',
    });
  });
});

describe('reading quick-follow triggers on EntryDetailBody and word.vue', () => {
  it('triggers quick=1 with only the target entry and pronunciation on EntryDetailBody for guests and members', async () => {
    const entryWrapper = mount(EntryDetails, {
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
          DialectLabel: true,
          EntryRecordingCard: true,
        },
      },
      data: () => ({
        id: 21,
        loading: false,
        errorMessage: '',
        entry: {
          id: 21,
          display_writing: '日头',
          summary: '太阳',
          usage_dialect: { id: 3, name: '莆仙方言' },
          status: 'reviewed',
          senses: [{
            id: 1,
            sense_number: 1,
            gloss: '太阳',
            examples: [],
            concepts: [],
          }],
          writings: [],
          pronunciation_variants: [
            { id: 19, dialect: { id: 8, name: '仙游话' }, surface_romanization: 'dih4 tau2' },
          ],
        },
        recordingPage: 1,
        recordings: [],
      }),
    });

    try {
      const quickBtn = () => entryWrapper.findAll('button')
        .find((btn) => btn.text() === '我们村说法不同？录一条');
      expect(quickBtn()).toBeTruthy();

      requireAuth.mockReturnValueOnce(false);
      await quickBtn().trigger('click');
      expect(requireAuth).toHaveBeenLastCalledWith('record_recording', {
        page: 'entry_detail',
        entryId: 21,
        pronId: 19,
        quick: '1',
      });
      expect(goRecord).not.toHaveBeenCalled();

      requireAuth.mockReturnValueOnce(true);
      await quickBtn().trigger('click');
      expect(goRecord).toHaveBeenCalledWith({
        entry_id: 21,
        pron_id: 19,
        quick: '1',
      });
    } finally {
      entryWrapper.unmount();
    }
  });

  it('triggers quick=1 with primaryRecord entry and reading on word.vue', async () => {
    const dialect = { id: 11, name: '城里', qualified_code: '示例.城里' };
    listWrittenForms.mockResolvedValueOnce({
      writing: '日头',
      results: [{
        id: 1,
        entry_id: 55,
        writing: '日头',
        region: dialect,
        gloss: '太阳',
        recordings: [],
        pronunciations: [{
          id: 109,
          region: dialect,
          status: 'reviewed',
          base_romanization: 'dih4 tau2',
          ipa: 'ti4 tau2',
        }],
      }],
      senses: [],
    });

    const wordWrapper = mount(WordPage, {
      global: {
        stubs: {
          PageShell: { template: '<main><slot /></main>' },
          BaseButton: {
            props: ['text'],
            emits: ['click'],
            template: '<button @click="$emit(\'click\')">{{ text }}</button>',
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
          SenseExamples: true,
        },
      },
    });

    try {
      await WordPage.onLoad.call(wordWrapper.vm, { writing: '日头' });
      await flushPromises();

      const quickBtn = wordWrapper.findAll('button')
        .find((btn) => btn.text() === '我们村说法不同？录一条');
      expect(quickBtn).toBeTruthy();

      requireAuth.mockReturnValueOnce(false);
      await quickBtn.trigger('click');
      expect(requireAuth).toHaveBeenLastCalledWith('record_recording', {
        page: 'written_form',
        entryId: '55',
        pronId: 109,
        quick: '1',
      });
      expect(goRecord).not.toHaveBeenCalled();

      requireAuth.mockReturnValueOnce(true);
      await quickBtn.trigger('click');
      expect(goRecord).toHaveBeenCalledWith({
        entry_id: '55',
        pron_id: 109,
        quick: '1',
      });
    } finally {
      wordWrapper.unmount();
    }
  });
});

describe('UI token & primitive guardrails for quick-follow components', () => {
  it('keeps modified and added Vue files free of hex colors and raw interactive controls', () => {
    const files = [
      'src/pages/recordings/components/QuickFollowTargetCard.vue',
      'src/pages/recordings/create.vue',
      'src/components/details/EntryDetailBody.vue',
      'src/pages/concepts/word.vue',
      'src/pages/search.vue',
      'src/components/PlatformScroll.vue',
    ];
    files.forEach((rel) => {
      const content = readFileSync(resolve(process.cwd(), rel), 'utf8');
      expect(content, `${rel} should not contain hex colors`).not.toMatch(/#[0-9a-f]{3,8}\b/iu);
      expect(content, `${rel} should not declare local --td-* overrides`).not.toMatch(/--td-[a-z0-9-]+\s*:/iu);
      const template = content.split('</template>')[0] || '';
      expect(template, `${rel} should not use raw form elements`)
        .not.toMatch(/<(?:button|input|textarea|select)\b/iu);
    });
  });
});

describe('empty-search initial_gloss prefill & route allow-list', () => {
  it('prefills original_gloss only when unlinked, no local draft is restored, and field is empty, without skipping dialect confirmation', async () => {
    const page = mountCreatePage();
    await RecordingCreate.onLoad.call(page, { initial_gloss: `  ${'外婆'.repeat(50)}  ` });
    await flushPromises();

    expect(Array.from(page.form.original_gloss)).toHaveLength(80);
    expect(page.form.usage_dialect_id).toBe('');
    expect(await page.validateForm()).toBe(false);
    expect(page.fieldErrors.usage_dialect_id).toBeTruthy();
    wrapper.unmount();

    // Never overwrites a restored local draft (even if draft gloss was empty or customized).
    listRecordingDrafts.mockReturnValueOnce([{ id: 'local-1', updatedAt: 50 }]);
    confirm.mockResolvedValueOnce(true);
    restoreRecordingDraft.mockResolvedValueOnce({
      id: 'local-1',
      form: { usage_dialect_id: 8, original_gloss: '本机草稿释义' },
      audio: { path: 'blob:draft', durationMs: 900 },
    });
    const withDraft = mountCreatePage();
    await RecordingCreate.onLoad.call(withDraft, { initial_gloss: '搜索带入词' });
    await flushPromises();
    expect(withDraft.form.original_gloss).toBe('本机草稿释义');
    wrapper.unmount();

    // Never applies when entry_id is present.
    const linked = mountCreatePage();
    await RecordingCreate.onLoad.call(linked, { entry_id: '42', initial_gloss: '不应覆盖词条投稿' });
    await flushPromises();
    expect(linked.form.original_gloss).toBe('');
  });

  it('keeps the meaning within the local recording journey and out of cross-site links', async () => {
    requireAuth.mockReturnValueOnce(false);
    const guest = mountCreatePage();
    await RecordingCreate.onLoad.call(guest, { initial_gloss: '外婆' });
    expect(requireAuth).toHaveBeenCalledWith('record_recording', {
      page: 'record',
      initialGloss: '外婆',
    });

    expect(resolveAuthDestination({
      action: 'record_recording',
      context: { page: 'record', initialGloss: '外婆' },
    })).toEqual({
      kind: 'url',
      route: 'pages/recordings/create',
      url: `/pages/recordings/create?initial_gloss=${encodeURIComponent('外婆')}`,
    });
    expect(resolveAuthDestination({
      action: 'record_recording',
      context: { page: 'record', entryId: 21, initialGloss: '外婆' },
    }).url).toBe('/pages/recordings/create?entry_id=21');

    setLayoutMode('auto');
    resizeLayout(960);
    const frame = registerPaneFrame('search');
    frame.currentUrl = '';
    try {
      expect(presentDetail(PANEL_PATHS.record, { initial_gloss: '外婆' })).toBe(true);
      expect(frame.detailTarget.params).toEqual({ initial_gloss: '外婆' });
      expect(detailQuery(frame.detailTarget)).toEqual({
        detail: 'record',
        detail_initial_gloss: '外婆',
      });
    } finally {
      removePaneFrame(frame);
    }

    const target = { key: 'pxm', name: '兴化语记', origin: 'https://pxm.test.example.invalid' };
    const switched = new URL(productSwitchUrl(target, {
      pathname: ROUTES.record,
      search: `?initial_gloss=${encodeURIComponent('外婆')}&private=secret`,
    }));
    expect(Object.fromEntries(switched.searchParams)).toEqual({});
  });
});
