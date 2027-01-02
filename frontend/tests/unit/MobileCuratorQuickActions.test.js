import { flushPromises, mount } from '@vue/test-utils';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';

vi.mock('@/services/entryRecording', async (importOriginal) => ({
  ...(await importOriginal()),
  createCurationAction: vi.fn(),
  getCurationSummary: vi.fn(),
  getRecording: vi.fn(),
  listCurationTasks: vi.fn(),
  listEntries: vi.fn(),
}));
vi.mock('@/utils/request', () => ({
  default: {
    get: vi.fn(),
    post: vi.fn(),
    put: vi.fn(),
    del: vi.fn(),
  },
}));
vi.mock('@/services/recordingMedia', () => ({ default: vi.fn() }));
vi.mock('@/utils/audio', async (importOriginal) => ({
  ...(await importOriginal()),
  onExternalStop: vi.fn(),
  playManaged: vi.fn(() => ({ stop: vi.fn() })),
  reservePlayback: vi.fn(() => vi.fn()),
  stopManagedAudio: vi.fn(),
}));
vi.mock('@/services/guantou', () => ({
  listAllDialects: vi.fn(),
  listCircles: vi.fn(),
}));
vi.mock('@/services/user', () => ({
  bindingWechat: vi.fn(),
  cancelBindingWechat: vi.fn(),
  changeUserInfo: vi.fn(),
  clearUserInfo: vi.fn(),
  getUserInfo: vi.fn(),
}));
vi.mock('@/services/feedback', () => ({
  confirm: vi.fn(),
  notify: vi.fn(),
  notifySuccess: vi.fn(),
}));
vi.mock('@/services/capabilities', () => ({
  CAPABILITIES: {
    CURATION_WORKBENCH: 'curation_workbench',
    RECORDING: 'recording',
    WECHAT_AUTH: 'wechat_auth',
  },
  ensureCapability: vi.fn(() => true),
  stationActionEnabled: vi.fn(() => true),
  isCapabilityEnabled: vi.fn(() => true),
}));
vi.mock('@/services/productAnalytics', () => ({
  PRODUCT_EVENTS: { CURATION_TASK_COMPLETE: 'curation_task_complete' },
  trackProductEvent: vi.fn(),
}));
vi.mock('@/services/navigation', async (importOriginal) => ({
  ...(await importOriginal()),
  goCurationWorkbench: vi.fn(),
  goCuratorApplication: vi.fn(),
  goEntryDetail: vi.fn(),
  openPage: vi.fn(),
}));

const entryRecording = await import('@/services/entryRecording');
const { listAllDialects } = await import('@/services/guantou');
const { notifySuccess } = await import('@/services/feedback');
const navigation = await import('@/services/navigation');
const recordingAudio = (await import('@/services/recordingMedia')).default;
const { playManaged } = await import('@/utils/audio');
const request = (await import('@/utils/request')).default;
const { hydrateAppSessionFromStorage } = await import('@/services/session');
const { getUserInfo } = await import('@/services/user');
const { default: MePage } = await import('@/pages/users/me.vue');
const { default: WorkbenchPage } = await import('@/pages/curation/index.vue');
const {
  default: RecordingCuratorBar,
  resetCuratorSummaryCache,
} = await import('@/components/details/RecordingCuratorBar.vue');
const { default: RecordingDetailBody } = await import('@/components/details/RecordingDetailBody.vue');

const DIALECTS = [
  { id: 1, name: '闽语', qualified_code: '闽' },
  { id: 3, name: '莆仙方言', qualified_code: '闽.莆仙' },
  { id: 4, name: '莆田', qualified_code: '闽.莆仙.莆田' },
  { id: 5, name: '仙游', qualified_code: '闽.莆仙.仙游' },
  { id: 6, name: '城里', qualified_code: '闽.莆仙.莆田.城里' },
];

const commonStubs = {
  AppShell: { template: '<main><slot /></main>' },
  PageShell: { template: '<main><slot name="before" /><slot /></main>' },
  BaseButton: {
    props: ['text', 'disabled', 'loading', 'variant'],
    emits: ['click'],
    template: '<button :disabled="disabled" :data-variant="variant" @click="$emit(\'click\')"><slot>{{ text }}</slot></button>',
  },
  BaseField: {
    props: ['modelValue', 'label', 'error'],
    emits: ['update:modelValue', 'change'],
    template: `
      <label class="base-field-stub">
        <span>{{ label }}</span>
        <textarea
          :value="modelValue"
          @input="$emit('update:modelValue', $event.target.value); $emit('change', $event.target.value)"
        />
        <span v-if="error" class="field-error">{{ error }}</span>
      </label>
    `,
  },
  BaseForm: { template: '<form><slot /></form>' },
  BaseLoading: true,
  EmptyState: true,
  DialectLabel: true,
  DialectTreeFilterBar: true,
  DialectSelector: true,
  UniversalLexiconRow: { template: '<div><slot /><slot name="actions" /><slot name="summary" /></div>' },
  QuickAppearance: true,
  VisitHistory: true,
  AccountActivity: true,
  AccountSettingsMenu: true,
  CoverageMatrixCard: true,
  OfficialShelf: true,
  TCell: {
    props: ['title', 'note'],
    emits: ['click'],
    template: '<button @click="$emit(\'click\')">{{ title }} {{ note }}</button>',
  },
};

describe('mobile curator quick actions & submission receipt loop', () => {
  let storage;

  beforeEach(() => {
    vi.clearAllMocks();
    resetCuratorSummaryCache();
    storage = { id: '8', token: 'curator-session' };
    globalThis.uni = {
      getStorageSync: vi.fn((key) => storage[key] || ''),
      $on: vi.fn(),
      $off: vi.fn(),
    };
    globalThis.getApp = vi.fn(() => ({ globalData: { userInfo: { id: 8 } } }));
    hydrateAppSessionFromStorage({ userInfo: { id: 8 } });
    listAllDialects.mockResolvedValue(DIALECTS);
    entryRecording.createCurationAction.mockResolvedValue({ id: 101 });
    entryRecording.listEntries.mockResolvedValue({ results: [] });
    request.get.mockResolvedValue({ results: [] });
    request.post.mockResolvedValue({ id: 201 });
    recordingAudio.mockImplementation(async (id) => ({ source: `blob:${id}`, release: vi.fn() }));
  });

  afterEach(() => {
    resetCuratorSummaryCache();
  });

  describe('me.vue mobile curator workbench card', () => {
    it('renders mobile curator workbench, region scope badges and pending chips even when hasAdmin is true', async () => {
      getUserInfo.mockResolvedValue({
        user: {
          id: 8,
          username: 'putian_admin',
          nickname: '莆仙管理员',
          admin_links: [{ path: '/admin/', label: '管理后台' }],
          can_curate: true,
          has_password: true,
        },
        contribution: { recordings: 5, entries: 2, senses: 3 },
      });
      entryRecording.getCurationSummary.mockResolvedValue({
        grants: [
          {
            id: 1, role: 'regional_curator', is_active: true, dialect: { id: 4, name: '莆田' },
          },
          {
            id: 2, role: 'regional_curator', is_active: true, dialect: { id: 5, name: '仙游' },
          },
          {
            id: 3, role: 'lexical_curator', is_active: true, dialect: null,
          },
        ],
        pending: {
          recordings: 3,
          pronunciations: 2,
          recording_links: 1,
          entries: 2,
          senses: 1,
          legacy_candidates: 2,
        },
      });

      const wrapper = mount(MePage, { global: { stubs: commonStubs } });
      await flushPromises();

      expect(wrapper.vm.hasAdmin).toBe(true);
      const card = wrapper.find('.curator-workbench-card');
      expect(card.exists()).toBe(true);
      expect(card.text()).toContain('手机整理工作台');
      expect(card.text()).toContain('地区整理 · 莆田/仙游');
      expect(card.text()).toContain('词条整理');
      expect(card.text()).toContain('待审录音 3');
      expect(card.text()).toContain('地区读音 2');
      expect(card.text()).toContain('词条关联 1');
      expect(card.text()).toContain('词条/义项 3');
      expect(card.text()).toContain('词条整理建议 2');
      expect(card.text()).toContain('管理与审核 · 11 项待办');
      expect(wrapper.text()).toContain('管理后台');

      const readingChip = card.findAll('button')
        .find((btn) => btn.text() === '地区读音 2');
      await readingChip.trigger('click');
      expect(navigation.openPage).toHaveBeenCalledWith(
        navigation.ROUTES.curationWorkbench,
        { queue: 'pronunciation' },
      );

      const mainBtn = card.findAll('button')
        .find((btn) => btn.text().includes('管理与审核'));
      await mainBtn.trigger('click');
      expect(navigation.goCurationWorkbench).toHaveBeenCalledOnce();
      wrapper.unmount();
    });
  });

  describe('审核对象详情', () => {
    const task = {
      id: 51, kind: 'pronunciation', target_type: 'pronunciation',
      dialect: DIALECTS[4], actions: ['reviewed', 'disputed'], revision: 'version-a',
      review: {
        entry_id: 81, writing: '示例', gloss: '合成释义', status: 'draft', original: 'a1',
        ipa: 'a55', alternatives: ['初稿 · a1 · IPA a33'], entry_sources: ['合成辞书'],
      },
    };

    async function mounted(item) {
      entryRecording.getCurationSummary.mockResolvedValue({ pending: { pronunciations: 1 } });
      entryRecording.listCurationTasks.mockResolvedValue({ results: [item] });
      const wrapper = mount(WorkbenchPage, { global: { stubs: commonStubs } });
      await wrapper.vm.load();
      wrapper.vm.choose(item, 'reviewed');
      expect(wrapper.vm.selectedKey).toBe('');
      expect(wrapper.text()).not.toContain('IPA');
      wrapper.vm.toggleDetails(item);
      await wrapper.vm.$nextTick();
      return wrapper;
    }

    it('keeps same-spelling comparisons separate from disputes and checks the shown version', async () => {
      const wrapper = await mounted(task);
      expect(wrapper.text()).toContain('IPA a55');
      expect(wrapper.text()).toContain('IPA a33');
      expect(wrapper.text()).toContain('初稿');
      expect(wrapper.text()).toContain('词条出处 · 合成辞书');
      expect(wrapper.text()).toContain('暂无可公开的直接书证');
      expect(wrapper.text()).not.toContain('试听真人录音');
      wrapper.vm.choose(task, 'reviewed');
      wrapper.vm.reason = '合成材料核实';
      entryRecording.createCurationAction.mockRejectedValueOnce({ statusCode: 409 });
      entryRecording.listCurationTasks.mockResolvedValueOnce({ results: [] });
      await wrapper.vm.submit(task);
      expect(entryRecording.createCurationAction.mock.calls[0][0].changes)
        .toEqual({ status: 'reviewed', revision: 'version-a' });
      expect(wrapper.vm.selectedKey).toBe('');
      expect(wrapper.vm.expandedKeys).toEqual([]);
      expect(wrapper.vm.visibleTasks).toEqual([]);
      wrapper.unmount();
    });

    it('keeps decisions unavailable if the original material is missing', async () => {
      const wrapper = await mounted({ ...task, review: { ...task.review, gloss: '' } });
      expect(wrapper.text()).toContain('材料待补全');
      expect(wrapper.find('.task-actions').exists()).toBe(false);
      wrapper.unmount();
    });

    it('links a sense correction to the original entry and the precise sense', async () => {
      const item = { ...task, kind: 'sense', target_type: 'sense', title: '义项 2' };
      const wrapper = await mounted(item);
      await wrapper.findAll('button').find((b) => b.text() === '补证或建议修改').trigger('click');
      expect(navigation.openPage).toHaveBeenCalledWith(navigation.ROUTES.record,
        { entry_id: 81, tab: 'correct', sense_id: 51 });
      wrapper.unmount();
    });
  });

  describe('词条整理建议', () => {
    const plan = {
      entry_id: 21, writing: '开', readings: ['示例读音'], original_gloss: '①打开。②开始。',
      proposed_senses: ['打开。', '开始。'], examples: ['开门', '开工'], sources: ['示例辞书'],
      reason: '原文中有编号', impact: '采纳会写入义项并保留原大意。', reviewable: true,
      version: 'example-v1',
    };
    const candidate = {
      kind: 'legacy_candidate', target_type: 'legacy_candidate', summary: 'word:888',
      id: 18, dialect: DIALECTS[2], actions: ['accepted', 'rejected'], suggestion: plan,
    };
    async function load(task = candidate) {
      entryRecording.getCurationSummary.mockResolvedValue({ pending: { legacy_candidates: 1 } });
      entryRecording.listCurationTasks.mockResolvedValue({ results: [task] });
      const wrapper = mount(WorkbenchPage, { global: { stubs: commonStubs } });
      await wrapper.vm.load();
      expect(wrapper.find('.entry-proposal').exists()).toBe(false);
      expect(wrapper.find('.task-actions').exists()).toBe(false);
      wrapper.vm.toggleDetails(task);
      await wrapper.vm.$nextTick();
      return wrapper;
    }

    it('shows the original, evidence, suggestion and impact and opens the entry, not the task ID', async () => {
      const wrapper = await load();
      const card = wrapper.get('.entry-proposal');
      for (const text of ['原释义', '①打开。②开始。', '开门', '示例辞书', '示例读音',
        '莆田', '原文中有编号', '建议分义', '采纳会写入义项', '怎么判断']) {
        expect(card.text()).toContain(text);
      }
      expect(wrapper.text()).not.toMatch(/word:888|旧库/);
      await card.get('button').trigger('click');
      expect(navigation.openPage).toHaveBeenCalledWith(navigation.ROUTES.entryDetail, { id: 21 });
      wrapper.unmount();
    });

    it.each([null, { ...plan, reviewable: false }, { ...plan, version: '' },
      { ...plan, proposed_senses: ['仅一项'] }, { ...plan, original_gloss: '' }])(
      'blocks incomplete proposals even if a previous server still advertises actions', async (suggestion) => {
        const item = { ...candidate, suggestion };
        const wrapper = await load(item);
        expect(wrapper.text()).toContain('待补全，暂不能审核');
        expect(wrapper.find('.task-actions').exists()).toBe(false);
        wrapper.vm.choose(item, 'accepted');
        expect(wrapper.vm.selectedKey).toBe('');
        expect(entryRecording.createCurationAction).not.toHaveBeenCalled();
        wrapper.unmount();
      },
    );

    it.each(['accepted', 'rejected'])('requires an explanation and binds %s to the shown version', async (action) => {
      const wrapper = await load();
      wrapper.vm.choose(candidate, action);
      await wrapper.vm.submit(candidate);
      expect(entryRecording.createCurationAction).not.toHaveBeenCalled();
      wrapper.vm.reason = '根据例子核对';
      await wrapper.vm.submit(candidate);
      expect(entryRecording.createCurationAction).toHaveBeenCalledWith({
        action_type: 'resolve_legacy', target_type: 'legacy_candidate', target_id: 18,
        reason: '根据例子核对', changes: { status: action, suggestion_version: 'example-v1' },
      });
      expect(wrapper.vm.summary.pending.legacy_candidates).toBe(0);
      wrapper.unmount();
    });

    it('keeps edits separate, validates them and reloads stale proposals without retrying a decision', async () => {
      const wrapper = await load();
      const { vm } = wrapper;
      vm.choose(candidate, 'revised');
      vm.reason = '以用例为依据';
      vm.revisedSenses[0] = '开始。';
      await vm.submit(candidate);
      expect(entryRecording.createCurationAction).not.toHaveBeenCalled();
      expect(wrapper.text()).toContain('重复义项');
      vm.revisedSenses[0] = ' 开启。 ';
      expect(plan.proposed_senses[0]).toBe('打开。');
      vm.choose(candidate, 'accepted');
      expect(vm.selectedAction).toBe('revised');
      entryRecording.listCurationTasks.mockResolvedValueOnce({ results: [] });
      entryRecording.createCurationAction.mockRejectedValueOnce({ statusCode: 409 });
      await vm.submit(candidate);
      expect(entryRecording.createCurationAction).toHaveBeenCalledTimes(1);
      expect(entryRecording.createCurationAction.mock.calls[0][0].changes).toEqual({
        status: 'accepted', suggestion_version: 'example-v1', proposed_senses: ['开启。', '开始。'],
      });
      expect(vm.tasks).toEqual([]);
      expect(vm.selectedKey).toBe('');
      expect(vm.revisedSenses).toEqual([]);
      wrapper.unmount();
    });
  });

  describe('curation/index.vue preset reason chips for non-recording queues', () => {
    it.each([
      ['entry', 'entries'], ['sense', 'senses'], ['pronunciation', 'pronunciations'],
      ['recording', 'recordings'], ['recording_link', 'recording_links'],
    ])('keeps the %s filter and pending count when deferring a dispute', async (kind, count) => {
      const task = {
        id: 13, kind, target_type: kind, title: '合成待办', actions: ['disputed'],
        review: { entry_id: 8, writing: '走', gloss: '步行', status: 'draft', original: 'a1' },
      };
      entryRecording.getCurationSummary.mockResolvedValue({ pending: { [count]: 1 } });
      entryRecording.listCurationTasks.mockResolvedValue({ results: [task] });
      const wrapper = mount(WorkbenchPage, { global: { stubs: commonStubs } });
      await wrapper.vm.load();
      wrapper.vm.toggleDetails(task);
      wrapper.vm.choose(task, 'disputed');
      wrapper.vm.reason = '仍需田野核实';
      await wrapper.vm.submit(task);
      expect(wrapper.vm.tasks).toHaveLength(0);
      expect(wrapper.vm.summary.pending[count]).toBe(1);
      expect(wrapper.vm.kindOptions.map((item) => item.kind)).toContain(kind);
      wrapper.unmount();
    });

    it('pre-selects queue from route options and fills preset reason chips with one tap', async () => {
      const pronunciationTask = {
        kind: 'pronunciation',
        target_type: 'pronunciation',
        id: 31,
        review: { entry_id: 8, writing: '雨', gloss: '下雨', status: 'draft', original: 'a1' },
        title: 'loʔ˥ tua˨˩ · 莆田',
        summary: '核对 IPA、罗马字和地区范围',
        dialect: DIALECTS[2],
        actions: ['reviewed', 'disputed', 'rejected'],
      };
      const linkTask = {
        kind: 'recording_link',
        target_type: 'recording_link',
        id: 32,
        title: '录音 12 ↔ 落大雨',
        summary: '主词条',
        dialect: DIALECTS[2],
        actions: ['accepted', 'disputed', 'rejected'],
      };
      entryRecording.getCurationSummary.mockResolvedValue({
        grants: [{ id: 1, role: 'regional_curator', dialect: DIALECTS[1] }],
        pending: { pronunciations: 1, recording_links: 1 },
      });
      entryRecording.listCurationTasks.mockResolvedValue({
        results: [pronunciationTask, linkTask],
        next_cursor: null,
      });

      const wrapper = mount(WorkbenchPage, { global: { stubs: commonStubs } });
      WorkbenchPage.onLoad.call(wrapper.vm, { queue: 'pronunciation' });
      await flushPromises();

      expect(wrapper.vm.taskKind).toBe('pronunciation');
      expect(entryRecording.listCurationTasks).toHaveBeenCalledWith({
        limit: 12,
        kind: 'pronunciation',
      });

      wrapper.vm.toggleDetails(pronunciationTask);
      wrapper.vm.choose(pronunciationTask, 'reviewed');
      await wrapper.vm.$nextTick();

      const presetGroup = wrapper.find('[aria-label="快捷理由"]');
      expect(presetGroup.exists()).toBe(true);
      expect(presetGroup.text()).toContain('读音与当地一致');

      const chipBtn = presetGroup.findAll('button')
        .find((btn) => btn.text() === '读音与当地一致');
      await chipBtn.trigger('click');
      expect(wrapper.vm.reason).toBe('读音与当地一致');

      await wrapper.vm.submit(pronunciationTask);
      expect(entryRecording.createCurationAction).toHaveBeenCalledWith({
        action_type: 'review',
        target_type: 'pronunciation',
        target_id: 31,
        reason: '读音与当地一致',
        changes: { status: 'reviewed' },
      });
      // Continuous review stream: locally removes resolved non-recording task without full reload
      expect(wrapper.vm.tasks).toEqual([linkTask]);
      expect(wrapper.vm.summary.pending.pronunciations).toBe(0);
      expect(entryRecording.listCurationTasks).toHaveBeenCalledTimes(1);

      // Verify rejection preset chip on remaining recording_link queue item
      wrapper.vm.choose(linkTask, 'rejected');
      await wrapper.vm.$nextTick();
      const rejectPresets = wrapper.find('[aria-label="快捷理由"]');
      expect(rejectPresets.text()).toContain('关联词条不匹配');
      wrapper.vm.applyPresetReason('关联词条不匹配');
      expect(wrapper.vm.reason).toBe('关联词条不匹配');
      wrapper.unmount();
    });

    it.each(['revision', 'media', 'missing receipt'])('requires new playback on %s drift between narrow POST and GET', async (drift) => {
      const old = {
        kind: 'recording', target_type: 'recording', id: 1, title: '合成录音',
        actions: ['published', 'rejected'], dialect: DIALECTS[2], revision: 'old', media_id: 'a',
      };
      const next = {
        ...old, dialect: DIALECTS[4], revision: drift === 'revision' ? 'replacement' : 'narrowed',
        media_id: drift === 'media' ? 'b' : 'a',
      };
      entryRecording.getCurationSummary.mockResolvedValue({ pending: { recordings: 1 } });
      entryRecording.listCurationTasks.mockResolvedValueOnce({ results: [old] })
        .mockResolvedValue({ results: [next] });
      entryRecording.getRecording.mockResolvedValueOnce({ ...old, updated_at: 'old', status: 'draft' })
        .mockResolvedValue({ ...next, updated_at: next.revision, status: 'draft' });
      entryRecording.createCurationAction.mockResolvedValueOnce({
        recording_receipt: drift === 'missing receipt' ? null : { id: 1, revision: 'narrowed', media_id: 'a' },
      });
      const wrapper = mount(WorkbenchPage, { global: { stubs: commonStubs } });
      const vm = wrapper.vm;
      await vm.load();
      vm.listen(vm.tasks[0]);
      await flushPromises();
      const previous = playManaged.mock.calls[0][1];
      vm.toggleNarrowTask(vm.tasks[0]);
      await vm.submitNarrowTask(vm.tasks[0]);
      expect(entryRecording.listCurationTasks).toHaveBeenCalledTimes(2);
      expect(vm.playingKey).toBe('');
      const task = vm.tasks[0];
      expect(task.media_id).toBe(next.media_id);
      previous.onEnded();
      vm.schedule(task, 'published', '同意公开', '通过');
      expect(vm.pendingDecision).toBeNull();
      vm.choose(task, 'published');
      expect(vm.selectedKey).toBe('');
      vm.listen(task);
      await flushPromises();
      expect(recordingAudio).toHaveBeenLastCalledWith(next.media_id);
      vm.choose(task, 'published');
      expect(vm.selectedKey).toBe('');
      playManaged.mock.calls.at(-1)[1].onEnded();
      vm.choose(task, 'published');
      vm.reason = '重新试听通过';
      await vm.submit(task);
      expect(entryRecording.createCurationAction).toHaveBeenLastCalledWith(expect.objectContaining({
        changes: { status: 'published', revision: next.revision },
      }));
      wrapper.unmount();
    });

    it('narrows accent scope inline inside a workbench recording card and advances audio pre-warming on resolve', async () => {
      vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true })));
      const clipTask = (id, dialect = DIALECTS[2], revision = `2026-12-25T0${id}:00:00Z`) => ({
        kind: 'recording',
        target_type: 'recording',
        id,
        title: `待审乡音 ${id}`,
        summary: '核对地区范围与授权',
        dialect,
        revision,
        media_id: `00000000-0000-4000-8000-${String(id).padStart(12, '0')}`,
        actions: ['published', 'rejected'],
      });
      const r1 = clipTask(1);
      entryRecording.createCurationAction.mockResolvedValueOnce({
        recording_receipt: { id: 1, revision: '2026-12-25T01:30:00Z', media_id: r1.media_id },
      });
      const r2 = clipTask(2);
      const r3 = clipTask(3);
      const r4 = clipTask(4);

      entryRecording.getCurationSummary.mockResolvedValue({
        grants: [{ id: 1, role: 'regional_curator', dialect: DIALECTS[1] }],
        pending: { recordings: 4 },
      });
      entryRecording.listCurationTasks.mockResolvedValue({
        results: [r1, r2, r3, r4],
        next_cursor: null,
      });
      entryRecording.getRecording.mockImplementation(async (id) => {
        const match = [r1, r2, r3, r4].find((item) => item.id === id);
        return {
          id,
          status: 'draft',
          updated_at: id === 1 ? '2026-12-25T01:30:00Z' : match.revision,
          media_id: match.media_id,
          usage_dialect: id === 1 ? DIALECTS[4] : match.dialect,
        };
      });

      try {
        const wrapper = mount(WorkbenchPage, { global: { stubs: commonStubs } });
        WorkbenchPage.onLoad.call(wrapper.vm, { queue: 'recording' });
        await flushPromises();

        // Inline narrow_scope inside recording card r1
        const narrowBtn = wrapper.findAll('button')
          .find((btn) => btn.text() === '缩小口音归属');
        expect(narrowBtn).toBeTruthy();
        await narrowBtn.trigger('click');

        const childChip = wrapper.find('[aria-label="工作台下级口音选择"]')
          .findAll('button')
          .find((btn) => btn.text() === '城里');
        expect(childChip).toBeTruthy();
        await childChip.trigger('click');

        const confirmNarrow = wrapper.findAll('button')
          .find((btn) => btn.text() === '确认缩小口音归属');
        await confirmNarrow.trigger('click');
        await flushPromises();

        expect(entryRecording.createCurationAction).toHaveBeenCalledWith({
          action_type: 'narrow_scope',
          target_type: 'recording',
          target_id: 1,
          reason: '经本地听辨核对，口音归属细分为城里',
          changes: { dialect_id: 6, revision: '2026-12-25T01:00:00Z' },
        });
        // Task remains in place with refreshed dialect and updated revision!
        expect(wrapper.vm.tasks).toHaveLength(4);
        expect(wrapper.vm.tasks[0].dialect).toEqual(DIALECTS[4]);
        expect(wrapper.vm.tasks[0].revision).toBe('2026-12-25T01:30:00Z');

        // Start listening to r1 -> warms r2 and r3 (not r4 yet)
        wrapper.vm.listen(wrapper.vm.tasks[0]);
        await flushPromises();
        expect(recordingAudio).toHaveBeenCalledWith(r1.media_id);
        expect(recordingAudio).toHaveBeenCalledWith(r2.media_id);
        expect(recordingAudio).toHaveBeenCalledWith(r3.media_id);
        expect(recordingAudio).not.toHaveBeenCalledWith(r4.media_id);

        // Approve r1 with its refreshed revision -> locally removes r1 and keeps [r2, r3] warm
        wrapper.vm.choose(wrapper.vm.tasks[0], 'published');
        wrapper.vm.reason = '经人工核对，同意公开此录音';
        await wrapper.vm.submit(wrapper.vm.tasks[0]);
        await flushPromises();

        expect(entryRecording.createCurationAction).toHaveBeenLastCalledWith({
          action_type: 'review',
          target_type: 'recording',
          target_id: 1,
          reason: '经人工核对，同意公开此录音',
          changes: { status: 'published', revision: '2026-12-25T01:30:00Z' },
        });
        expect(wrapper.vm.tasks.map((item) => item.id)).toEqual([2, 3, 4]);

        // Resolve r2 next -> warm window shifts forward to [r3, r4] without needing a page reload
        wrapper.vm.choose(wrapper.vm.tasks[0], 'published');
        wrapper.vm.reason = '经人工核对，同意公开此录音';
        await wrapper.vm.submit(wrapper.vm.tasks[0]);
        await flushPromises();

        expect(wrapper.vm.tasks.map((item) => item.id)).toEqual([3, 4]);
        expect(recordingAudio).toHaveBeenCalledWith(r4.media_id);
        wrapper.unmount();
      } finally {
        vi.unstubAllGlobals();
      }
    });
  });

  describe('RecordingCuratorBar.vue inline approve, preset reject, and narrow_scope', () => {
    const draftRecording = {
      id: 55,
      status: 'draft',
      visibility: false,
      updated_at: '2026-12-24T12:00:00Z',
      usage_dialect: DIALECTS[2],
      recorder: { id: 99, nickname: '投稿同乡' },
    };

    const curatorSummary = {
      grants: [
        {
          id: 10, role: 'regional_curator', is_active: true, dialect: DIALECTS[1],
        },
      ],
    };

    it('approves and publishes a pending recording inline', async () => {
      const wrapper = mount(RecordingCuratorBar, {
        props: {
          recording: draftRecording,
          initialSummary: curatorSummary,
          initialDialects: DIALECTS,
        },
        global: { stubs: commonStubs },
      });
      await flushPromises();

      expect(wrapper.text()).toContain('地区整理快捷操作');
      const approveBtn = wrapper.findAll('button')
        .find((btn) => btn.text() === '通过并发布');
      await approveBtn.trigger('click');
      await flushPromises();

      expect(entryRecording.createCurationAction).toHaveBeenCalledWith({
        action_type: 'review',
        target_type: 'recording',
        target_id: 55,
        reason: '经地区整理员核对，同意公开此录音',
        changes: { status: 'published', revision: '2026-12-24T12:00:00Z' },
      });
      expect(notifySuccess).toHaveBeenCalledWith('已通过并公开这段乡音');
      expect(wrapper.emitted('updated')).toHaveLength(1);
      wrapper.unmount();
    });

    it('returns a recording using preset reason chips and optional supplement', async () => {
      const wrapper = mount(RecordingCuratorBar, {
        props: {
          recording: draftRecording,
          initialSummary: curatorSummary,
          initialDialects: DIALECTS,
        },
        global: { stubs: commonStubs },
      });
      await flushPromises();

      const openReject = wrapper.findAll('button')
        .find((btn) => btn.text() === '退回修改');
      await openReject.trigger('click');

      const noisyPreset = wrapper.find('[aria-label="退回预设理由"]')
        .findAll('button')
        .find((btn) => btn.text() === '环境杂音较大');
      await noisyPreset.trigger('click');
      wrapper.vm.rejectSupplement = '建议靠近麦克风重录';
      await wrapper.vm.$nextTick();

      const confirmReject = wrapper.findAll('button')
        .find((btn) => btn.text() === '确认退回修改');
      await confirmReject.trigger('click');
      await flushPromises();

      expect(entryRecording.createCurationAction).toHaveBeenCalledWith({
        action_type: 'review',
        target_type: 'recording',
        target_id: 55,
        reason: '环境杂音较大；建议靠近麦克风重录',
        changes: { status: 'rejected', revision: '2026-12-24T12:00:00Z' },
      });
      expect(notifySuccess).toHaveBeenCalledWith('已退回');
      expect(wrapper.emitted('updated')).toHaveLength(1);
      wrapper.unmount();
    });

    it('narrows accent scope to a child dialect with one-hand chip selection', async () => {
      const wrapper = mount(RecordingCuratorBar, {
        props: {
          recording: draftRecording,
          initialSummary: curatorSummary,
          initialDialects: DIALECTS,
        },
        global: { stubs: commonStubs },
      });
      await flushPromises();

      const narrowBtn = wrapper.findAll('button')
        .find((btn) => btn.text() === '缩小口音归属');
      expect(narrowBtn).toBeTruthy();
      await narrowBtn.trigger('click');

      const childChip = wrapper.find('[aria-label="下级口音快捷选择"]')
        .findAll('button')
        .find((btn) => btn.text() === '城里');
      expect(childChip).toBeTruthy();
      await childChip.trigger('click');

      const confirmNarrow = wrapper.findAll('button')
        .find((btn) => btn.text() === '确认缩小口音归属');
      await confirmNarrow.trigger('click');
      await flushPromises();

      expect(entryRecording.createCurationAction).toHaveBeenCalledWith({
        action_type: 'narrow_scope',
        target_type: 'recording',
        target_id: 55,
        reason: '经本地听辨核对，口音归属细分为城里',
        changes: { dialect_id: 6, revision: draftRecording.updated_at },
      });
      expect(notifySuccess).toHaveBeenCalledWith('已更新为更精细的口音归属');
      expect(wrapper.emitted('updated')).toHaveLength(1);
      wrapper.unmount();
    });

    it('does not narrow an unversioned recording', async () => {
      const wrapper = mount(RecordingCuratorBar, {
        props: {
          recording: { ...draftRecording, updated_at: null },
          initialSummary: curatorSummary,
          initialDialects: DIALECTS,
        },
        global: { stubs: commonStubs },
      });
      await flushPromises();
      wrapper.vm.chooseChildDialect(6);
      await wrapper.vm.narrowRecordingScope();
      expect(entryRecording.createCurationAction).not.toHaveBeenCalled();
      expect(wrapper.emitted('updated')).toBeUndefined();
      wrapper.unmount();
    });

    it('renders quick-review actions for mini-program superusers without H5 admin links or explicit grants', async () => {
      const mpSuperuserDraft = {
        ...draftRecording,
        can_review: true,
      };
      const wrapper = mount(RecordingCuratorBar, {
        props: {
          recording: mpSuperuserDraft,
          initialSummary: { grants: [], admin_links: [], can_review_all_regions: true },
          initialDialects: DIALECTS,
        },
        global: { stubs: commonStubs },
      });
      await flushPromises();

      expect(wrapper.text()).toContain('地区整理快捷操作');
      expect(wrapper.findAll('button').some((btn) => btn.text() === '通过并发布')).toBe(true);
      wrapper.unmount();

      // Also verify fallback via summary.can_review_all_regions when can_review is absent
      const fallbackWrapper = mount(RecordingCuratorBar, {
        props: {
          recording: draftRecording,
          initialSummary: { grants: [], admin_links: [], can_review_all_regions: true },
          initialDialects: DIALECTS,
        },
        global: { stubs: commonStubs },
      });
      await flushPromises();
      expect(fallbackWrapper.text()).toContain('地区整理快捷操作');
      fallbackWrapper.unmount();
    });

    it('searches visible entries inline, links via POST /recording-entry-links/, and preserves competing explanations with revision lock', async () => {
      entryRecording.listEntries.mockResolvedValue({
        results: [
          { id: 201, display_writing: '落大雨', usage_dialect: DIALECTS[2] },
          { id: 202, display_writing: '沃大雨', usage_dialect: DIALECTS[3] },
        ],
      });
      request.get.mockResolvedValue({ results: [{ id: 91 }] });

      // 1) Unlinked draft recording links selected entry as primary
      const unlinkedWrapper = mount(RecordingCuratorBar, {
        props: {
          recording: { ...draftRecording, original_gloss: '落大雨', entry_links: [] },
          initialSummary: curatorSummary,
          initialDialects: DIALECTS,
        },
        global: { stubs: commonStubs },
      });
      await flushPromises();

      const openLinkBtn = unlinkedWrapper.findAll('button')
        .find((btn) => btn.text() === '关联词条');
      await openLinkBtn.trigger('click');
      expect(unlinkedWrapper.vm.entryQuery).toBe('落大雨');

      const searchBtn = unlinkedWrapper.findAll('button')
        .find((btn) => btn.text() === '检索词条');
      await searchBtn.trigger('click');
      await flushPromises();

      expect(entryRecording.listEntries).toHaveBeenCalledWith({ search: '落大雨', page_size: 8 });
      const confirmLinkBtn = unlinkedWrapper.findAll('button')
        .find((btn) => btn.text() === '关联所选词条');
      await confirmLinkBtn.trigger('click');
      await flushPromises();

      expect(request.post).toHaveBeenCalledWith('/recording-entry-links/', {
        recording_id: 55,
        entry_id: 201,
        role: 'primary',
      });
      expect(unlinkedWrapper.emitted('updated')).toHaveLength(1);
      unlinkedWrapper.unmount();

      // 2) Draft with accepted primary link preserves competing explanation with revision lock
      const linkedWrapper = mount(RecordingCuratorBar, {
        props: {
          recording: {
            ...draftRecording,
            original_gloss: '大雨倾盆',
            evidence_ids: [91],
            entry_links: [
              {
                id: 11,
                role: 'primary',
                status: 'accepted',
                is_current: true,
                entry: { id: 201, display_writing: '落大雨' },
              },
            ],
          },
          initialSummary: curatorSummary,
          initialDialects: DIALECTS,
        },
        global: { stubs: commonStubs },
      });
      await flushPromises();

      await linkedWrapper.findAll('button')
        .find((btn) => btn.text() === '关联词条')
        .trigger('click');
      await linkedWrapper.findAll('button')
        .find((btn) => btn.text() === '检索词条')
        .trigger('click');
      await flushPromises();

      const secondCandidate = linkedWrapper.find('[aria-label="候选词条列表"]')
        .findAll('button')
        .find((btn) => btn.text().includes('沃大雨'));
      await secondCandidate.trigger('click');

      const preserveBtn = linkedWrapper.findAll('button')
        .find((btn) => btn.text() === '保留竞争解释');
      expect(preserveBtn.attributes('disabled')).toBeDefined();
      await linkedWrapper.findAll('textarea').at(-1).setValue('听辨尾音也可能是沃大雨');
      expect(request.get).not.toHaveBeenCalled();
      await preserveBtn.trigger('click');
      await flushPromises();

      expect(entryRecording.createCurationAction).toHaveBeenCalledWith({
        action_type: 'preserve_competing',
        target_type: 'recording',
        target_id: 55,
        reason: '听辨尾音也可能是沃大雨',
        changes: {
          entry_id: 202,
          revision: '2026-12-24T12:00:00Z',
        },
      });
      expect(request.get).not.toHaveBeenCalled();
      expect(linkedWrapper.emitted('updated')).toHaveLength(1);
      linkedWrapper.unmount();
    });
  });

  describe('RecordingDetailBody.vue contributor guardian receipt & curator guard', () => {
    it('shows guardian receipt and entry card CTA for own draft without firing curator summary', () => {
      const ownDraftWithPublicEntry = {
        discussionActive: true,
        fromShare: false,
        justSubmitted: true,
        sessionToken: 'owner-token',
        sessionUserId: '7',
        recording: {
          id: 88,
          status: 'draft',
          visibility: false,
          recorder: { id: 7 },
          entry_links: [
            {
              id: 1,
              role: 'primary',
              status: 'accepted',
              is_current: true,
              entry: { id: 21, display_writing: '落大雨', status: 'reviewed' },
            },
          ],
        },
      };

      const isOwnDraftRecording = RecordingDetailBody.computed.isOwnDraftRecording
        .call(ownDraftWithPublicEntry);
      const showGuardianReceipt = RecordingDetailBody.computed.showGuardianReceipt
        .call({ ...ownDraftWithPublicEntry, isOwnDraftRecording, submissionStamp: { dialect: '莆仙话' } });
      const guardianPrimaryEntry = RecordingDetailBody.computed.guardianPrimaryEntry
        .call(ownDraftWithPublicEntry);
      const canShowCuratorBar = RecordingDetailBody.computed.canShowCuratorBar
        .call(ownDraftWithPublicEntry);

      expect(showGuardianReceipt).toBe(true);
      expect(guardianPrimaryEntry).toEqual({ id: 21, display_writing: '落大雨', status: 'reviewed' });
      expect(canShowCuratorBar).toBe(false);

      // Unlinked or private generated draft entry hides the entry card CTA
      const unlinkedDraft = {
        ...ownDraftWithPublicEntry,
        recording: {
          ...ownDraftWithPublicEntry.recording,
          entry_links: [
            {
              id: 2,
              role: 'primary',
              status: 'accepted',
              is_current: true,
              entry: { id: 99, display_writing: '', status: 'draft' },
            },
          ],
        },
      };
      expect(RecordingDetailBody.computed.guardianPrimaryEntry.call(unlinkedDraft)).toBeNull();

      // Another curator viewing a contributor's draft enables RecordingCuratorBar
      const curatorViewingDraft = {
        ...ownDraftWithPublicEntry,
        sessionUserId: '8',
      };
      expect(RecordingDetailBody.computed.canShowCuratorBar.call(curatorViewingDraft)).toBe(true);

      // Guest or published recording never enables RecordingCuratorBar
      expect(RecordingDetailBody.computed.canShowCuratorBar.call({
        ...curatorViewingDraft,
        sessionToken: '',
        sessionUserId: '',
      })).toBe(false);
      expect(RecordingDetailBody.computed.canShowCuratorBar.call({
        ...curatorViewingDraft,
        recording: { ...ownDraftWithPublicEntry.recording, status: 'published', visibility: true },
      })).toBe(false);
    });
  });
});
