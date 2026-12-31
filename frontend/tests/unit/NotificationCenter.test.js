import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import { hydrateAppSessionFromStorage } from '@/services/session';
import { requireAuth } from '@/services/authGuard';
import { syncContentShareMenu } from '@/services/contentShare';
import {
  registerPaneFrame, removePaneFrame, resizeLayout, setLayoutMode,
} from '@/services/layoutState';
import { openPage, ROUTES } from '@/services/navigation';

import NotificationCenter from '@/pages/mails/index.vue';
import MailDetailsPage from '@/pages/mails/details.vue';
import BaseButton from '@/components/BaseButton.vue';
import { getMailDetails, listNotifications, markNotificationsRead } from '@/services/mail';
import { resolveNotificationTarget } from '@/pages/mails/services/mailSequence';

vi.mock('@/services/authGuard', () => ({ requireAuth: vi.fn() }));
vi.mock('@/services/contentShare', () => ({ syncContentShareMenu: vi.fn() }));
enableAutoUnmount(afterEach);
let owner;

vi.mock('@/services/mail', () => ({
  getMailDetails: vi.fn(),
  listNotifications: vi.fn(),
  markNotificationsRead: vi.fn(),
}));

const notification = {
  id: 12,
  title: '词条有新补证',
  content: '很有意思',
  unread: true,
  time: '2026-08-11 10:00:00',
  to: { id: 1, nickname: '收件者' },
  from: { id: 2, avatar: '/avatar.png', nickname: '乡音朋友' },
  target: { type: 'entry', id: 9, url: '/pages/entries/details?id=9' },
};

async function mountCenter(options = {}) {
  const wrapper = mount(NotificationCenter, {
    global: {
      stubs: {
        PageShell: { template: '<main><slot name="before" /><slot /></main>' },
        'scroll-view': { template: '<div><slot /></div>' },
      },
    },
  });
  NotificationCenter.onLoad.call(wrapper.vm, options);
  NotificationCenter.onShow.call(wrapper.vm);
  await flushPromises();
  return wrapper;
}

describe('notification center', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listNotifications.mockResolvedValue({
      notifications: [notification],
      page: 1,
      pages: 1,
      total: 1,
      unread_count: 1,
    });
    markNotificationsRead.mockResolvedValue({});
    owner = '1';
    globalThis.getCurrentPages = vi.fn(() => []);
    globalThis.uni = {
      navigateTo: vi.fn(),
      redirectTo: vi.fn(),
      setStorageSync: vi.fn(),
      showToast: vi.fn(),
      getStorageSync: (key) => (key === 'id' ? owner : 'opaque-test-token'),
    };
    setLayoutMode('auto');
    resizeLayout(390);
    hydrateAppSessionFromStorage();
  });

  it('renders localized pagination states without an implicit component', async () => {
    const wrapper = await mountCenter();
    wrapper.vm.notifications = [notification];
    wrapper.vm.loadStatus = 'more';
    await wrapper.vm.$nextTick();
    expect(wrapper.find('.pagination-status').text()).toBe('上拉继续加载');

    wrapper.vm.loadStatus = 'noMore';
    await wrapper.vm.$nextTick();
    expect(wrapper.find('.pagination-status').text()).toBe('没有更多消息了');
  });

  it('loads notifications with the selected unread filter', async () => {
    const wrapper = await mountCenter();
    wrapper.vm.filter = 'unread';
    await wrapper.vm.refresh();

    expect(listNotifications).toHaveBeenCalledWith({
      page: 1,
      pageSize: 20,
      unread: true,
    }, expect.any(Object));
    expect(wrapper.text()).toContain('词条有新补证');
    expect(wrapper.get('[role="status"]').text()).toBe('已加载 1 条未读消息');
    expect(wrapper.vm.headerActionText).toBe('全部已读');
    expect(wrapper.vm.senderInitial(notification)).toBe('乡');
  });

  it('renders every filter including review through BaseButton and sends grouped verbs', async () => {
    const wrapper = await mountCenter();
    const filters = wrapper.get('.filters').findAllComponents(BaseButton);

    expect(filters).toHaveLength(6);
    expect(filters.map((filter) => filter.text())).toEqual([
      '全部',
      '未读 1',
      '审核',
      '回复',
      '点赞',
      '收藏',
    ]);

    wrapper.vm.setFilter('curation.review');
    await flushPromises();

    expect(listNotifications).toHaveBeenLastCalledWith({
      page: 1,
      pageSize: 20,
      verb: 'curation.review',
    }, expect.any(Object));

    wrapper.vm.setFilter('reply');
    await flushPromises();

    expect(listNotifications).toHaveBeenLastCalledWith({
      page: 1,
      pageSize: 20,
      verb: 'entry.comment,entry.reply,recording.comment,recording.reply',
    }, expect.any(Object));
  });

  it('preserves global unread_count and mark-all button across tabs without local unread rows', async () => {
    const wrapper = await mountCenter();
    listNotifications.mockResolvedValueOnce({
      notifications: [{ ...notification, id: 55, unread: false }],
      page: 1,
      pages: 1,
      total: 1,
      unread_count: 3,
    });

    wrapper.vm.setFilter('like');
    await flushPromises();

    expect(wrapper.vm.unreadCount).toBe(3);
    expect(wrapper.vm.headerActionText).toBe('全部已读');
    expect(wrapper.get('[role="status"]').text()).toBe('已加载 1 条点赞消息 · 另有 3 条未读');

    await wrapper.vm.markAllRead();
    await flushPromises();

    expect(markNotificationsRead).toHaveBeenCalledWith(null, expect.any(Object));
    expect(wrapper.vm.unreadCount).toBe(0);
    expect(wrapper.vm.headerActionText).toBe('');
  });

  it('renders structured review statuses, action copy, and inline expand/collapse without navigating', async () => {
    const longReason = '这段录音前半段背景杂音较明显，且发音人授权声明尚未勾选同意来源；请在安静环境下重新录制并补充发音人说明后再次提交审核。';
    const rejectedRecording = {
      ...notification,
      id: 31,
      verb: 'curation.review',
      title: '整理审核结果',
      content: '你的录音暂未进入公开列表',
      target: { type: 'recording', id: 18, url: '/pages/recordings/details?id=18' },
      review: { status: 'rejected', reason: longReason },
    };
    const publishedRecording = {
      ...notification,
      id: 32,
      unread: false,
      verb: 'curation.review',
      title: '整理审核结果',
      content: '录音已完成核对',
      target: { type: 'recording', id: 19, url: '/pages/recordings/details?id=19' },
      review: { status: 'published', reason: '' },
    };
    const reviewedEntry = {
      ...notification,
      id: 33,
      unread: false,
      verb: 'curation.review',
      title: '整理审核结果',
      content: '词条结构已整理',
      target: { type: 'entry', id: 20, url: '/pages/entries/details?id=20' },
      review: { status: 'reviewed', reason: '' },
    };
    listNotifications.mockResolvedValueOnce({
      notifications: [rejectedRecording, publishedRecording, reviewedEntry],
      page: 1,
      pages: 1,
      total: 3,
      unread_count: 1,
    });

    const wrapper = await mountCenter({ filter: 'curation.review' });
    const cards = wrapper.findAll('.notification-card');

    expect(cards).toHaveLength(3);
    expect(cards[0].text()).toContain('已退回');
    expect(cards[0].text()).toContain(`退回原因： ${longReason}`);
    expect(cards[0].text()).toContain('去修改重提');
    expect(cards[1].text()).toContain('已公开');
    expect(cards[1].text()).toContain('查看已发布录音');
    expect(cards[2].text()).toContain('已整理');
    expect(cards[2].text()).toContain('查看词条');

    const expandBtn = cards[0].findComponent(BaseButton);
    expect(expandBtn.exists()).toBe(true);
    expect(expandBtn.text()).toBe('展开全文');
    expect(cards[0].find('.review-reason--expanded').exists()).toBe(false);

    await cards[0].get('.expand-actions').trigger('tap');
    expect(uni.navigateTo).not.toHaveBeenCalled();
    expect(markNotificationsRead).not.toHaveBeenCalled();

    expandBtn.vm.$emit('click');
    await wrapper.vm.$nextTick();
    expect(cards[0].find('.review-reason--expanded').exists()).toBe(true);
    expect(expandBtn.text()).toBe('收起');

    expandBtn.vm.$emit('click');
    await wrapper.vm.$nextTick();
    expect(cards[0].find('.review-reason--expanded').exists()).toBe(false);
    expect(expandBtn.text()).toBe('展开全文');
  });

  it('presents notification targets in the H5 split-view detail pane and blocks untrusted URLs', async () => {
    expect(resolveNotificationTarget({
      type: 'unknown',
      id: 9,
      url: 'https://evil.invalid/phish',
    })).toBeNull();
    expect(resolveNotificationTarget({
      type: '',
      id: null,
      url: '/pages/recordings/details?id=123',
    })).toEqual({
      path: ROUTES.recordingDetail,
      params: { id: '123' },
    });

    const wrapper = await mountCenter();
    const urlOnlyRecording = {
      ...notification,
      id: 41,
      verb: 'curation.review',
      target: { type: '', id: null, url: '/pages/recordings/details?id=123' },
      review: { status: 'published', reason: '' },
    };
    wrapper.vm.notifications = [urlOnlyRecording];

    resizeLayout(960);
    const frame = registerPaneFrame('me');
    frame.currentUrl = '';
    try {
      await wrapper.vm.openNotification(urlOnlyRecording);
      expect(markNotificationsRead).toHaveBeenCalledWith([41], expect.any(Object));
      expect(frame.detailTarget?.key).toBe('recording');
      expect(frame.detailTarget?.params).toEqual({ id: '123' });
      expect(uni.navigateTo).not.toHaveBeenCalled();
    } finally {
      removePaneFrame(frame);
      resizeLayout(390);
    }
  });

  it('renders structured review status and reason in mail details and routes into split pane', async () => {
    const detailedReview = {
      id: 61,
      from: { id: -1, nickname: '乡声集盒', avatar: '' },
      to: { id: 1, nickname: '收件者', avatar: '' },
      time: '2026-08-12 09:00:00',
      title: '整理审核结果',
      verb: 'curation.review',
      content: '词条保留了不同的整理意见',
      unread: false,
      public: false,
      target: { type: 'entry', id: 77, url: '/pages/entries/details?id=77' },
      review: {
        status: 'disputed',
        reason: '请补充该写法在当地老派与新派中的具体发音差异与例句来源。',
      },
    };
    getMailDetails.mockResolvedValueOnce(detailedReview);

    const detailWrapper = mount(MailDetailsPage, {
      global: {
        stubs: {
          PageShell: { template: '<div><slot /></div>' },
        },
      },
    });
    detailWrapper.vm.$options.onLoad.call(detailWrapper.vm, { id: '61' });
    MailDetailsPage.onShow.call(detailWrapper.vm);
    await flushPromises();

    expect(detailWrapper.text()).toContain('有不同说法');
    expect(detailWrapper.text()).toContain('整理说明');
    expect(detailWrapper.text()).toContain('请补充该写法在当地老派与新派中的具体发音差异与例句来源。');
    expect(detailWrapper.text()).toContain('去修改重提');

    resizeLayout(960);
    const frame = registerPaneFrame('me');
    frame.currentUrl = '';
    try {
      detailWrapper.vm.openTarget();
      expect(frame.detailTarget?.key).toBe('entry');
      expect(frame.detailTarget?.params).toEqual({ id: '77' });
      expect(uni.navigateTo).not.toHaveBeenCalled();
    } finally {
      removePaneFrame(frame);
      resizeLayout(390);
    }
  });

  it('falls back to uni.redirectTo on mini-program stack overflow while excluding tabbar errors', () => {
    globalThis.uni.getSystemInfoSync = vi.fn(() => ({ uniPlatform: 'mp-weixin' }));
    globalThis.uni.navigateTo = vi.fn(({ fail }) => {
      fail?.({ errMsg: 'navigateTo:fail webview count limit exceed' });
    });

    openPage(ROUTES.recordingDetail, { id: 88 });
    expect(uni.redirectTo).toHaveBeenCalledWith({ url: '/pages/recordings/details?id=88' });

    uni.redirectTo.mockClear();
    globalThis.uni.navigateTo = vi.fn(({ fail }) => {
      fail?.({ errMsg: 'navigateTo:fail can not navigateTo a tabbar page' });
    });

    openPage(ROUTES.home);
    expect(uni.redirectTo).not.toHaveBeenCalled();
  });

  it('parses target queries and routes split-view pages without global URLSearchParams', async () => {
    vi.stubGlobal('URLSearchParams', undefined);
    resizeLayout(960);
    const frame = registerPaneFrame('me');
    frame.currentUrl = '';
    try {
      expect(globalThis.URLSearchParams).toBeUndefined();
      expect(resolveNotificationTarget({
        type: '',
        id: null,
        url: '/pages/entries/details?id=42&sense=8&note=hello+world&bad=%E0%A4%A&empty=',
      })).toEqual({
        path: ROUTES.entryDetail,
        params: {
          id: '42',
          sense: '8',
          note: 'hello world',
          bad: '%E0%A4%A',
        },
      });

      listNotifications.mockResolvedValueOnce({
        notifications: [{
          ...notification,
          id: 71,
          verb: 'curation.review',
          target: { type: '', id: null, url: '/pages/recordings/details?id=9&foo=bar' },
          review: { status: 'published', reason: '' },
        }],
        page: 1,
        pages: 1,
        total: 1,
        unread_count: 1,
      });

      const wrapper = await mountCenter({ filter: 'curation.review' });
      expect(wrapper.vm.actionText(wrapper.vm.notifications[0])).toBe('查看已发布录音');
      expect(wrapper.text()).toContain('查看已发布录音');

      openPage('/pages/recordings/details?id=9&foo=bar');
      expect(frame.detailTarget?.key).toBe('recording');
      expect(frame.detailTarget?.params).toEqual({ id: '9' });
      expect(uni.navigateTo).not.toHaveBeenCalled();
    } finally {
      removePaneFrame(frame);
      resizeLayout(390);
      vi.unstubAllGlobals();
    }
  });

  it('leaves a detail letter unread until the recipient opens it', async () => {
    const wrapper = await mountCenter();
    const letter = { ...notification, target: null };
    wrapper.vm.notifications = [letter];
    await wrapper.vm.openNotification(letter);
    expect(markNotificationsRead).not.toHaveBeenCalled();
    expect(uni.navigateTo).toHaveBeenCalledWith({ url: '/pages/mails/details?id=12' });
  });

  it('marks one notification read before opening its target', async () => {
    const wrapper = await mountCenter();
    wrapper.vm.notifications = [notification];

    await wrapper.vm.openNotification(notification);

    expect(markNotificationsRead).toHaveBeenCalledWith([12], expect.any(Object));
    expect(wrapper.vm.notifications[0].unread).toBe(false);
    expect(notification.unread).toBe(true);
    expect(uni.navigateTo).toHaveBeenCalledWith({
      url: '/pages/entries/details?id=9',
    });
  });

  it('can open a notification from a keyboard without a touch event', async () => {
    const wrapper = await mountCenter();
    wrapper.vm.notifications = [notification];
    await wrapper.vm.$nextTick();
    const item = wrapper.get('.notification-card');
    expect(item.attributes('tabindex')).toBe('0');
    await item.trigger('keydown', { key: 'Enter' });
    expect(markNotificationsRead).toHaveBeenCalledWith([12], expect.any(Object));
    expect(uni.navigateTo).toHaveBeenCalledWith({ url: '/pages/entries/details?id=9' });
    wrapper.unmount();
  });

  it('opens comment notifications at the top-level or reply anchor', async () => {
    const wrapper = await mountCenter();
    const topLevel = {
      ...notification,
      id: 13,
      target: {
        type: 'entry',
        id: 9,
        url: '/pages/entries/details?id=9',
        comment_id: 42,
        parent_comment_id: null,
      },
    };
    const reply = {
      ...notification,
      id: 14,
      target: {
        type: 'recording',
        id: 5,
        url: '/pages/recordings/details?id=5',
        comment_id: 16,
        parent_comment_id: 1,
      },
    };

    wrapper.vm.notifications = [topLevel, reply];
    await wrapper.vm.openNotification(topLevel);
    expect(uni.navigateTo).toHaveBeenLastCalledWith({
      url: '/pages/entries/details?id=9&comment=42&root=42',
    });

    await wrapper.vm.openNotification(reply);
    expect(uni.navigateTo).toHaveBeenLastCalledWith({
      url: '/pages/recordings/details?id=5&comment=16&root=1',
    });
  });

  it('marks the loaded collection read in one request', async () => {
    const wrapper = await mountCenter();
    wrapper.vm.notifications = [notification];

    await wrapper.vm.markAllRead();
    await flushPromises();

    expect(markNotificationsRead).toHaveBeenCalledWith(null, expect.any(Object));
    expect(wrapper.vm.notifications[0].unread).toBe(false);
    expect(wrapper.vm.headerActionText).toBe('');
  });

  it('keeps unread state when the mark-all request fails', async () => {
    markNotificationsRead.mockRejectedValueOnce(new Error('服务繁忙'));
    const wrapper = await mountCenter();
    wrapper.vm.notifications = [notification];

    await wrapper.vm.markAllRead();

    expect(wrapper.vm.notifications[0].unread).toBe(true);
    expect(wrapper.vm.markingAll).toBe(false);
  });
  it('shows only my sent messages, opens a detail and leaves the recipient’s read state alone', async () => {
    listNotifications.mockResolvedValueOnce({
      notifications: [
        { ...notification, from: { id: 1 }, to: { id: 2, nickname: '同乡' } },
        {
          ...notification, id: 98, title: '不属于当前账号', from: { id: 3 },
        },
      ],
      pages: 1,
    });
    const wrapper = await mountCenter({ box: 'sent', from: '3' });
    expect(listNotifications).toHaveBeenCalledWith({
      page: 1, pageSize: 20, from: '1', verb: 'system.message',
    }, expect.any(Object));
    expect(wrapper.text()).toContain('发给 同乡');
    expect(wrapper.text()).not.toContain('不属于当前账号');
    expect(wrapper.vm.headerActionText).toBe('');
    await wrapper.vm.openNotification(wrapper.vm.notifications[0]);
    expect(markNotificationsRead).not.toHaveBeenCalled();
    expect(uni.navigateTo).toHaveBeenCalledWith({ url: '/pages/mails/details?id=12' });
  });

  it('discards late pagination and read callbacks after a switch, hides old rows on leave', async () => {
    listNotifications.mockResolvedValueOnce({ notifications: [notification], pages: 2 });
    const wrapper = await mountCenter();
    let finishPage;
    let finishRead;
    let finishAll;
    listNotifications.mockReturnValueOnce(new Promise((done) => { finishPage = done; }));
    markNotificationsRead.mockReturnValueOnce(new Promise((done) => { finishRead = done; }))
      .mockReturnValueOnce(new Promise((done) => { finishAll = done; }));
    wrapper.vm.loadMore();
    wrapper.vm.openNotification(notification);
    wrapper.vm.markAllRead();
    owner = '3';
    const current = { ...notification, title: '新账号的信', to: { id: 3 } };
    listNotifications.mockResolvedValueOnce({ notifications: [current], pages: 1 });
    hydrateAppSessionFromStorage();
    expect(wrapper.vm.notifications).toEqual([]);
    finishPage({ notifications: [notification], pages: 2 });
    finishRead({});
    finishAll({});
    await flushPromises();
    expect(wrapper.text()).toContain('新账号的信');
    expect(wrapper.text()).not.toContain('词条有新补证');
    expect(wrapper.vm.notifications[0].unread).toBe(true);
    expect(uni.navigateTo).not.toHaveBeenCalled();
    expect(uni.showToast).not.toHaveBeenCalled();
    NotificationCenter.onHide.call(wrapper.vm);
    expect(wrapper.vm.notifications).toEqual([]);
  });

  it('returns guests to the sent box through login without loading personal data', async () => {
    owner = '';
    const wrapper = await mountCenter({ box: 'sent' });
    expect(listNotifications).not.toHaveBeenCalled();
    wrapper.vm.signIn();
    expect(requireAuth).toHaveBeenCalledWith('resume_page', { section: 'mails', box: 'sent' });
    expect(syncContentShareMenu.mock.lastCall[1]).toBe(false);
  });
});
