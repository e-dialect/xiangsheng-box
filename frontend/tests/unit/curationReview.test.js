import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('@/utils/request', () => ({ default: { get: vi.fn(), post: vi.fn() } }));
vi.mock('@/services/feedback', () => ({ confirm: vi.fn(), cancelConfirmation: vi.fn() }));
vi.mock('@/services/guantou', () => ({ listAllDialects: vi.fn() }));

const request = (await import('@/utils/request')).default;
const { confirm } = await import('@/services/feedback');
const { listAllDialects } = await import('@/services/guantou');
const service = await import('@/services/curationReview');
const { appRoutePath } = await import('@/services/navigation');
const EntryReview = (await import('@/pages/curation/entry-review.vue')).default;
const ActionDetail = (await import('@/pages/curation/action-detail.vue')).default;
const Workbench = (await import('@/pages/curation/index.vue')).default;
const dialects = [
  { id: 1, name: '原范围', qualified_code: 'a' },
  { id: 2, name: '后代', qualified_code: 'a.b' },
  { id: 3, name: '更细地区', qualified_code: 'a.b.c' },
  { id: 4, name: '原范围同名', qualified_code: 'ax' },
];
const grant = { role: 'regional_curator', is_active: true, dialect: dialects[0] };
let session;

function context(Component, extra = {}) {
  const ctx = {
    ...service.reviewSession.data(), ...Component.data(),
    ...service.reviewSession.methods, ...Component.methods,
    ...extra,
  };
  Object.entries(Component.computed || {}).forEach(([key, get]) => {
    Object.defineProperty(ctx, key, { get: () => get.call(ctx), configurable: true });
  });
  return ctx;
}

function readyEntry() {
  return context(EntryReview, {
    id: 7, entry: { id: 7, status: 'reviewed', usage_dialect: dialects[0] },
    dialects, summary: { grants: [grant] }, evidence: [{ id: 9, citation: '资料第 2 页' }],
    scopeToolsOpen: true,
    selectedEvidence: [9], form: { dialectId: 2, reason: '依据地方材料修正' },
    $refs: { form: { validate: vi.fn(async () => true) } },
  });
}

describe('stage two curation loop', () => {
  it('requests the independently authorized first page while summary is pending', async () => {
    const ctx = context(Workbench, { $nextTick: vi.fn() });
    let releaseSummary;
    const row = { id: 4, kind: 'entry', dialect: dialects[0], title: '合成词条' };
    request.get.mockImplementation((url) => {
      if (url === '/curation/') return new Promise((resolve) => { releaseSummary = resolve; });
      if (url === '/curation/tasks/') return Promise.resolve({ results: [row], next_cursor: 'next' });
      return Promise.reject(new Error('unexpected endpoint'));
    });
    const loading = ctx.load();
    expect(request.get.mock.calls.map(([url]) => url)).toEqual(['/curation/', '/curation/tasks/']);
    // The independently authorized page must not become visible until the
    // same session has also fetched its grant summary.
    expect(ctx.tasks).toEqual([]);
    releaseSummary({ grants: [grant] });
    await loading;
    expect(ctx.tasks).toEqual([row]);
    expect(ctx.nextCursor).toBe('next');
  });

  it('does not install an authorized page if the session changes before the summary arrives', async () => {
    const ctx = context(Workbench, { $nextTick: vi.fn() });
    let releaseSummary;
    request.get.mockImplementation((url) => (
      url === '/curation/' ? new Promise((resolve) => { releaseSummary = resolve; })
        : Promise.resolve({ results: [{ id: 4, kind: 'entry' }], next_cursor: 'next' })
    ));
    const loading = ctx.load();
    expect(request.get).toHaveBeenCalledTimes(2);
    session = { id: 2, token: 'session-b' };
    ctx.checkSession();
    releaseSummary({ grants: [grant] });
    await loading;
    expect(ctx.tasks).toEqual([]);
    expect(ctx.nextCursor).toBeNull();
    expect(ctx.summary).toBeNull();
  });

  it('discards an in-flight prefetch when region and state change', async () => {
    const ctx = context(Workbench, { $nextTick: vi.fn() });
    const row = (id) => ({ id, kind: 'entry', dialect: dialects[0] });
    let releaseOld;
    request.get.mockImplementation((url, params) => {
      if (url === '/curation/') return Promise.resolve({ grants: [grant] });
      if (params.cursor === 'old') {
        return new Promise((resolve) => { releaseOld = resolve; });
      }
      if (params.cursor === 'current') {
        return Promise.resolve({ results: [row(7)], next_cursor: 'more-current' });
      }
      if (!params.dialect_prefix) {
        return Promise.resolve({ results: [row(1)], next_cursor: 'old' });
      }
      if (!params.status) {
        return Promise.resolve({ results: [row(2)], next_cursor: 'new' });
      }
      return Promise.resolve({ results: [row(6)], next_cursor: 'current' });
    });
    await ctx.load();
    const outdated = ctx.prefetch();
    await ctx.selectPrefix('a');
    await ctx.selectState('disputed');
    await ctx.prefetch();
    expect(ctx.prefetchBuffer.results).toEqual([row(7)]);
    releaseOld({ results: [row(3)], next_cursor: 'stale' });
    await outdated;
    expect(ctx.prefetchBuffer.results).toEqual([row(7)]);
    await ctx.appendPage();
    expect(ctx.tasks).toEqual([row(6), row(7)]);
    expect(ctx.nextCursor).toBe('more-current');
    expect(request.get.mock.calls.some(([url, params]) => url === '/curation/tasks/'
      && params.cursor === 'current' && params.dialect_prefix === 'a' && params.status === 'disputed')).toBe(true);
  });

  it('shows only staff links supplied by the current workbench on the admin origin', () => {
    const ctx = context(Workbench);
    expect(ctx.adminLinks).toEqual([]);
    const item = { path: '/admin/guantou/curationaction/workbench/', label: '后台整理工作台' };
    ctx.summary = { admin_links: [item, { path: '//unrelated.invalid/' }, { path: '/admin/../' }] };
    expect(ctx.adminLinks).toEqual([item]);
  });

  it('refreshes the review count after returning without clearing an unfinished decision', async () => {
    const path = '/admin/guantou/usagesignalgroup/';
    const ctx = context(Workbench, {
      loading: false,
      summary: { grants: [grant], admin_links: [{ path, label: '乡音反馈分歧 · 待核对 1' }] },
      reason: '尚在填写的依据',
    });
    const reviewed = { path, label: '乡音反馈分歧' };
    request.get.mockResolvedValueOnce({ admin_links: [reviewed] });
    const open = vi.spyOn(window, 'open').mockImplementation(() => null);
    const refresh = ctx.refreshAdminLinks.bind(ctx);
    ctx.refreshAdminLinks = refresh;
    try {
      ctx.openAdmin(ctx.adminLinks[0]);
      expect(open).toHaveBeenCalledOnce();
      document.dispatchEvent(new Event('visibilitychange'));
      window.dispatchEvent(new Event('focus'));
      await vi.waitFor(() => expect(ctx.adminLinks).toEqual([reviewed]));
      expect(request.get).toHaveBeenCalledTimes(1);
    } finally {
      open.mockRestore();
      ctx.stopWatchingAdmin();
    }
    expect(ctx.reason).toBe('尚在填写的依据');
    request.get.mockRejectedValueOnce(new Error('permission revoked'));
    await ctx.refreshAdminLinks();
    expect(ctx.adminLinks).toEqual([]);
  });

  it.each([
    ['review', '审核'],
    ['split_entry', '拆分'],
    ['merge_entries', '合并'],
    ['narrow_scope', '缩小地区范围'],
    ['link_concept', '关联概念'],
    ['preserve_competing', '保留竞争解释'],
    ['resolve_legacy', '处理旧库候选'],
    ['unknown_action', '整理操作'],
  ])('labels persisted action type %s as %s', (type, label) => {
    expect(service.actionLabel(type)).toBe(label);
    expect(context(EntryReview).actionLabel(type)).toBe(label);
    expect(context(ActionDetail).actionLabel(type)).toBe(label);
  });

  afterEach(() => vi.unstubAllEnvs());
  beforeEach(() => {
    vi.resetAllMocks();
    session = { id: 1, token: 'session-a' };
    globalThis.uni = {
      getStorageSync: vi.fn((key) => session[key]), navigateTo: vi.fn(),
      setClipboardData: vi.fn(),
    };
    confirm.mockResolvedValue(true);
    listAllDialects.mockResolvedValue(dialects);
    request.get.mockImplementation(async (url) => {
      if (url === '/entries/7/') return { id: 7, status: 'reviewed', usage_dialect: dialects[0] };
      if (url === '/curation/') return { grants: [grant] };
      return { results: [], next: null };
    });
    request.post.mockResolvedValue({ id: 80 });
  });

  it('excludes self, ancestors and other trees without comparing names', () => {
    expect(service.strictDescendants(dialects, 1).map((item) => item.id)).toEqual([2, 3]);
    expect(service.strictDescendants(dialects, 2).map((item) => item.id)).toEqual([3]);
    expect(service.strictDescendants(dialects, null)).toEqual([]);
    expect(service.canNarrow({ grants: [grant] }, dialects[1], dialects)).toBe(true);
    expect(service.canNarrow({ grants: [{ ...grant, role: 'lexical_curator' }] }, dialects[0], dialects)).toBe(false);
    expect(service.canNarrow({ grants: [{ ...grant, dialect: dialects[1] }] }, dialects[0], dialects)).toBe(false);
    expect(service.canNarrow({ grants: [{ ...grant, is_active: false }] }, dialects[0], dialects)).toBe(false);
  });

  it.each([
    ['original_pronunciation', 'kiaⁿ2', '原读音'],
    ['original_writing', '落大雨', '原写法'],
    ['original_gloss', '雨突然下大', '原大意'],
  ])('includes %s in the final confirmation even without text or citation', async (field, value, label) => {
    const ctx = readyEntry();
    ctx.evidence = [{ id: 9, [field]: value }];
    confirm.mockResolvedValue(false);
    await ctx.submit();
    expect(confirm.mock.calls[0][0].content).toContain(`${label}：${value}`);
    expect(request.post).not.toHaveBeenCalled();
    expect(ctx.busy).toBe(false);
  });

  it('includes every original field and the citation without rewriting evidence', () => {
    expect(service.evidenceSummary({
      original_text: '原话', original_writing: '写法', original_pronunciation: '<b>kiaⁿ2</b>',
      original_gloss: '大意', citation: '第 2 页',
    })).toBe('原文：原话；原写法：写法；原读音：<b>kiaⁿ2</b>；原大意：大意；出处：第 2 页');
    expect(service.evidenceSummary({})).toBe('内容与出处均未提供');
  });

  it('distinguishes unscoped lexical grants from missing regional and legacy authority', () => {
    const snapshot = { status: 'captured', mode: 'grant', role: 'lexical_curator', dialect: null };
    expect(service.authorityLines(snapshot)).toEqual(['词条整理员', '词条整理授权（不限定地区）']);
    expect(service.authorityLines({ ...snapshot, role: 'regional_curator' })).toContain('地区待补充');
    expect(service.authorityLines({ ...snapshot, role: 'regional_curator', dialect: dialects[0] })).toContain('原范围');
    expect(service.authorityLines({ ...snapshot, mode: 'staff', role: 'staff' })).toEqual(['站点审核员', '站点审核权限']);
    expect(service.authorityLines(null)).toEqual(['旧记录未保存当时授权']);
  });

  it('clears cross-page selections on a full retry and refreshes the selector owner', async () => {
    const ctx = readyEntry();
    ctx.ownerId = 1;
    ctx.evidence.push({ id: 10, citation: '第二页证据' });
    ctx.selectedEvidence = [10];
    ctx.evidencePage = 2;
    ctx.entry = null;
    ctx.entryError = '网络错误';
    session = { id: 2, token: 'session-b' };
    await ctx.load();
    expect(ctx.ownerId).toBe(2);
    expect(ctx.selectedEvidence).toEqual([]);
    expect(ctx.submitError).toContain('重新选择');
    await ctx.submit();
    expect(confirm).not.toHaveBeenCalled();
    expect(request.post).not.toHaveBeenCalled();
  });

  it('blocks missing evidence before confirmation and POST', async () => {
    const ctx = readyEntry();
    ctx.selectedEvidence = [10];
    await ctx.submit();
    expect(ctx.submitError).toContain('重新加载并选择');
    expect(confirm).not.toHaveBeenCalled();
    expect(request.post).not.toHaveBeenCalled();
  });

  it('keeps selections across appended pages and blocks submitting during evidence loading', async () => {
    const ctx = readyEntry();
    let resolvePage;
    request.get.mockImplementationOnce(() => new Promise((resolve) => { resolvePage = resolve; }));
    const pending = ctx.loadEvidence(2);
    expect(ctx.canSubmit).toBe(false);
    ctx.toggleEvidence(9);
    await ctx.submit();
    expect(ctx.selectedEvidence).toEqual([9]);
    expect(confirm).not.toHaveBeenCalled();
    resolvePage({ results: [{ id: 10, citation: '第二页证据' }], next: null });
    await pending;
    ctx.toggleEvidence(10);
    expect(ctx.selectedEvidence).toEqual([9, 10]);
    confirm.mockResolvedValue(false);
    await ctx.submit();
    expect(confirm.mock.calls[0][0].content).toContain('出处：资料第 2 页');
    expect(confirm.mock.calls[0][0].content).toContain('出处：第二页证据');
  });

  it('does not refresh sources while a confirmation is pending', async () => {
    const ctx = readyEntry();
    let rejectConfirmation;
    confirm.mockImplementation(() => new Promise((resolve) => { rejectConfirmation = resolve; }));
    const pending = ctx.submit();
    await Promise.resolve();
    await ctx.loadEvidence(1);
    expect(request.get).not.toHaveBeenCalled();
    expect(ctx.selectedEvidence).toEqual([9]);
    rejectConfirmation(false);
    await pending;
  });

  it('keeps evidence pagination in the service and never requests an arbitrary next URL', async () => {
    await service.listEntryEvidence(7, 2);
    await service.listEntryActions(7, 3);
    expect(request.get).toHaveBeenCalledWith('/evidence-records/', { entry_id: 7, page: 2, page_size: 20 }, true, { loading: false });
    expect(request.get).toHaveBeenCalledWith('/curation/actions/', { entry_id: 7, page: 3, page_size: 20 }, true, { loading: false });
  });

  it('uses fresh owner-only staff information to enable a staff account with no grant', async () => {
    const ctx = readyEntry();
    request.get.mockImplementation(async (url) => {
      if (url === '/users/1') return { user: { id: 1, is_staff: true } };
      if (url === '/curation/') return { grants: [] };
      if (url === '/entries/7/') return ctx.entry;
      return { results: [], next: null };
    });
    await ctx.loadContext();
    expect(ctx.summary).toEqual({ grants: [], is_staff: true });
    expect(ctx.disabledReason).toBe('');
    await ctx.submit();
    expect(request.post).toHaveBeenCalledTimes(1);
    service.reviewSession.onHide.call(ctx);
    expect(ctx.summary).toBeNull();
  });

  it.each([
    ['ordinary account', { user: { id: 1, is_staff: false } }],
    ['public profile', { user: { id: 1 } }],
    ['different owner', { user: { id: 2, is_staff: true } }],
    ['non-boolean flag', { user: { id: 1, is_staff: 'true' } }],
  ])('does not treat an empty grant list as staff for %s', async (_, profile) => {
    const ctx = readyEntry();
    request.get.mockImplementation(async (url) => (
      url === '/users/1' ? profile : { grants: [], is_staff: true }
    ));
    await ctx.loadContext();
    expect(ctx.summary.is_staff).toBe(false);
    expect(ctx.canSubmit).toBe(false);
    await ctx.submit();
    expect(request.post).not.toHaveBeenCalled();
  });

  it('keeps revoked, expired and out-of-scope ordinary accounts blocked', () => {
    expect(service.canNarrow({ grants: [], is_staff: false }, dialects[0], dialects)).toBe(false);
    expect(service.canNarrow({ grants: [{ ...grant, is_active: false }], is_staff: false }, dialects[0], dialects)).toBe(false);
    expect(service.canNarrow({ grants: [{ ...grant, dialect: dialects[3] }], is_staff: false }, dialects[0], dialects)).toBe(false);
  });

  it('fails closed on staff lookup errors and discards staff results after switching accounts', async () => {
    const ctx = readyEntry();
    request.get.mockImplementation(async (url) => {
      if (url === '/users/1') throw { statusCode: 0 };
      return { grants: [] };
    });
    await ctx.loadContext();
    expect(ctx.summary.is_staff).toBe(false);
    expect(ctx.contextError).toContain('无法核对站点审核权限');
    let resolveProfile;
    request.get.mockImplementation(async (url) => (
      url === '/users/1' ? new Promise((resolve) => { resolveProfile = resolve; }) : { grants: [] }
    ));
    const pending = ctx.loadContext();
    session = { id: 2, token: 'session-b' };
    service.reviewSession.onHide.call(ctx);
    resolveProfile({ user: { id: 1, is_staff: true } });
    await pending;
    expect(ctx.summary).toBeNull();
  });

  it.each(['/', '/guantou-preview/'])('copies an action URL with H5 base %s and only the action ID', (base) => {
    vi.stubEnv('BASE_URL', base);
    const ctx = context(ActionDetail, { id: 80 });
    ctx.copyLink();
    expect(uni.setClipboardData).toHaveBeenCalledWith({
      data: `${window.location.origin}${base}pages/curation/action-detail?id=80`,
    });
  });

  it.each([
    ['/', '/pages/curation/action-detail', '/pages/curation/action-detail'],
    ['/guantou-preview/', '/guantou-preview/pages/curation/action-detail', '/pages/curation/action-detail'],
    ['/guantou-preview/', '/guantou-preview/', '/'],
    ['/guantou-preview/', '/guantou-preview', '/'],
    ['/guantou-preview/', '/guantou-preview-other/pages/curation/action-detail', '/guantou-preview-other/pages/curation/action-detail'],
    ['/guantou-preview/', '/guantou-preview/unknown', '/unknown'],
  ])('checks application routes within mount %s for %s', (base, pathname, expected) => {
    expect(appRoutePath(pathname, base)).toBe(expected);
  });

  it('blocks repeated clicks while confirming and posts one semantic action with a 201 requirement', async () => {
    let accept;
    confirm.mockImplementation(() => new Promise((resolve) => { accept = resolve; }));
    const ctx = readyEntry();
    const pending = ctx.submit();
    await Promise.resolve();
    await ctx.submit();
    expect(confirm).toHaveBeenCalledTimes(1);
    accept(true);
    await pending;
    expect(request.post).toHaveBeenCalledTimes(1);
    expect(request.post).toHaveBeenCalledWith('/curation/actions/', {
      action_type: 'narrow_scope', target_type: 'entry', target_id: 7,
      evidence_ids: [9], reason: '依据地方材料修正', changes: { dialect_id: 2 },
    }, true, { loading: false, expectedStatus: 201 });
    expect(uni.navigateTo).toHaveBeenCalledWith({ url: '/pages/curation/action-detail?id=80&entry_id=7' });
  });

  it('preserves the draft on rejection and does not post when validation or confirmation fails', async () => {
    const ctx = readyEntry();
    ctx.$refs.form.validate.mockResolvedValue(false);
    await ctx.submit();
    expect(request.post).not.toHaveBeenCalled();
    ctx.$refs.form.validate.mockResolvedValue(true);
    confirm.mockResolvedValue(false);
    await ctx.submit();
    expect(request.post).not.toHaveBeenCalled();
    confirm.mockResolvedValue(true);
    request.post.mockRejectedValue({ statusCode: 403 });
    await ctx.submit();
    expect(ctx.form.reason).toBe('依据地方材料修正');
    expect(ctx.selectedEvidence).toEqual([9]);
    expect(ctx.submitError).toContain('不允许');
    expect(uni.navigateTo).not.toHaveBeenCalled();
  });

  it('requires a fresh confirmation when the object changed before POST', async () => {
    const ctx = readyEntry();
    request.get.mockResolvedValue({ id: 7, status: 'reviewed', usage_dialect: dialects[1] });
    await ctx.submit();
    expect(request.post).not.toHaveBeenCalled();
    expect(ctx.entry.usage_dialect.id).toBe(2);
    expect(ctx.target).toBeUndefined();
    expect(ctx.submitError).toContain('已被修改');
  });

  it('does not retry an unknown POST result and requires explicit reconciliation', async () => {
    const ctx = readyEntry();
    request.post.mockRejectedValue({ statusCode: 0, message: 'timeout' });
    await ctx.submit();
    await ctx.submit();
    expect(request.post).toHaveBeenCalledTimes(1);
    expect(ctx.unknownResult).toBe(true);
    expect(ctx.form.reason).toBe('依据地方材料修正');
    await ctx.reconcile();
    expect(ctx.unknownResult).toBe(false);
    expect(request.post).toHaveBeenCalledTimes(1);
  });

  it('keeps an unknown result locked while another history request is still pending', async () => {
    const ctx = readyEntry();
    ctx.unknownResult = true;
    ctx.historyLoading = true;
    await ctx.reconcile();
    expect(ctx.unknownResult).toBe(true);
    expect(request.get).not.toHaveBeenCalled();
  });

  it('loads sources and history even when the current grant summary is forbidden', async () => {
    const ctx = context(EntryReview, { id: 7 });
    request.get.mockImplementation(async (url) => {
      if (url === '/curation/') throw { statusCode: 403 };
      if (url === '/entries/7/') return { id: 7, usage_dialect: dialects[0] };
      return { results: [{ id: 80 }], next: null };
    });
    await ctx.load();
    expect(ctx.history).toEqual([{ id: 80 }]);
    expect(ctx.evidence).toEqual([{ id: 80 }]);
    expect(ctx.contextError).toContain('不允许');
    expect(ctx.contextRetryable).toBe(false);
    expect(ctx.entryError).toBe('');
  });

  it('lets an eligible curator recover from a temporary dialect-context error', async () => {
    const ctx = readyEntry();
    listAllDialects.mockRejectedValueOnce({ statusCode: 503 });

    await ctx.loadContext();
    expect(ctx.contextRetryable).toBe(true);
    expect(ctx.scopeToolsVisible).toBe(false);

    await ctx.loadContext();
    expect(ctx.contextRetryable).toBe(false);
    expect(ctx.scopeToolsVisible).toBe(true);
  });

  it('loads public entry and sources for guests without history or editor context requests', async () => {
    session = {};
    const ctx = context(EntryReview, { id: 7 });

    await ctx.load();

    expect(request.get.mock.calls.map(([url]) => url)).toEqual([
      '/entries/7/', '/evidence-records/',
    ]);
    expect(listAllDialects).not.toHaveBeenCalled();
    expect(ctx.scopeToolsVisible).toBe(false);
  });

  it('keeps the tools collapsed until an eligible curator opens them', () => {
    const ctx = readyEntry();
    ctx.scopeToolsOpen = false;
    expect(ctx.scopeToolsVisible).toBe(false);
    expect(ctx.canSubmit).toBe(false);

    ctx.toggleScopeTools();
    expect(ctx.scopeToolsVisible).toBe(true);
    expect(ctx.canSubmit).toBe(true);

    ctx.summary = { grants: [] };
    expect(ctx.scopeToolsVisible).toBe(false);
    expect(ctx.canSubmit).toBe(false);
  });

  it('clears later-page selections on a full source reload', async () => {
    const ctx = readyEntry();
    ctx.evidencePage = 2;
    ctx.selectedEvidence = [10];

    await ctx.loadEvidence(1);

    expect(ctx.selectedEvidence).toEqual([]);
    expect(ctx.submitError).toBe('来源已重新加载，请重新选择依据');
  });

  it('retains the failed next page number for retry and clears records after access denial', async () => {
    const ctx = readyEntry();
    ctx.evidenceNext = true;
    request.get.mockRejectedValueOnce({ statusCode: 0 });
    await ctx.loadEvidence(2);
    expect(ctx.evidenceRetryPage).toBe(2);
    expect(ctx.evidencePage).toBe(1);
    request.get.mockResolvedValueOnce({ results: [{ id: 10 }], next: null });
    await ctx.loadEvidence(ctx.evidenceRetryPage);
    expect(ctx.evidence.map((item) => item.id)).toEqual([9, 10]);
    request.get.mockRejectedValueOnce({ statusCode: 403 });
    await ctx.loadEvidence(3);
    expect(ctx.evidence).toEqual([]);
    expect(ctx.selectedEvidence).toEqual([]);
  });

  it('discards pending responses from another account and clears drafts on hide', async () => {
    let resolve;
    request.get.mockImplementation(() => new Promise((done) => { resolve = done; }));
    const ctx = readyEntry();
    const pending = ctx.loadHistory(1);
    service.reviewSession.onHide.call(ctx);
    session = { id: 2, token: 'session-b' };
    resolve({ results: [{ id: 123 }], next: null });
    await pending;
    expect(ctx.history).toEqual([]);
    expect(ctx.evidence).toEqual([]);
    expect(ctx.form.reason).toBe('');
    expect(ctx.summary).toBeNull();
  });

  it('purges already rendered history after a different browser tab changes the account', () => {
    const ctx = readyEntry();
    ctx.history = [{ id: 123, reason: 'A 的记录' }];
    service.reviewSession.mounted.call(ctx);
    session = { id: 2, token: 'session-b' };
    window.dispatchEvent(new StorageEvent('storage', { key: 'token' }));
    expect(ctx.history).toEqual([]);
    expect(ctx.evidence).toEqual([]);
    expect(ctx.form.reason).toBe('');
    expect(ctx.entryError).toContain('账号已变更');
    expect(ctx.ownerId).toBe(2);
    service.reviewSession.beforeUnmount.call(ctx);
  });

  it('uses the guest selector namespace on logout', () => {
    const ctx = readyEntry();
    ctx.ownerId = 1;
    session = {};
    service.reviewSession.methods.clearReview.call(ctx);
    ctx.sessionChanged();
    expect(ctx.ownerId).toBe('guest');
  });

  it('opens own history without requesting the curator summary or hidden evidence IDs', async () => {
    const ctx = context(ActionDetail, { id: 80 });
    request.get.mockImplementation(async (url) => {
      if (url === '/curation/actions/80/') return {
        id: 80, target_type: 'entry', target_id: 7, actor: { id: 1 }, grant: null,
        evidence_ids: [9], authority_snapshot: { status: 'unavailable', reason: 'legacy_record' },
      };
      throw { statusCode: 404 };
    });
    await ctx.load();
    expect(ctx.action.id).toBe(80);
    expect(request.get.mock.calls.map(([url]) => url)).toEqual(['/curation/actions/80/', '/evidence-records/9/']);
    expect(ctx.sources[0].source).toBeNull();
    expect(ctx.sources[0].error).toBe('记录不存在或你无权读取');
    expect(service.authorityLines(ctx.action.authority_snapshot)).toEqual(['旧记录未保存当时授权']);
    ctx.openHistory();
    expect(uni.navigateTo).toHaveBeenCalledWith({ url: '/pages/curation/entry-review?entry_id=7' });
  });

  it('keeps recording and entry material routes distinct', () => {
    Workbench.methods.openMaterial({ target_type: 'recording', id: 5 });
    Workbench.methods.openMaterial({ target_type: 'entry', id: 8 });
    expect(uni.navigateTo).toHaveBeenNthCalledWith(1, { url: '/pages/recordings/details?id=5' });
    expect(uni.navigateTo).toHaveBeenNthCalledWith(2, { url: '/pages/curation/entry-review?entry_id=8' });
  });
});
