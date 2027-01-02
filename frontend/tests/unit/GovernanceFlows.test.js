import { flushPromises, mount } from '@vue/test-utils';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('@/services/entryRecording', () => ({
  createCurationAction: vi.fn(),
  createCuratorApplication: vi.fn(),
  getCurationSummary: vi.fn(),
  getMyContributionHistory: vi.fn(),
  listCurationTasks: vi.fn(),
  listCuratorApplications: vi.fn(),
  listCuratorGrants: vi.fn(),
  pageResults: (response) => response?.results || response || [],
  withdrawCuratorApplication: vi.fn(),
}));
vi.mock('@/services/guantou', () => ({ listAllDialects: vi.fn() }));
vi.mock('@/services/feedback', () => ({
  confirm: vi.fn(),
  notify: vi.fn(),
  notifySuccess: vi.fn(),
}));
vi.mock('@/services/capabilities', () => ({
  CAPABILITIES: { CURATION_WORKBENCH: 'curation_workbench' },
  ensureCapability: vi.fn(() => true),
}));
vi.mock('@/services/productAnalytics', () => ({
  PRODUCT_EVENTS: { CURATION_TASK_COMPLETE: 'curation_task_complete' },
  trackProductEvent: vi.fn(),
}));
vi.mock('@/services/navigation', async (importOriginal) => ({
  ...(await importOriginal()),
  goRecord: vi.fn(),
}));

const governance = await import('@/services/entryRecording');
const { confirm: confirmAction } = await import('@/services/feedback');
const { listAllDialects } = await import('@/services/guantou');
const { trackProductEvent } = await import('@/services/productAnalytics');
const { default: ApplyPage } = await import('@/pages/curation/apply.vue');
const { default: WorkbenchPage } = await import('@/pages/curation/index.vue');
const { default: ContributionsPage } = await import('@/pages/users/contributions.vue');

const stubs = {
  PageShell: { template: '<main><slot /></main>' },
  BaseButton: { template: '<button @click="$emit(\'click\')"><slot /></button>' },
  BaseField: { template: '<label><slot /></label>' },
  BaseForm: { template: '<form><slot /></form>' },
  DialectSelector: true,
  DialectLabel: true,
  EmptyState: true,
};

function mountPage(component) {
  return mount(component, { global: { stubs } });
}

describe('V2 governance journeys', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    globalThis.uni = { getStorageSync: vi.fn() };
    globalThis.getApp = vi.fn(() => ({ globalData: { userInfo: {} } }));
    governance.listCuratorApplications.mockResolvedValue({ results: [] });
    governance.listCuratorGrants.mockResolvedValue({ results: [] });
    governance.listCurationTasks.mockResolvedValue({ results: [] });
    governance.getCurationSummary.mockResolvedValue({ grants: [], pending: {} });
    confirmAction.mockResolvedValue(true);
    governance.getMyContributionHistory.mockResolvedValue({
      summary: { recordings: 2, evidence: 1, revisions: 3, dialects: 1 },
      dialect_footprint: [],
      recent_activity: [],
    });
    listAllDialects.mockResolvedValue([{
      id: 8,
      name: '莆仙方言',
      qualified_code: 'min.puxian',
      path_names: ['闽语', '莆仙方言'],
    }]);
  });

  it('submits a regional curator application with an explicit scope', async () => {
    governance.createCuratorApplication.mockResolvedValue({ id: 4 });
    const wrapper = mountPage(ApplyPage);
    await wrapper.vm.load();
    wrapper.vm.form.dialect_id = 8;
    wrapper.vm.form.statement = '我从小使用莆仙方言，能够核对城乡地区发音与实际使用范围。';

    await wrapper.vm.submit();

    expect(governance.createCuratorApplication).toHaveBeenCalledWith({
      role: 'regional_curator',
      dialect_id: 8,
      statement: '我从小使用莆仙方言，能够核对城乡地区发音与实际使用范围。',
      experience: '',
    });
  });

  it('keeps reviewed applications and their reasons visible', async () => {
    governance.listCuratorApplications.mockResolvedValue({
      results: [{
        id: 3,
        role: 'lexical_curator',
        status: 'rejected',
        review_reason: '请先补充可核对的资料来源。',
      }],
    });
    const wrapper = mountPage(ApplyPage);

    await wrapper.vm.load();

    expect(wrapper.vm.resolvedApplications).toHaveLength(1);
    expect(wrapper.vm.statusLabel('rejected')).toBe('未通过');
    expect(wrapper.text()).toContain('请先补充可核对的资料来源');
  });

  it('keeps the application form hidden when bootstrap data cannot be trusted', async () => {
    governance.listCuratorApplications.mockRejectedValueOnce(new Error('连接超时'));
    const wrapper = mountPage(ApplyPage);

    await wrapper.vm.load();

    expect(wrapper.vm.error).toBe('连接超时');
    expect(wrapper.find('.application-form').exists()).toBe(false);
    expect(wrapper.vm.applications).toEqual([]);
    expect(wrapper.vm.grants).toEqual([]);
  });

  it('explains the consequence and confirms before withdrawing a pending application', async () => {
    governance.listCuratorApplications.mockResolvedValue({
      results: [{
        id: 9,
        role: 'regional_curator',
        status: 'pending',
        statement: '我长期记录本地乡音，希望参与地区读音与使用范围的核对。',
      }],
    });
    governance.withdrawCuratorApplication.mockResolvedValue({ status: 'withdrawn' });
    const wrapper = mountPage(ApplyPage);
    await wrapper.vm.load();
    confirmAction.mockResolvedValueOnce(false);

    await wrapper.vm.withdraw();

    expect(governance.withdrawCuratorApplication).not.toHaveBeenCalled();
    confirmAction.mockResolvedValueOnce(true);

    await wrapper.vm.withdraw();

    expect(confirmAction).toHaveBeenLastCalledWith(expect.objectContaining({
      title: '撤回这份申请？',
      confirmText: '确认撤回',
      danger: true,
    }));
    expect(governance.withdrawCuratorApplication).toHaveBeenCalledWith(9);
  });

  it('turns a scoped workbench decision into an auditable action', async () => {
    const task = {
      kind: 'recording', id: 6, target_type: 'recording', title: '表示害怕',
      summary: '核对地区范围', actions: ['published', 'disputed', 'rejected'],
    };
    governance.listCurationTasks.mockResolvedValue({ results: [task] });
    governance.createCurationAction.mockResolvedValue({ id: 12 });
    const wrapper = mountPage(WorkbenchPage);
    await wrapper.vm.load();
    wrapper.vm.choose(task, 'disputed');
    wrapper.vm.reason = '现有证据不足，先并列保留解释。';

    await wrapper.vm.submit(task);

    expect(governance.createCurationAction).toHaveBeenCalledWith({
      action_type: 'review',
      target_type: 'recording',
      target_id: 6,
      reason: '现有证据不足，先并列保留解释。',
      changes: { status: 'disputed' },
    });
    expect(trackProductEvent).toHaveBeenCalledWith('curation_task_complete', {
      surface: 'curation',
      result: 'success',
      metadata: { task_kind: 'recording' },
    });
  });

  it('does not visually preselect an approval outcome before the curator decides', async () => {
    const task = {
      kind: 'recording', id: 6, target_type: 'recording', title: '表示害怕',
      summary: '核对地区范围', actions: ['published', 'disputed', 'rejected'],
    };
    const wrapper = mountPage(WorkbenchPage);

    expect(wrapper.vm.actionVariant(task, 'published')).toBe('ghost');
    expect(wrapper.vm.actionVariant(task, 'disputed')).toBe('ghost');
    expect(wrapper.vm.actionVariant(task, 'rejected')).toBe('danger-ghost');

    wrapper.vm.choose(task, 'disputed');

    expect(wrapper.vm.actionVariant(task, 'disputed')).toBe('primary');
    expect(wrapper.vm.actionDescription('disputed')).toContain('等待更多证据');
  });

  it('shows a workbench error instead of an empty queue when loading fails', async () => {
    governance.getCurationSummary.mockRejectedValueOnce(new Error('没有整理权限'));
    const wrapper = mountPage(WorkbenchPage);

    await wrapper.vm.load();

    expect(wrapper.vm.error).toBe('没有整理权限');
    expect(wrapper.vm.tasks).toEqual([]);
  });

  it('shows contribution categories without scores or authority ranks', async () => {
    const wrapper = mountPage(ContributionsPage);
    await wrapper.vm.load();

    expect(wrapper.vm.metrics.map((item) => item.label)).toEqual([
      '录音', '补证', '修订', '地区足迹',
    ]);
    expect(wrapper.text()).not.toContain('积分');
    expect(wrapper.text()).not.toContain('权威等级');
  });
});

function pendingRecording(id) {
  return {
    kind: 'recording', target_type: 'recording', id, title: `合成样本 ${id}`,
    revision: '2026-12-01T00:00:00Z', actions: ['published', 'rejected'],
    media_id: `00000000-0000-4000-8000-${String(id).padStart(12, '0')}`,
  };
}

describe('curation queue', () => {
  let wrapper;
  let vm;
  let account;
  const task = pendingRecording(1);
  const first = { results: [task], next_cursor: 'p2' };
  beforeEach(() => {
    vi.clearAllMocks();
    account = 7;
    globalThis.uni = { getStorageSync: () => account };
    governance.getCurationSummary.mockResolvedValue({ grants: [] });
    governance.listCurationTasks.mockResolvedValue({ results: [task] });
    governance.createCurationAction.mockResolvedValue({ id: 42 });
    wrapper = mountPage(WorkbenchPage);
    vm = wrapper.vm;
  });
  afterEach(() => {
    wrapper.unmount();
    vi.useRealTimers();
  });

  it('prefetches once, coalesces bottom events and appends without duplicate rows', async () => {
    let finish;
    governance.listCurationTasks.mockResolvedValueOnce(first)
      .mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    await vm.load();
    await flushPromises();
    expect(governance.listCurationTasks).toHaveBeenLastCalledWith({ limit: 12, cursor: 'p2' });
    expect(vm.tasks).toEqual([task]);
    const appending = vm.appendPage();
    vm.appendPage();
    finish({ results: [task, pendingRecording(2), pendingRecording(2)], next_cursor: null });
    await appending;
    expect(governance.listCurationTasks).toHaveBeenCalledTimes(2);
    expect(vm.tasks.map((item) => item.id)).toEqual([1, 2]);
  });

  it('discards a late page after switching to a filtered queue', async () => {
    let finish;
    governance.listCurationTasks.mockResolvedValueOnce(first)
      .mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }))
      .mockResolvedValueOnce({ results: [pendingRecording(3)] });
    await vm.load();
    await flushPromises();
    const stale = vm.appendPage();
    await vm.selectKind('recording');
    finish({ results: [pendingRecording(2)] });
    await stale;
    expect(governance.listCurationTasks).toHaveBeenLastCalledWith({ kind: 'recording', limit: 12 });
    expect(vm.tasks).toEqual([pendingRecording(3)]);
    expect(vm.prefetchBuffer).toBeNull();
  });

  it.each(['summary', 'tasks'])('keeps the workbench closed if %s authorization fails', async (deniedEndpoint) => {
    const allowed = deniedEndpoint === 'summary'
      ? governance.listCurationTasks : governance.getCurationSummary;
    const denied = deniedEndpoint === 'summary'
      ? governance.getCurationSummary : governance.listCurationTasks;
    const result = deniedEndpoint === 'summary' ? first : { grants: [] };
    let rejectDenied;
    allowed.mockResolvedValueOnce(result);
    denied.mockReturnValueOnce(new Promise((resolve, reject) => { rejectDenied = reject; }));

    const loading = vm.load();
    await flushPromises();
    // Each endpoint checks authorization itself. A successful response is
    // never exposed before the other endpoint has also authorized the session.
    expect(governance.getCurationSummary).toHaveBeenCalledTimes(1);
    expect(governance.listCurationTasks).toHaveBeenCalledTimes(1);
    expect(governance.listCurationTasks).toHaveBeenCalledWith({ limit: 12 });
    expect(vm.summary).toBeNull();
    expect(vm.tasks).toEqual([]);
    expect(vm.nextCursor).toBeNull();

    rejectDenied({ statusCode: 403, message: '没有整理权限' });
    await loading;
    await flushPromises();
    expect(vm.error).toBe('没有整理权限');
    expect(vm.loading).toBe(false);
    expect(vm.summary).toBeNull();
    expect(vm.tasks).toEqual([]);
    expect(vm.nextCursor).toBeNull();
    expect(vm.prefetchBuffer).toBeNull();
    expect(governance.listCurationTasks).toHaveBeenCalledTimes(1);
    expect(wrapper.find('[aria-label="筛选待办类型"]').exists()).toBe(false);
    expect(wrapper.text()).not.toContain(task.title);
  });

  it('filters by region and status before fetching the next cursor, independent of the directory', async () => {
    const firstRegion = { id: 11, qualified_code: 'a.b', name: '甲片' };
    const otherRegion = { id: 12, qualified_code: 'a.ba', name: '乙片' };
    const recording = (id, dialect) => ({ ...pendingRecording(id), dialect });
    let resolveDirectory;
    listAllDialects.mockReturnValueOnce(new Promise((resolve) => { resolveDirectory = resolve; }));
    listAllDialects.mockResolvedValue([firstRegion, otherRegion]);
    governance.listCurationTasks.mockResolvedValueOnce({ results: [recording(2, otherRegion)] })
      .mockResolvedValueOnce({ results: [recording(1, firstRegion)], next_cursor: 'filtered' })
      .mockResolvedValueOnce({ results: [recording(3, firstRegion)] })
      .mockResolvedValueOnce({ results: [recording(4, firstRegion)] });
    await vm.load();
    expect(vm.loading).toBe(false);
    expect(vm.visibleTasks.map(({ id }) => id)).toEqual([2]);
    resolveDirectory([firstRegion, otherRegion]);
    await flushPromises();
    await wrapper.get('[aria-label="a · 甲片"]').trigger('tap');
    await flushPromises();
    expect(governance.listCurationTasks).toHaveBeenLastCalledWith({
      limit: 12, dialect_prefix: 'a.b', cursor: 'filtered',
    });
    expect(vm.visibleTasks.map(({ id }) => id)).toEqual([1]);
    await vm.appendPage();
    expect(vm.visibleTasks.map(({ id }) => id)).toEqual([1, 3]);
    await vm.selectState('disputed');
    expect(governance.listCurationTasks).toHaveBeenLastCalledWith({
      limit: 12, dialect_prefix: 'a.b', status: 'disputed',
    });
    expect(vm.visibleTasks.map(({ id }) => id)).toEqual([4]);
    await wrapper.get('[aria-label="清除方言筛选"]').trigger('tap');
    await flushPromises();
    expect(governance.listCurationTasks).toHaveBeenLastCalledWith({ limit: 12, status: 'disputed' });
    expect(vm.visibleTasks.map(({ id }) => id)).toEqual([1]);
  });

  it('preserves an in-progress decision and prevents filter changes until it is resolved', async () => {
    const dialect = { id: 11, qualified_code: 'a.b', name: '甲片' };
    const candidate = { ...task, dialect };
    governance.listCurationTasks.mockResolvedValueOnce({ results: [candidate] });
    await vm.load();
    vm.choose(candidate, 'rejected');
    vm.reason = '请核对原始录音资料';
    vm.selectPrefix('a.b');
    await vm.selectKind('entry');
    expect(vm.activePrefix).toBe('');
    expect(vm.taskKind).toBe('');
    expect(vm.reason).toBe('请核对原始录音资料');
    expect(governance.createCurationAction).not.toHaveBeenCalled();
  });

  it('preserves the current page on network failure and retries the same cursor', async () => {
    governance.listCurationTasks.mockResolvedValueOnce(first)
      .mockRejectedValueOnce(new Error('连接超时'))
      .mockResolvedValueOnce({ results: [pendingRecording(2)] });
    await vm.load();
    await flushPromises();
    expect(vm.pageFailed).toBe(true);
    expect(vm.tasks).toEqual([task]);
    await vm.appendPage();
    expect(vm.tasks).toHaveLength(2);
    expect(governance.listCurationTasks.mock.calls.slice(1)).toEqual([
      [{ limit: 12, cursor: 'p2' }], [{ limit: 12, cursor: 'p2' }],
    ]);
  });

  it('clears previously displayed material when the cursor scope is lost', async () => {
    governance.listCurationTasks.mockResolvedValueOnce(first)
      .mockRejectedValueOnce({ statusCode: 403 });
    await vm.load();
    await flushPromises();
    expect(vm.tasks).toEqual([]);
    expect(vm.summary).toBeNull();
    expect(vm.error).toContain('范围已变化');
  });

  it.each(['undo', 'hide', 'background', 'account'])('does not POST after %s', async (operation) => {
    await vm.load();
    vi.useFakeTimers();
    vm.schedule(task, 'published', '同意公开', '通过并发布');
    await vi.advanceTimersByTimeAsync(2999);
    expect(governance.createCurationAction).not.toHaveBeenCalled();
    if (operation === 'undo') vm.undo();
    if (operation === 'hide') WorkbenchPage.onHide.call(vm);
    if (operation === 'background') {
      const hidden = vi.spyOn(document, 'hidden', 'get').mockReturnValue(true);
      document.dispatchEvent(new Event('visibilitychange'));
      hidden.mockRestore();
    }
    if (operation === 'account') {
      account = 8;
      window.dispatchEvent(new Event('storage'));
    }
    await vi.advanceTimersByTimeAsync(4000);
    expect(governance.createCurationAction).not.toHaveBeenCalled();
    expect(vm.pendingDecision).toBeNull();
    if (operation === 'account') expect(vm.tasks).toEqual([]);
  });

  it('submits once with revision, only removes the resolved task and ignores stale duplicates', async () => {
    governance.listCurationTasks.mockResolvedValueOnce(first)
      .mockResolvedValueOnce({ results: [task, pendingRecording(2)] });
    await vm.load();
    await flushPromises();
    vi.useFakeTimers();
    vm.schedule(task, 'published', '同意公开', '通过并发布');
    vm.schedule(task, 'rejected', '授权不明', '退回');
    await vi.advanceTimersByTimeAsync(3000);
    expect(governance.createCurationAction).toHaveBeenCalledTimes(1);
    expect(governance.createCurationAction).toHaveBeenCalledWith({
      action_type: 'review', target_type: 'recording', target_id: 1,
      reason: '同意公开', changes: { status: 'published', revision: task.revision },
    });
    expect(vm.tasks).toEqual([pendingRecording(2)]);
  });

  it('invalidates a stale recording and its prefetch before loading the current queue', async () => {
    let finish;
    governance.listCurationTasks.mockResolvedValueOnce(first)
      .mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }))
      .mockResolvedValueOnce({ results: [pendingRecording(3)] });
    await vm.load();
    await flushPromises();
    vm.choose(task, 'rejected');
    vm.reason = '录音不清晰';
    governance.createCurationAction.mockRejectedValueOnce({
      statusCode: 400, data: { 'changes.revision': { code: 'invalid', message: '录音已更新' } },
    });
    await vm.submit(task);
    finish({ results: [task, pendingRecording(2)] });
    await flushPromises();
    expect(vm.tasks).toEqual([pendingRecording(3)]);
    expect(vm.prefetchBuffer).toBeNull();
    expect(vm.reason).toBe('');
    expect(vm.busy).toBe(false);
    await vm.submit(task);
    expect(governance.createCurationAction).toHaveBeenCalledTimes(1);
  });

  it('keeps a decision on network failure for an explicit retry', async () => {
    await vm.load();
    vi.useFakeTimers();
    governance.createCurationAction.mockRejectedValueOnce({ statusCode: 0, message: '连接超时' });
    vm.schedule(task, 'rejected', '授权不明', '退回');
    await vi.advanceTimersByTimeAsync(3000);
    expect(vm.tasks).toEqual([task]);
    expect(vm.reason).toBe('授权不明');
    expect(vm.selectedAction).toBe('rejected');
    expect(vm.busy).toBe(false);
    expect(governance.createCurationAction).toHaveBeenCalledTimes(1);
    await vm.submit(task);
    expect(governance.createCurationAction).toHaveBeenCalledTimes(2);
    expect(governance.createCurationAction.mock.calls[1]).toEqual(
      governance.createCurationAction.mock.calls[0],
    );
    expect(vm.tasks).toEqual([]);
  });
});
