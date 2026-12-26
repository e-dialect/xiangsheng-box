import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils';
import {
  afterEach,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from 'vitest';

vi.mock('@/services/entryRecording', () => ({
  dialectLabel: (dialect) => dialect?.name || '',
  entryTitle: (entry) => entry?.display_writing || '待整理词条',
  getMyContributionHistory: vi.fn(),
  getRecording: vi.fn(),
  listEntryBookmarks: vi.fn(),
  listRecordings: vi.fn(),
  pageResults: (response) => response?.results || response || [],
  unbookmarkEntry: vi.fn(),
}));
vi.mock('@/services/feedback', () => ({ notify: vi.fn(), notifySuccess: vi.fn() }));
vi.mock('@/services/navigation', async (importOriginal) => ({
  ...(await importOriginal()),
  goEntryDetail: vi.fn(),
  goRecordingDetail: vi.fn(),
  goRecord: vi.fn(),
  goSearch: vi.fn(),
}));

enableAutoUnmount(afterEach);

const archive = await import('@/services/entryRecording');
const session = await import('@/services/session');
const { notify, notifySuccess } = await import('@/services/feedback');
const { goEntryDetail, goRecordingDetail } = await import('@/services/navigation');
const { default: BookmarksPage } = await import('@/pages/users/bookmarks.vue');
const { default: ContributionsPage } = await import('@/pages/users/contributions.vue');

const entry = {
  id: 21,
  display_writing: '雨势突然变大、来得又急又密的一种很长的方言说法',
  summary: '形容阵雨忽然变得猛烈。',
  usage_dialect: { id: 3, name: '莆仙方言' },
  status: 'published',
  recording_count: 3,
  evidence_count: 2,
};

const stubs = {
  PageShell: { template: '<main><slot /></main>' },
  BaseButton: {
    emits: ['click'],
    props: ['text', 'disabled', 'loading'],
    template: '<button :disabled="disabled" @click="$emit(\'click\')">{{ text }}</button>',
  },
  BaseLoading: true,
  DialectLabel: { props: ['dialect'], template: '<span>{{ dialect.name }}</span>' },
  EmptyState: true,
};

function mountPage(component) {
  return mount(component, { global: { stubs } });
}

describe('personal contribution and bookmark archives', () => {
  it('opens a contributed recording even when it has no linked entry', async () => {
    const wrapper = mountPage(ContributionsPage);
    wrapper.vm.history = {
      summary: {},
      recent_activity: [{
        kind: 'recording', target_id: 55, label: '尚待整理的乡音', created_at: '2026-09-06',
      }],
    };
    wrapper.vm.loading = false;
    await wrapper.vm.$nextTick();
    await wrapper.get('.activity-row button').trigger('click');
    expect(goRecordingDetail).toHaveBeenCalledWith(55);
    expect(goRecordingDetail).toHaveBeenCalledTimes(1);
    await wrapper.get('.activity-label').trigger('click');
    expect(goRecordingDetail).toHaveBeenCalledTimes(2);
  });

  beforeEach(() => {
    vi.clearAllMocks();
    archive.getMyContributionHistory.mockResolvedValue({
      summary: {
        recordings: 12,
        evidence: 7,
        revisions: 4,
        dialects: 2,
      },
      dialect_footprint: [{
        dialect: { id: 3, name: '莆仙方言' },
        contribution_count: 14,
      }],
      recent_activity: [{
        kind: 'recording',
        target_id: 11,
        label: '表示雨忽然下得很大、来得很急的一个很长的说法',
        created_at: '2026-09-04T10:00:00Z',
      }],
    });
    archive.listEntryBookmarks.mockResolvedValue({ results: [entry] });
    archive.listRecordings.mockResolvedValue({ results: [], next: null });
    archive.getRecording.mockResolvedValue({});
    archive.unbookmarkEntry.mockResolvedValue({ bookmarked: false });
  });

  it('links my listening feedback to the clip without mixing it with evidence', async () => {
    archive.getMyContributionHistory.mockResolvedValueOnce({
      recent_activity: [{
        kind: 'usage_signal', target_id: 123, label: '示例词 · 读音略不同', created_at: '2026-09-11',
      }],
    });
    const wrapper = mountPage(ContributionsPage);
    await wrapper.vm.load();
    expect(wrapper.text()).toContain('乡音反馈');
    await wrapper.get('.activity-label').trigger('click');
    expect(goRecordingDetail).toHaveBeenCalledWith(123);
  });

  it('keeps contribution counts secondary to a readable activity archive', async () => {
    const wrapper = mountPage(ContributionsPage);

    await wrapper.vm.load();

    expect(wrapper.vm.metrics.map((item) => item.label)).toEqual([
      '录音', '补证', '修订', '地区足迹',
    ]);
    expect(wrapper.text()).toContain('最近参与');
    expect(wrapper.text()).toContain('录音投稿状态');
    expect(wrapper.text()).toContain('查看录音详情');
    expect(wrapper.text()).toContain('表示雨忽然下得很大、来得很急的一个很长的说法');
    expect(wrapper.text()).not.toContain('积分');
    expect(wrapper.text()).not.toContain('权威等级');
  });

  it('loads V2 recording submissions on demand, highlights rejected reasons with direct re-record CTA, and clears on hide or account switch', async () => {
    let activeToken = 'owner-token-7';
    vi.stubGlobal('uni', {
      getStorageSync: vi.fn((key) => (key === 'token' ? activeToken : '7')),
    });
    const viewer = vi.spyOn(session, 'readAppSession').mockReturnValue({ id: '7' });
    archive.listRecordings.mockResolvedValueOnce({
      results: [
        {
          id: 301,
          media_id: '00000000-0000-4000-8000-000000000301',
          status: 'rejected',
          original_gloss: '需要补录的乡音',
        },
        {
          id: 302,
          media_id: '00000000-0000-4000-8000-000000000302',
          status: 'published',
          visibility: true,
          original_gloss: '已经公开的乡音',
        },
      ],
      next: null,
    });
    archive.getRecording.mockResolvedValueOnce({
      id: 301,
      status: 'rejected',
      review_reason: '录音杂音明显，请重新录制',
    });

    try {
      const wrapper = mountPage(ContributionsPage);
      ContributionsPage.onShow.call(wrapper.vm);
      await wrapper.vm.load();
      await flushPromises();

      const viewSubmissionsBtn = wrapper.findAll('button')
        .find((btn) => btn.text() === '查看录音投稿状态');
      expect(viewSubmissionsBtn).toBeTruthy();
      await viewSubmissionsBtn.trigger('click');
      await flushPromises();

      expect(archive.listRecordings).toHaveBeenCalledWith({ mine: true, page: 1 });
      expect(archive.getRecording).toHaveBeenCalledWith(301);
      expect(wrapper.text()).toContain('已退回');
      expect(wrapper.text()).toContain('退回原因 · 录音杂音明显，请重新录制');
      expect(wrapper.text()).not.toContain('积分');
      expect(wrapper.text()).not.toContain('权威等级');

      const fixButton = wrapper.findAll('button').find((btn) => btn.text() === '去重录修改');
      expect(fixButton).toBeTruthy();
      await fixButton.trigger('click');
      expect(goRecordingDetail).toHaveBeenCalledWith(301);

      const pubDetailButton = wrapper.findAll('.submission-card')[1]
        .findAll('button')
        .find((btn) => btn.text() === '查看录音详情');
      expect(pubDetailButton).toBeTruthy();
      await pubDetailButton.trigger('click');
      expect(goRecordingDetail).toHaveBeenCalledWith(302);

      // Account switch via storage event clears stale submissions immediately
      viewer.mockReturnValue({ id: '' });
      activeToken = '';
      window.dispatchEvent(new StorageEvent('storage', { key: 'id' }));
      await flushPromises();
      expect(wrapper.vm.history).toEqual({});
      expect(wrapper.vm.submissions).toBeNull();

      // Reload then verify onHide clears private state
      viewer.mockReturnValue({ id: '7' });
      activeToken = 'owner-token-7';
      archive.listRecordings.mockResolvedValueOnce({
        results: [{
          id: 303,
          media_id: 'm3',
          status: 'draft',
          original_gloss: '待审录音',
        }],
        next: null,
      });
      await wrapper.vm.load();
      await wrapper.vm.loadSubmissions(1);
      await flushPromises();
      expect(wrapper.vm.submissions).toHaveLength(1);

      ContributionsPage.onHide.call(wrapper.vm);
      expect(wrapper.vm.history).toEqual({});
      expect(wrapper.vm.submissions).toBeNull();
    } finally {
      viewer.mockRestore();
      vi.unstubAllGlobals();
    }
  });

  it.each([
    [7, true],
    ['8', false],
    ['', false],
  ])('keeps history only for the original viewer after renewal to %s', async (id, sameOwner) => {
    const wrapper = mountPage(ContributionsPage);
    const viewer = vi.spyOn(session, 'readAppSession').mockReturnValue({ id: '7' });
    try {
      const request = wrapper.vm.load();
      viewer.mockReturnValue({ id });
      await request;
      if (sameOwner) {
        expect(wrapper.vm.loading).toBe(false);
        expect(wrapper.vm.history.summary.recordings).toBe(12);
      } else {
        expect(wrapper.vm.history).toEqual({});
      }
    } finally {
      viewer.mockRestore();
    }
  });

  it('clears stale contribution data when the archive request fails', async () => {
    archive.getMyContributionHistory.mockRejectedValueOnce(new Error('履历服务不可用'));
    const wrapper = mountPage(ContributionsPage);
    wrapper.vm.history = { recent_activity: [{ target_id: 99 }] };

    await wrapper.vm.load();

    expect(wrapper.vm.error).toBe('履历服务不可用');
    expect(wrapper.vm.history).toEqual({});
  });

  it('ignores an outdated history response without wiping fresh history or submissions from a newer load', async () => {
    let resolveFirstHistory;
    archive.getMyContributionHistory
      .mockImplementationOnce(() => new Promise((resolve) => {
        resolveFirstHistory = resolve;
      }))
      .mockResolvedValueOnce({
        summary: {
          recordings: 9,
          evidence: 2,
          revisions: 1,
          dialects: 1,
        },
        dialect_footprint: [],
        recent_activity: [{
          kind: 'recording',
          target_id: 88,
          label: '新一轮加载出的乡音',
          created_at: '2026-12-26T00:00:00Z',
        }],
      });
    archive.listRecordings
      .mockResolvedValueOnce({
        results: [{
          id: 88,
          media_id: 'm88',
          status: 'draft',
          original_gloss: '新一轮投稿',
        }],
        next: null,
      });

    const wrapper = mountPage(ContributionsPage);
    const staleLoad = wrapper.vm.load();
    await wrapper.vm.load();
    await wrapper.vm.loadSubmissions(1);
    await flushPromises();

    expect(wrapper.vm.history.summary.recordings).toBe(9);
    expect(wrapper.vm.submissions).toHaveLength(1);

    resolveFirstHistory({
      summary: {
        recordings: 1,
        evidence: 0,
        revisions: 0,
        dialects: 0,
      },
    });
    await staleLoad;
    await flushPromises();

    expect(wrapper.vm.history.summary.recordings).toBe(9);
    expect(wrapper.vm.submissions).toHaveLength(1);
    expect(wrapper.vm.submissions[0].original_gloss).toBe('新一轮投稿');
  });

  it('shows bookmark metadata without squeezing a long entry title into the actions', async () => {
    const wrapper = mountPage(BookmarksPage);

    await wrapper.vm.load();

    expect(wrapper.findAll('.bookmark-card')).toHaveLength(1);
    expect(wrapper.text()).toContain(entry.display_writing);
    expect(wrapper.text()).toContain('3 段录音');
    expect(wrapper.text()).toContain('2 份依据');
    await wrapper.get('.bookmark-card__actions').trigger('click');
    expect(goEntryDetail).not.toHaveBeenCalled();
    await wrapper.get('.bookmark-card__summary').trigger('click');
    expect(goEntryDetail).toHaveBeenCalledWith(21);
  });

  it('refreshes the count and rows when returning from detail', async () => {
    const wrapper = mountPage(BookmarksPage);
    await wrapper.vm.load();
    expect(wrapper.vm.statusLabel('reviewed')).toBe('已整理');
    archive.listEntryBookmarks.mockResolvedValueOnce({ count: 0, results: [] });
    BookmarksPage.onShow.call(wrapper.vm);
    await flushPromises();
    expect(wrapper.vm.entries).toEqual([]);
    expect(wrapper.vm.total).toBe(0);
  });

  it('retains the second loaded page when returning from detail', async () => {
    const second = { ...entry, id: 22 };
    const wrapper = mountPage(BookmarksPage);
    for (let round = 0; round < 2; round += 1) {
      archive.listEntryBookmarks.mockResolvedValueOnce({ count: 2, results: [entry], next: 'page2' })
        .mockResolvedValueOnce({ count: 2, results: [second], next: null });
    }
    await wrapper.vm.load();
    await wrapper.vm.load(true);
    BookmarksPage.onShow.call(wrapper.vm);
    await flushPromises();
    expect(wrapper.vm.entries).toEqual([entry, second]);
    expect(wrapper.vm.page).toBe(2);
  });

  it.each([false, true])('defers a resume refresh until deletion settles (failure: %s)', async (fails) => {
    const wrapper = mountPage(BookmarksPage);
    await wrapper.vm.load();
    let finishRemoval;
    archive.unbookmarkEntry.mockImplementationOnce(() => new Promise((done, fail) => {
      finishRemoval = () => (fails ? fail(new Error('offline')) : done());
    }));
    archive.listEntryBookmarks.mockResolvedValueOnce({
      count: fails ? 1 : 0, results: fails ? [entry] : [],
    });
    const pending = wrapper.vm.remove(entry.id);
    BookmarksPage.onShow.call(wrapper.vm);
    BookmarksPage.onShow.call(wrapper.vm);
    expect(archive.listEntryBookmarks).toHaveBeenCalledTimes(1);
    finishRemoval();
    await pending;
    await flushPromises();
    expect(archive.listEntryBookmarks).toHaveBeenCalledTimes(2);
    expect(wrapper.vm.entries).toEqual(fails ? [entry] : []);
    expect(wrapper.vm.total).toBe(fails ? 1 : 0);
  });

  it('removes a bookmark only after the request succeeds', async () => {
    const wrapper = mountPage(BookmarksPage);
    await wrapper.vm.load();

    await wrapper.vm.remove(entry.id);

    expect(archive.unbookmarkEntry).toHaveBeenCalledWith(21);
    expect(wrapper.vm.entries).toEqual([]);
    expect(notifySuccess).toHaveBeenCalledWith('已移出收藏');
    expect(wrapper.vm.removingId).toBeNull();
  });

  it('keeps the bookmark visible and explains a removal failure', async () => {
    archive.unbookmarkEntry.mockRejectedValueOnce(new Error('网络中断'));
    const wrapper = mountPage(BookmarksPage);
    await wrapper.vm.load();

    await wrapper.vm.remove(entry.id);

    expect(wrapper.vm.entries).toEqual([entry]);
    expect(notify).toHaveBeenCalledWith({ title: '网络中断' });
    expect(wrapper.vm.removingId).toBeNull();
  });

  it('restarts pagination after removing a bookmark from a partial list', async () => {
    const remaining = { ...entry, id: 22 };
    archive.listEntryBookmarks
      .mockResolvedValueOnce({ count: 2, results: [entry], next: '/entries/bookmarks/?page=2' })
      .mockResolvedValueOnce({ count: 1, results: [remaining], next: null });
    const wrapper = mountPage(BookmarksPage);
    await wrapper.vm.load();

    await wrapper.vm.remove(entry.id);

    expect(archive.listEntryBookmarks.mock.calls).toEqual([[{ page: 1 }], [{ page: 1 }]]);
    expect(wrapper.vm.entries).toEqual([remaining]);
    expect(wrapper.vm.total).toBe(1);
  });

  it('preserves remaining cards and freezes offsets until rebuilding succeeds', async () => {
    const remaining = { ...entry, id: 22 };
    archive.listEntryBookmarks
      .mockResolvedValueOnce({ count: 3, results: [entry, remaining], next: 'page2' })
      .mockRejectedValueOnce(new Error('offline'))
      .mockResolvedValueOnce({ count: 2, results: [remaining, remaining], next: 'page2' })
      .mockResolvedValueOnce({ count: 2, results: [{ ...entry, id: 23 }], next: null });
    const wrapper = mountPage(BookmarksPage);
    await wrapper.setData({ appliedSearch: '雨', keyword: '未提交' });
    await wrapper.vm.load();
    await wrapper.vm.remove(entry.id);
    expect(wrapper.vm.entries).toEqual([remaining]);
    expect(wrapper.findAll('.bookmark-card')).toHaveLength(1);
    expect(wrapper.text()).toContain('重新加载收藏列表');
    expect(wrapper.text()).toContain('列表暂时刷新失败');
    expect(wrapper.vm.refreshRequired).toBe(true);
    await wrapper.vm.load(true);
    expect(archive.listEntryBookmarks).toHaveBeenCalledTimes(2);
    await wrapper.vm.load(false, true);
    expect(wrapper.vm.entries).toEqual([remaining]);
    expect(wrapper.vm.refreshRequired).toBe(false);
    await wrapper.vm.load(true);
    expect(archive.listEntryBookmarks.mock.calls.map(([params]) => params)).toEqual([
      { page: 1, search: '雨' }, { page: 1, search: '雨' },
      { page: 1, search: '雨' }, { page: 2, search: '雨' },
    ]);
    expect(archive.unbookmarkEntry).toHaveBeenCalledTimes(1);
  });

  it('keeps rebuild recovery available after the last visible card is removed', async () => {
    const remaining = { ...entry, id: 22 };
    archive.listEntryBookmarks
      .mockResolvedValueOnce({ count: 3, results: [entry, remaining], next: 'page2' })
      .mockRejectedValueOnce(new Error('offline'))
      .mockRejectedValueOnce(new Error('still offline'));
    const wrapper = mountPage(BookmarksPage);
    await wrapper.vm.load();
    await wrapper.vm.remove(entry.id);
    await wrapper.vm.remove(remaining.id);
    expect(wrapper.vm.entries).toEqual([]);
    expect(wrapper.vm.refreshRequired).toBe(true);
    expect(wrapper.text()).toContain('重新加载收藏列表');
    expect(wrapper.text()).toContain('列表暂时刷新失败');
    expect(wrapper.vm.next).toBe(false);
    await wrapper.vm.load(true);
    expect(archive.listEntryBookmarks).toHaveBeenCalledTimes(3);
    expect(archive.unbookmarkEntry.mock.calls).toEqual([[21], [22]]);
  });

  it('serializes retries and removals while a rebuild is pending', async () => {
    archive.listEntryBookmarks
      .mockResolvedValueOnce({ count: 2, results: [entry], next: 'page2' });
    const wrapper = mountPage(BookmarksPage);
    await wrapper.vm.load();
    let resolve;
    archive.listEntryBookmarks.mockImplementationOnce(() => new Promise((done) => {
      resolve = done;
    }));
    const removal = wrapper.vm.remove(entry.id);
    await Promise.resolve();
    await wrapper.vm.load(false, true);
    await wrapper.vm.remove(entry.id);
    await wrapper.vm.submitSearch();
    expect(archive.listEntryBookmarks).toHaveBeenCalledTimes(2);
    expect(archive.unbookmarkEntry).toHaveBeenCalledTimes(1);
    resolve({ count: 1, results: [{ ...entry, id: 22 }], next: null });
    await removal;
    expect(wrapper.vm.entries.map((item) => item.id)).toEqual([22]);
    expect(wrapper.vm.refreshRequired).toBe(false);
  });
});
