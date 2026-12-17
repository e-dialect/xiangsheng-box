import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import { flushPromises, shallowMount } from '@vue/test-utils';
import ArticlePage from '@/components/details/ArticleDetailBody.vue';
import Editor from '@/pages/recordings/components/ContributionEditor.vue';
import Records from '@/pages/incentives/records.vue';
import { peekInterceptIntent, peekResumedTask } from '@/services/authGuard';
import { cancelLogin, resolveAuthDestination } from '@/services/authJourney';
import { resetCapabilitiesForTests } from '@/services/capabilities';
import { resumeInterruptedPageAfterLogin } from '@/services/login';
import { ROUTES } from '@/services/navigation';

const scope = vi.hoisted(() => ({ hasCorrections: false }));

vi.mock('@/services/dialectCapabilities', () => ({
  browsingCode: { value: 'all', __v_isRef: true },
  useDialectCapabilities: () => ({
    ready: true,
    hasHeritage: true,
    hasRewards: true,
    hasArticleRead: true,
    hasCorrections: scope.hasCorrections,
    hasArticleWrite: true,
    hasCommentRead: true,
    hasCommentWrite: true,
  }),
}));
vi.mock('@/services/platform', async (original) => ({
  ...await original(), isWechatMiniProgram: () => true, isH5Runtime: () => false,
}));

vi.mock('@/services/feedback', () => ({
  notify: vi.fn(), notifySuccess: vi.fn(), notifyError: vi.fn(),
}));

const article = { id: 5, title: '旧街', content: '乡土记事' };
const reply = { id: 10, author: '甲', body: '旧留言' };
const wrappers = [];
let pages;
let storage;
let rejectPosts;

function signIn(id) {
  storage.set('token', `test-${id}`);
  storage.set('id', id);
}

function signOut() {
  storage.delete('token');
  storage.delete('id');
}

async function render(component, path, params) {
  pages = [{ route: path.slice(1), options: params }];
  const wrapper = shallowMount(component, component === Editor ? {
    props: { tab: 'write', active: true, features: { ready: true, hasArticleWrite: true } },
  } : {});
  wrappers.push([wrapper, component]);
  if (component === ArticlePage) {
    wrapper.vm.loadDetail(params);
    wrapper.vm.showDetail();
  } else {
    component.onLoad?.call(wrapper.vm, params);
    component.onShow?.call(wrapper.vm);
  }
  await flushPromises();
  return wrapper.vm;
}

function enterLogin() { pages.push({ route: ROUTES.login.slice(1) }); }

function posts() {
  return uni.request.mock.calls.map(([request]) => request).filter(({ method }) => method === 'POST');
}

beforeEach(() => {
  storage = new Map();
  scope.hasCorrections = false;
  rejectPosts = false;
  vi.stubGlobal('getCurrentPages', () => pages);
  vi.stubGlobal('uni', {
    getStorageSync: (key) => storage.get(key),
    setStorageSync: (key, value) => storage.set(key, value),
    removeStorageSync: (key) => storage.delete(key),
    navigateBack: vi.fn(),
    navigateTo: vi.fn(),
    redirectTo: vi.fn(),
    reLaunch: vi.fn(),
    request: vi.fn(async ({ method, url }) => {
      if (method === 'POST') {
        return rejectPosts ? { statusCode: 401, data: { message: '会话已过期' } } : { statusCode: 201, data: { id: 11 } };
      }
      if (url.endsWith('/site-settings/capabilities')) {
        return {
          statusCode: 200,
          data: {
            actions: {
              article_read: true, article_write: true, comment_read: true, comment_write: true,
            },
          },
        };
      }
      if (url.endsWith('/articles/5/')) return { statusCode: 200, data: article };
      return { statusCode: 200, data: { results: [reply], next: null } };
    }),
  });
});

afterEach(() => {
  while (wrappers.length) {
    const [wrapper, component] = wrappers.pop();
    if (component === ArticlePage) wrapper.vm.disposeDetail();
    else component.onUnload?.call(wrapper.vm);
    wrapper.unmount();
  }
  resetCapabilitiesForTests();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('heritage draft recovery after login', () => {
  it.each([true, false])('returns to corrections after login and respects hasCorrections=%s', async (enabled) => {
    scope.hasCorrections = enabled;
    const params = { tab: 'corrections' };
    const guest = await render(Records, ROUTES.records, params);
    expect(guest.owner).toBe('');
    expect(uni.request.mock.calls.some(([req]) => req.url.endsWith('/heritage/corrections/')))
      .toBe(false);

    expect(resolveAuthDestination(peekInterceptIntent()).url)
      .toBe(`${ROUTES.records}?tab=corrections`);
    signIn(7);
    resumeInterruptedPageAfterLogin(7);
    const current = await render(Records, ROUTES.records, params);
    expect(current.owner).toBe('7');
    expect(current.tab).toBe('corrections');
    expect(uni.request.mock.calls.some(([req]) => req.url.endsWith('/heritage/corrections/')))
      .toBe(enabled);
    expect(posts()).toHaveLength(0);
  });

  it('restores a guest reply after onboarding and only publishes on a second tap', async () => {
    const params = { id: '5', mode: 'comments' };
    const guest = await render(ArticlePage, ROUTES.articleDetail, params);
    guest.chooseReply(reply);
    guest.draft.body = '我的回复';
    await guest.post();
    expect(posts()).toHaveLength(0);
    expect(guest.draft.body).toBe('');
    expect(guest.reply).toBeNull();
    const intent = peekInterceptIntent();
    expect(intent.trail[0].params).toEqual(params);
    expect(resolveAuthDestination(intent).url).toBe(`${ROUTES.articleDetail}?id=5&mode=comments`);

    signIn(7);
    pages = [{ route: ROUTES.onboarding.slice(1) }];
    resumeInterruptedPageAfterLogin(7);
    const current = await render(ArticlePage, ROUTES.articleDetail, params);
    expect(current.draft.body).toBe('我的回复');
    expect(current.reply).toEqual({ id: 10, author: '甲' });
    expect(posts()).toHaveLength(0);
    await current.post();
    expect(posts()).toHaveLength(1);
    expect(posts()[0].data).toEqual({ body: '我的回复', parent_id: 10 });

    current.draft.body = '尚未提交';
    signOut();
    ArticlePage.methods.showDetail.call(current);
    expect(current.draft.body).toBe('');
  });

  it('returns a cancelling guest to the comments view with no draft and no write', async () => {
    const guest = await render(ArticlePage, ROUTES.articleDetail, { id: '5', mode: 'comments' });
    guest.draft.body = '不发这条留言';
    await guest.post();
    enterLogin();
    cancelLogin();
    expect(uni.navigateBack).toHaveBeenCalledWith({ delta: 1 });
    expect(peekInterceptIntent()).toBeNull();
    expect(peekResumedTask()).toBeNull();
    expect(guest.draft.body).toBe('');
    expect(posts()).toHaveLength(0);
  });

  it.each([7, 8])('limits a 401 article submission draft to its original owner when logging in as %i', async (id) => {
    signIn(7);
    const params = { section: 'write' };
    const initial = await render(Editor, ROUTES.record, params);
    initial.draft = { title: '土话笔记', description: '简介', content: '正文' };
    rejectPosts = true;
    vi.useFakeTimers();
    await initial.publish();
    await vi.advanceTimersByTimeAsync(1001);
    expect(storage.has('token')).toBe(false);
    expect(peekInterceptIntent()).toMatchObject({ ownerId: 7, context: { section: 'write' } });

    enterLogin();
    signIn(id);
    resumeInterruptedPageAfterLogin(id);
    vi.useRealTimers();
    rejectPosts = false;
    const current = await render(Editor, ROUTES.record, params);
    expect(current.draft.title).toBe(id === 7 ? '土话笔记' : '');
    expect(posts()).toHaveLength(1);
    if (id === 7) {
      await current.publish();
      expect(posts()).toHaveLength(2);
      expect(posts()[1].data).toEqual({ title: '土话笔记', description: '简介', content: '正文' });
    }
  });

  it('clears a cancelled submission and returns to the article list', async () => {
    signIn(7);
    const initial = await render(Editor, ROUTES.record, { section: 'write' });
    initial.draft = { title: '待审标题', description: '', content: '草稿' };
    rejectPosts = true;
    vi.useFakeTimers();
    await initial.publish();
    await vi.advanceTimersByTimeAsync(1001);
    enterLogin();
    cancelLogin();
    expect(uni.reLaunch).toHaveBeenCalledWith({ url: ROUTES.articles });
    expect(peekInterceptIntent()).toBeNull();
    signIn(7);
    vi.useRealTimers();
    const current = await render(Editor, ROUTES.record, { section: 'write' });
    expect(current.draft.title).toBe('');
    expect(posts()).toHaveLength(1);
  });
});
