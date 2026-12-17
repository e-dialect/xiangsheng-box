import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import { flushPromises, shallowMount } from '@vue/test-utils';
import DiscussionThread from '@/components/DiscussionThread.vue';
import ArticlePage from '@/components/details/ArticleDetailBody.vue';
import Editor from '@/pages/recordings/components/ContributionEditor.vue';
import ArticleStream from '@/components/home/ArticleStream.vue';
import { hydrateCapabilities, resetCapabilitiesForTests } from '@/services/capabilities';
import { requireAuth } from '@/services/authGuard';
import { notifySuccess } from '@/services/feedback';
import { request } from '@/utils/httpClient';
import {
  createComment, likeComment, listComments,
} from '@/services/recordingSocial';

vi.mock('@/services/dialectCapabilities', () => ({
  browsingCode: { value: 'all', __v_isRef: true },
  useDialectCapabilities: () => ({
    ready: true,
    hasHeritage: true,
    hasRewards: true,
    hasArticleRead: true,
    hasArticleWrite: true,
    hasCommentRead: true,
    hasCommentWrite: true,
  }),
}));
vi.mock('@/services/platform', async (original) => ({
  ...await original(), isWechatMiniProgram: () => true,
}));
vi.mock('@/services/authGuard', () => ({
  isLoggedIn: () => true,
  requireAuth: vi.fn(() => true),
  registerAuthEditor: () => () => {},
  takeResumedEditor: () => null,
}));
vi.mock('@/services/feedback', () => ({ notify: vi.fn(), notifySuccess: vi.fn() }));
vi.mock('@/utils/httpClient', () => ({ request: vi.fn() }));
vi.mock('@/services/recordingSocial', () => ({
  commentRequestId: () => 'comment-request',
  createComment: vi.fn(),
  deleteComment: vi.fn(),
  likeComment: vi.fn(),
  listComments: vi.fn(),
}));

const articleRow = {
  id: 5, title: '旧街', published: 'fixture-edition', content: '乡土记事', likes: 0,
};
const commentRow = {
  id: 10, body: '我记得这里', likes: 0, reply_count: 1,
};
const emptyPage = { results: [], next: null };
const actionDenied = { statusCode: 403, message: '当前地区或客户端暂未开放该操作' };
const wrapped = [];
let rootActions;
let targetActions;

function render(component, props = {}) {
  const wrapper = shallowMount(component, {
    props,
    global: {
      stubs: {
        ArticleReader: false,
        PageShell: {
          name: 'PageShell',
          props: ['backFallback'],
          template: '<div><slot /></div>',
        },
        BaseForm: { template: '<div><slot /></div>', methods: { validate: () => true } },
      },
    },
  });
  wrapped.push(wrapper);
  return wrapper;
}

function articleCalls(method, ending) {
  return request.mock.calls.filter(([verb, url]) => verb === method && url === `/heritage/${ending}`);
}

beforeEach(() => {
  vi.clearAllMocks();
  resetCapabilitiesForTests();
  commentRow.liked = false;
  rootActions = {
    article_read: true, article_write: false, comment_read: true, comment_write: false,
  };
  targetActions = { comment_read: true, comment_write: false };
  globalThis.uni = {
    getStorageSync: vi.fn(() => null), setStorageSync: vi.fn(), navigateTo: vi.fn(),
  };
  request.mockImplementation(async (method, url, data) => {
    if (url === '/site-settings/capabilities') {
      return { actions: data.dialect_id ? targetActions : rootActions };
    }
    if (url === '/heritage/articles/5/') return articleRow;
    if (url === '/heritage/articles/5/comments/') {
      return method === 'GET' ? { results: [commentRow], next: '?page=2' } : { id: 11 };
    }
    if (url === '/heritage/articles/' && method === 'POST') return { id: 16, visible: false };
    return emptyPage;
  });
  listComments.mockResolvedValue({ results: [commentRow], next: null });
  createComment.mockResolvedValue({ id: 11 });
  likeComment.mockResolvedValue({ liked: true });
});

afterEach(() => {
  while (wrapped.length) wrapped.pop().unmount();
  resetCapabilitiesForTests();
});

describe('community switches in WeChat pages', () => {
  it.each(['entry', 'recording'])('updates an open %s discussion using the target rules', async (targetType) => {
    const wrapper = render(DiscussionThread, { targetId: 5, targetType, dialectId: 7 });
    await flushPromises();
    const { vm } = wrapper;
    expect(vm.canRead).toBe(true);
    expect(vm.canWrite).toBe(false);
    expect(wrapper.text()).toContain(commentRow.body);
    expect(wrapper.find('base-button-stub[text="发送留言"]').exists()).toBe(false);
    await vm.toggleCommentLike(commentRow);
    expect(likeComment).toHaveBeenCalledWith(10, true, targetType);

    targetActions = { comment_read: true, comment_write: true };
    await hydrateCapabilities(7);
    await flushPromises();
    expect(wrapper.find('base-button-stub[text="发送留言"]').exists()).toBe(true);
    vm.form.body = '一条新留言';
    await vm.sendTopLevel();
    expect(createComment).toHaveBeenCalledWith(expect.objectContaining({
      [`${targetType}_id`]: 5, body: '一条新留言',
    }), targetType);
    await vm.openReplies(commentRow, true);
    vm.replyDraft.body = '一条未提交的回复';

    targetActions = { comment_read: false, comment_write: true };
    await hydrateCapabilities(7);
    await flushPromises();
    expect(wrapper.text()).not.toContain(commentRow.body);
    expect(vm.replyDraft.body).toBe('一条未提交的回复');
    listComments.mockClear();
    requireAuth.mockClear();
    await vm.loadComments();
    await vm.loadSheetReplies();
    await vm.sendReply();
    await vm.toggleCommentLike(commentRow);
    expect(listComments).not.toHaveBeenCalled();
    expect(createComment).toHaveBeenCalledTimes(1);
    expect(likeComment).toHaveBeenCalledTimes(1);
    expect(requireAuth).not.toHaveBeenCalled();
  });

  it('opens article comments as a separate view without fetching them on the reading page', async () => {
    const wrapper = render(ArticlePage);
    ArticlePage.methods.loadDetail.call(wrapper.vm, { id: 5 });
    await flushPromises();
    expect(wrapper.text()).toContain('乡土记事');
    expect(wrapper.text()).not.toContain(commentRow.body);
    expect(articleCalls('GET', 'articles/5/comments/')).toHaveLength(0);
    wrapper.vm.openArticle(true);
    expect(uni.navigateTo).toHaveBeenCalledWith({ url: '/pages/articles/details?id=5&mode=comments' });
  });

  it('keeps only public sibling articles and replaces the current reading route', async () => {
    const visible = { ...articleRow, visible: true };
    const articles = [
      visible, { ...visible, id: 8, title: '新街' }, { ...visible, id: 9, visible: false },
    ];
    uni.redirectTo = vi.fn();
    request.mockResolvedValueOnce({ results: articles });
    const list = render(ArticleStream);
    await flushPromises();
    await list.find('.station-article').trigger('tap');
    request.mockResolvedValueOnce(visible);
    const page = render(ArticlePage);
    ArticlePage.methods.loadDetail.call(page.vm, { id: 5 });
    await flushPromises();
    const tabs = page.get('[aria-label="切换专栏文章"]').findAllComponents({ name: 'BaseButton' });
    expect(tabs.map((tab) => tab.props('text'))).toEqual(['旧街', '新街']);
    tabs[1].vm.$emit('click');
    expect(uni.redirectTo).toHaveBeenCalledWith({ url: '/pages/articles/details?id=8' });
    expect(uni.navigateTo).not.toHaveBeenCalled();
    const comments = render(ArticlePage);
    ArticlePage.methods.loadDetail.call(comments.vm, { id: 8, mode: 'comments' });
    comments.vm.draft.body = '未提交的留言';
    comments.vm.switchArticle(5);
    expect(comments.vm.draft.body).toBe('未提交的留言');
    expect(uni.redirectTo).toHaveBeenCalledTimes(1);
  });

  it('returns a cold-start article page to the article list', async () => {
    const wrapper = render(ArticlePage);
    ArticlePage.methods.loadDetail.call(wrapper.vm, { id: 5 });
    await flushPromises();

    expect(wrapper.findComponent({ name: 'PageShell' }).props('backFallback'))
      .toBe('/pages/articles/index');
  });

  it('returns a cold-start comments page to the article body', async () => {
    const wrapper = render(ArticlePage);
    ArticlePage.methods.loadDetail.call(wrapper.vm, { id: 5, mode: 'comments' });
    await flushPromises();

    expect(wrapper.findComponent({ name: 'PageShell' }).props('backFallback'))
      .toBe('/pages/articles/details?id=5');
  });

  it('preserves a denied reply and closes comment reads and likes independently', async () => {
    const wrapper = render(ArticlePage);
    ArticlePage.methods.loadDetail.call(wrapper.vm, { id: 5, mode: 'comments' });
    ArticlePage.methods.showDetail.call(wrapper.vm);
    await flushPromises();
    const { vm } = wrapper;
    expect(wrapper.text()).toContain(articleRow.title);
    expect(wrapper.text()).toContain(commentRow.body);
    expect(wrapper.find('base-button-stub[text="发表留言"]').exists()).toBe(false);

    rootActions.comment_write = true;
    await hydrateCapabilities();
    await flushPromises();
    vm.chooseReply(commentRow);
    vm.draft.body = '想回复的话';
    rootActions.comment_write = false;
    request.mockRejectedValueOnce(actionDenied);
    await vm.post();
    await flushPromises();
    expect(articleCalls('POST', 'articles/5/comments/')[0][2]).toEqual({
      parent_id: 10, body: '想回复的话',
    });
    expect(vm.draft.body).toBe('想回复的话');
    expect(wrapper.find('base-button-stub[text="发表留言"]').exists()).toBe(false);
    await vm.like(articleRow);
    expect(articleCalls('PUT', 'articles/5/like/')).toHaveLength(1);

    rootActions.comment_read = false;
    await hydrateCapabilities();
    await flushPromises();
    expect(wrapper.text()).toContain(articleRow.title);
    expect(wrapper.text()).not.toContain(commentRow.body);
    await vm.like(commentRow, true);
    await vm.load(2);
    expect(articleCalls('PUT', 'articles/5/comments/10/like/')).toHaveLength(0);
    expect(articleCalls('GET', 'articles/5/comments/')).toHaveLength(1);

    rootActions.article_read = false;
    await hydrateCapabilities();
    await flushPromises();
    expect(wrapper.text()).not.toContain(articleRow.title);
    await vm.refresh();
    expect(articleCalls('GET', 'articles/5/')).toHaveLength(1);
    ArticlePage.methods.disposeDetail.call(vm);
  });

  it('drops an in-flight article list when reading closes and blocks further loads', async () => {
    let releaseList;
    request.mockReturnValueOnce(new Promise((resolve) => { releaseList = resolve; }));
    const wrapper = render(ArticleStream);
    expect(articleCalls('GET', 'articles/')).toHaveLength(1);
    rootActions.article_read = false;
    await hydrateCapabilities();
    releaseList({ results: [articleRow], next: '?page=2' });
    await flushPromises();
    expect(wrapper.find('base-button-stub[text="乡土文章"]').exists()).toBe(false);
    expect(wrapper.text()).not.toContain(articleRow.title);
    expect(wrapper.vm.items).toEqual([]);
    await wrapper.vm.load(2);
    expect(articleCalls('GET', 'articles/')).toHaveLength(1);
  });

  it('opens a queued submission deep link when enabled and retains a draft when denied', async () => {
    uni.getStorageSync.mockImplementation((key) => (key === 'id' ? '7' : 'token'));
    const wrapper = render(Editor, {
      tab: 'write', active: true, features: { ready: true, hasArticleWrite: true },
    });
    await flushPromises();
    const { vm } = wrapper;
    vm.draft = { title: '地方记事', description: '', content: '正文' };
    expect(wrapper.find('base-button-stub[text="提交审核"]').exists()).toBe(false);
    await vm.publish();
    expect(articleCalls('POST', 'articles/')).toHaveLength(0);

    rootActions.article_write = true;
    await hydrateCapabilities();
    await flushPromises();
    expect(wrapper.find('base-button-stub[text="提交审核"]').exists()).toBe(true);
    rootActions.article_write = false;
    request.mockRejectedValueOnce(actionDenied);
    await vm.publish();
    await flushPromises();
    expect(vm.draft.title).toBe('地方记事');
    expect(wrapper.find('base-button-stub[text="提交审核"]').exists()).toBe(false);

    rootActions.article_write = true;
    await hydrateCapabilities();
    await vm.publish();
    expect(articleCalls('POST', 'articles/')).toHaveLength(2);
    expect(notifySuccess).toHaveBeenCalledWith('已提交审核');
    expect(uni.navigateTo).toHaveBeenCalledWith({ url: '/pages/incentives/records?tab=articles' });
    expect(vm.draft.title).toBe('');
  });
});
