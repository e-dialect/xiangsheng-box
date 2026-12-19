import { flushPromises, shallowMount } from '@vue/test-utils';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import AccountActivity from '@/pages/users/me/components/AccountActivity.vue';
import { heritage } from '@/services/heritage';
import { stationActionEnabled } from '@/services/capabilities';
import { openPage, ROUTES } from '@/services/navigation';

vi.mock('@/services/dialectCapabilities', () => ({
  useDialectCapabilities: () => ({
    hasHeritage: true,
    hasRewards: true,
    hasArticleRead: true,
    hasCommentRead: true,
    hasCorrections: true,
  }),
}));
vi.mock('@/services/heritage', () => ({ heritage: vi.fn() }));
vi.mock('@/services/capabilities', () => ({ stationActionEnabled: vi.fn() }));
vi.mock('@/services/navigation', async (original) => ({ ...await original(), openPage: vi.fn() }));

const stats = {
  balance: 630,
  title: '语言大师',
  total: 660,
  level: 3,
  liked: 4,
  articles: 3,
  comments: 18,
  article_views: 20,
  words: 7,
  recordings: 32,
  held_words: 1,
  held_files: 0,
  held_recordings: 6,
};
let owner;
let wrapper;
function render() {
  wrapper = shallowMount(AccountActivity, {
    props: { owner, entries: 6, recordings: 26 },
    global: {
      stubs: {
        BaseButton: { props: ['text'], template: '<button>{{ text }}</button>' },
        TCell: { props: ['title', 'note'], template: '<button>{{ title }} {{ note }}</button>' },
      },
    },
  });
  return wrapper;
}

describe('personal activity shortcuts', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    owner = 7;
    vi.stubGlobal('uni', { getStorageSync: (key) => (key === 'id' ? owner : 'credential') });
    heritage.mockResolvedValue(stats);
    stationActionEnabled.mockReturnValue(true);
  });

  afterEach(() => {
    wrapper?.unmount();
    vi.unstubAllGlobals();
  });

  it('links the exact personal tab, counts private items once, and keeps the wallet distinct', async () => {
    render();
    await flushPromises();
    expect(heritage).toHaveBeenCalledWith('mine', { tab: 'overview' });
    ['630', '累计 660 分', '4 篇', '20 次阅读', '18 条', '7 条', '32 段', '7 份'].forEach((value) => {
      expect(wrapper.text()).toContain(value);
    });
    const button = (label) => wrapper.findAll('button').find((node) => node.text().includes(label));
    await button('我的积分').trigger('click');
    expect(openPage).toHaveBeenLastCalledWith(ROUTES.rewards);
    const destinations = {
      我的评论: 'comments',
      我的录音: 'recordings',
      我的词条: 'words',
      我的文章: 'articles',
      赞过的文章: 'liked',
      未公开记录: 'private',
    };
    Object.entries(destinations).forEach(([label, tab]) => {
      button(label).trigger('click');
      expect(openPage).toHaveBeenLastCalledWith(ROUTES.records, { tab });
    });
    await button('补词与纠错').trigger('click');
    expect(openPage).toHaveBeenLastCalledWith(ROUTES.records, { tab: 'corrections' });
  });

  it('does not offer disabled comments, disallowed articles, or a private tab to an empty account', async () => {
    stationActionEnabled.mockReturnValue(false);
    heritage.mockResolvedValueOnce({
      balance: 0, total: 0, held_words: 0, held_files: 0, held_recordings: 0,
    });
    render();
    await flushPromises();
    expect(wrapper.text()).not.toMatch(/我的评论|我的文章|赞过的文章|未公开记录/u);
    expect(wrapper.text()).toContain('我的录音');
    expect(wrapper.get('.points-amount').text()).toBe('0');
  });

  it('discards a late summary and blocks a stale personal shortcut after switching accounts', async () => {
    let resolve;
    heritage.mockReturnValueOnce(new Promise((done) => { resolve = done; }));
    render();
    owner = 8;
    await wrapper.setProps({ owner });
    await flushPromises();
    expect(wrapper.get('.points-amount').text()).toBe('630');
    resolve({ ...stats, balance: 999 });
    await flushPromises();
    expect(wrapper.text()).not.toContain('999');
    owner = 9;
    wrapper.vm.go('private');
    expect(openPage).not.toHaveBeenCalled();
  });

  it('allows a failed summary to be retried without fabricating zero points', async () => {
    heritage.mockRejectedValueOnce(new Error('network'));
    render();
    await flushPromises();
    expect(wrapper.get('.points-amount').text()).toBe('—');
    await wrapper.findAll('button').find((node) => node.text().includes('重试')).trigger('click');
    await flushPromises();
    expect(wrapper.get('.points-amount').text()).toBe('630');
  });
});
