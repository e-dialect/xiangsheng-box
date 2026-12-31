import { flushPromises, mount } from '@vue/test-utils';
import { reactive } from 'vue';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import HeritageMine from '@/pages/incentives/records.vue';
import { heritage, signedIn } from '@/services/heritage';
import { stationActionEnabled } from '@/services/capabilities';
import { openPage, ROUTES } from '@/services/navigation';
import { syncContentShareMenu } from '@/services/contentShare';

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
vi.mock('@/services/heritage', () => ({
  heritage: vi.fn(), signedIn: vi.fn(),
}));
vi.mock('@/services/capabilities', () => ({
  stationActionEnabled: vi.fn(),
  observeStationActions: vi.fn(() => vi.fn()),
  refreshStationActionOnDenial: vi.fn(() => false),
}));
vi.mock('@/services/navigation', async (original) => ({ ...await original(), openPage: vi.fn() }));
vi.mock('@/services/contentShare', () => ({ syncContentShareMenu: vi.fn() }));

const gate = reactive({});
let owner;
let wrapper;

function page(results = [], next = null) { return { results, next, count: results.length }; }
function deferred() {
  let resolve;
  const promise = new Promise((done) => { resolve = done; });
  return { resolve, promise };
}
function mountPage(tab) {
  wrapper = mount(HeritageMine, {
    global: {
      stubs: {
        PageShell: { template: '<main><slot/></main>' },
        BaseButton: {
          props: ['text', 'disabled'],
          template: '<button :disabled="disabled">{{ text }}</button>',
        },
        BaseLoading: { props: ['text'], template: '<span>{{ text }}</span>' },
        EmptyState: {
          props: ['title', 'actionText'],
          template: '<div>{{ title }}<button v-if="actionText" @click="$emit(\'action\')">{{ actionText }}</button></div>',
        },
      },
    },
  });
  wrapper.vm.features.hasCorrections = true;
  HeritageMine.onLoad.call(wrapper.vm, { tab });
  HeritageMine.onShow.call(wrapper.vm);
  return wrapper;
}
function button(text) { return wrapper.findAll('button').find((b) => b.text() === text); }
function lastParams() { return heritage.mock.calls.at(-1)?.[1]; }

beforeEach(() => {
  vi.clearAllMocks();
  owner = '10';
  gate.article_read = true;
  gate.comment_read = true;
  stationActionEnabled.mockImplementation((action) => gate[action]);
  vi.stubGlobal('uni', { getStorageSync: (key) => (key === 'id' ? owner : 'test-token') });
  heritage.mockResolvedValue(page());
});
afterEach(() => {
  if (wrapper) {
    HeritageMine.onUnload.call(wrapper.vm);
    wrapper.unmount();
    wrapper = null;
  }
  vi.unstubAllGlobals();
});

describe('personal heritage records', () => {
  it('distinguishes feedback acceptance from publishing a dictionary change', async () => {
    heritage.mockResolvedValueOnce(page([
      { id: 1, entry_id: 42, status: '采纳', body: '核对读音' },
      { id: 2, status: '旧站记录', body: '原始反馈' },
    ]));
    mountPage('corrections');
    await flushPromises();
    expect(wrapper.vm.rows[0].status).toBe('采纳');
    expect(wrapper.text()).toContain('反馈已采纳，词条需要另行编辑发布');
    expect(wrapper.text()).toContain('旧站记录');
    expect(button('查看词条')).toBeDefined();
    await wrapper.setData({ tab: 'words' });
    expect(wrapper.vm.statusLabel('采纳')).toBe('采纳');
  });

  it('requests login once for guests, returns to their tab, and disables sharing', async () => {
    owner = '';
    mountPage('words');
    expect(signedIn).toHaveBeenCalledWith('heritageMine');
    expect(heritage).not.toHaveBeenCalled();
    expect(syncContentShareMenu.mock.calls.at(-1)?.[1]).toBe(false);
    HeritageMine.onHide.call(wrapper.vm);
    HeritageMine.onShow.call(wrapper.vm);
    expect(signedIn).toHaveBeenCalledTimes(1);
    expect(wrapper.text()).toContain('登录后查看自己的记录');
    owner = '11';
    HeritageMine.onShow.call(wrapper.vm);
    await flushPromises();
    expect(lastParams()).toEqual({ tab: 'words', page: 1 });
    expect(wrapper.text()).toContain('还没有词条记录');
  });

  it('keeps detail text private, expands long content, and only offers concrete destinations', async () => {
    const detail = '<b>原稿</b>\nhttp://example.test/\n第三行\n第四行';
    heritage.mockResolvedValueOnce(page([
      {
        id: 1, title: '一份记录', detail, date: '2026-02-03T22:00:00', status: '未公开',
      },
      {
        id: 2, title: '无效目标', article_id: -1, entry_id: 'https://example.test/',
      },
      { id: 3, title: '一段乡音', recording_id: 45 },
    ]));
    mountPage('private');
    await flushPromises();
    expect(lastParams()).toEqual({ tab: 'private', page: 1 });
    expect(wrapper.find('a').exists()).toBe(false);
    expect(wrapper.find('.mine-record b').exists()).toBe(false);
    expect(wrapper.text()).toContain('<b>原稿</b>');
    expect(wrapper.text()).not.toContain('第四行');
    await button('展开内容').trigger('click');
    expect(wrapper.text()).toContain('第四行');
    expect(wrapper.text()).toContain('2026-02-03');
    expect(button('查看文章')).toBeUndefined();
    expect(button('查看词条')).toBeUndefined();
    await button('听录音').trigger('click');
    expect(openPage).toHaveBeenCalledWith(ROUTES.recordingDetail, { id: 45 });
  });

  it('keeps a first page on later failures and retries the same page without duplicates', async () => {
    const first = { id: 4, title: '我写的文章', article_id: 20 };
    heritage.mockResolvedValueOnce(page([first], 2))
      .mockRejectedValueOnce(new Error('offline'))
      .mockResolvedValueOnce(page([first, { id: 5, title: '另一篇文章' }]));
    mountPage('articles');
    await flushPromises();
    await button('更多记录').trigger('click');
    await flushPromises();
    expect(wrapper.text()).toContain('我写的文章');
    await button('重试加载更多记录').trigger('click');
    await flushPromises();
    expect(wrapper.findAll('.mine-record')).toHaveLength(2);
    expect(heritage.mock.calls.map((args) => args[1].page)).toEqual([1, 2, 2]);
    await button('查看文章').trigger('click');
    expect(openPage).toHaveBeenCalledWith(ROUTES.articleDetail, { id: 20 });
  });

  it('discards a previous tab response and rechecks reading gates while the page is open', async () => {
    const pending = deferred();
    heritage.mockReturnValueOnce(pending.promise).mockResolvedValueOnce(page([
      { id: 7, title: '公开文章下的评论', article_id: 9 },
    ]));
    mountPage('liked');
    await button('我的评论').trigger('click');
    await flushPromises();
    pending.resolve(page([{ id: 6, title: '已经切换的栏目' }]));
    await flushPromises();
    expect(wrapper.text()).not.toContain('已经切换的栏目');
    await button('查看文章评论').trigger('click');
    expect(openPage).toHaveBeenCalledWith(ROUTES.articleDetail, { id: 9, mode: 'comments' });
    gate.comment_read = false;
    await flushPromises();
    expect(wrapper.text()).toContain('评论暂未开放');
    expect(wrapper.text()).not.toContain('公开文章下的评论');
    gate.article_read = false;
    await button('赞过的文章').trigger('click');
    expect(wrapper.text()).toContain('文章暂未开放');
    expect(heritage).toHaveBeenCalledTimes(2);
  });

  it.each(['token', 'id'])('clears private rows until both credentials match when %s changes first', async (first) => {
    const bearer = (id) => `jwt.${window.btoa(JSON.stringify({ id }))}.signature`;
    const saved = { id: 10, token: bearer(10) };
    const next = { id: 11, token: bearer(11) };
    uni.getStorageSync = (key) => saved[key];
    const delayed = deferred();
    heritage.mockResolvedValueOnce(page([{ id: 1, title: '原账号的私密记录' }], 'next'))
      .mockReturnValueOnce(delayed.promise).mockResolvedValueOnce(page());
    mountPage('private');
    await flushPromises();
    expect(wrapper.text()).toContain('原账号的私密记录');
    wrapper.vm.load(2);
    saved[first] = next[first];
    window.dispatchEvent(new StorageEvent('storage', { key: first }));
    delayed.resolve(page([{ id: 2, title: '原账号的第二页' }]));
    await flushPromises();
    expect(wrapper.text()).not.toContain('原账号');
    expect(heritage).toHaveBeenCalledTimes(2);
    Object.assign(saved, next);
    window.dispatchEvent(new StorageEvent('storage', { key: first === 'id' ? 'token' : 'id' }));
    await flushPromises();
    expect(heritage).toHaveBeenCalledTimes(3);
    expect(wrapper.text()).toContain('没有未公开记录');
  });

  it('rejects stale results after an account switch and a page hide', async () => {
    const previous = deferred();
    const latest = deferred();
    heritage.mockReturnValueOnce(previous.promise).mockReturnValueOnce(latest.promise);
    mountPage('private');
    owner = '11';
    window.dispatchEvent(new StorageEvent('storage', { key: 'id' }));
    latest.resolve(page([{ id: 1, title: '当前账号的材料' }]));
    previous.resolve(page([{ id: 1, title: '旧账号的材料' }]));
    await flushPromises();
    expect(wrapper.text()).toContain('当前账号的材料');
    expect(wrapper.text()).not.toContain('旧账号的材料');
    const pending = deferred();
    heritage.mockReturnValueOnce(pending.promise);
    await button('我的词条').trigger('click');
    HeritageMine.onHide.call(wrapper.vm);
    pending.resolve(page([{ id: 9, title: '离页后的旧结果' }]));
    await flushPromises();
    expect(wrapper.vm.owner).toBe('');
    expect(wrapper.vm.rows).toHaveLength(0);
  });

  it('clears a stale account even without a storage event and restores a failed first load', async () => {
    const previous = deferred();
    heritage.mockReturnValueOnce(previous.promise)
      .mockRejectedValueOnce(new Error('offline'))
      .mockResolvedValueOnce(page([{ id: 8, title: '恢复后的词条', entry_id: 88 }]));
    mountPage('words');
    owner = '12';
    previous.resolve(page([{ id: 1, title: '旧账号的词条' }]));
    await flushPromises();
    expect(wrapper.text()).not.toContain('旧账号');
    expect(wrapper.text()).toContain('暂时无法读取记录');
    await button('重试').trigger('click');
    await flushPromises();
    await button('查看词条').trigger('click');
    expect(openPage).toHaveBeenCalledWith(ROUTES.entryDetail, { id: 88 });
  });

  it('highlights rejected recordings with review_reason and direct re-record CTA while keeping legacy null recording_id non-clickable', async () => {
    heritage.mockResolvedValueOnce(page([
      {
        id: 20,
        title: '待修改的乡音',
        status: '不采用',
        date: '2026-12-25T10:00:00Z',
        recording_id: 72,
        review_reason: '环境杂音较大，请靠近麦克风重录',
      },
      {
        id: 21,
        title: '待审核的乡音',
        status: '初稿',
        date: '2026-12-25T11:00:00Z',
        recording_id: 73,
      },
      {
        id: 22,
        title: '旧站未公开持留录音',
        status: '录音 · 未公开',
        date: '2021-05-01 08:00:00',
        recording_id: null,
      },
    ]));

    mountPage('recordings');
    await flushPromises();

    const cards = wrapper.findAll('.mine-record');
    expect(cards).toHaveLength(3);
    expect(cards[0].classes()).toContain('mine-record--rejected');
    expect(cards[0].text()).toContain('退回原因 · 环境杂音较大，请靠近麦克风重录');

    const fixBtn = button('去重录修改');
    expect(fixBtn).toBeTruthy();
    await fixBtn.trigger('click');
    expect(openPage).toHaveBeenCalledWith(ROUTES.recordingDetail, { id: 72 });

    await cards[1].trigger('click');
    expect(openPage).toHaveBeenCalledWith(ROUTES.recordingDetail, { id: 73 });

    openPage.mockClear();
    await cards[2].trigger('click');
    expect(openPage).not.toHaveBeenCalled();
  });
});
