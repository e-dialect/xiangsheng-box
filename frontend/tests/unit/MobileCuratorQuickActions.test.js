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
          legacy_candidates: 0,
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
      expect(card.text()).toContain('管理与审核 · 9 项待办');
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

  describe('curation/index.vue preset reason chips for non-recording queues', () => {
    it('pre-selects queue from route options and fills preset reason chips with one tap', async () => {
      const pronunciationTask = {
        kind: 'pronunciation',
        target_type: 'pronunciation',
        id: 31,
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

      // Verify rejection preset chip on recording_link queue
      wrapper.vm.choose(linkTask, 'rejected');
      await wrapper.vm.$nextTick();
      const rejectPresets = wrapper.find('[aria-label="快捷理由"]');
      expect(rejectPresets.text()).toContain('关联词条不匹配');
      wrapper.vm.applyPresetReason('关联词条不匹配');
      expect(wrapper.vm.reason).toBe('关联词条不匹配');
      wrapper.unmount();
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
      expect(notifySuccess).toHaveBeenCalledWith('已退回并通知投稿人补充修改');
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
