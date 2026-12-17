import { flushPromises, shallowMount } from '@vue/test-utils';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import Editor from '@/pages/recordings/components/ContributionEditor.vue';
import Records from '@/pages/incentives/records.vue';
import ArticleStream from '@/components/home/ArticleStream.vue';
import PhraseStream from '@/components/home/PhraseStream.vue';
import { heritage, signedIn } from '@/services/heritage';
import { request } from '@/utils/httpClient';
import { stationActionEnabled } from '@/services/capabilities';
import { fallbackProductProfile, productProfile } from '@/services/productProfile';

vi.mock('@/services/dialectCapabilities', () => ({
  browsingCode: { value: 'all', __v_isRef: true },
  useDialectCapabilities: () => ({
    ready: true,
    hasHeritage: true,
    hasRewards: true,
    hasArticleRead: true,
    hasCorrections: true,
    hasArticleWrite: true,
    hasCommentRead: true,
    hasCommentWrite: true,
  }),
}));
vi.mock('@/services/heritage', () => ({
  heritage: vi.fn(), signedIn: vi.fn(),
}));
vi.mock('@/utils/httpClient', async (original) => ({ ...await original(), request: vi.fn() }));
vi.mock('@/services/capabilities', () => ({
  observeStationActions: () => vi.fn(),
  stationActionEnabled: vi.fn(() => true),
  refreshStationActionOnDenial: vi.fn(),
}));
vi.mock('@/services/platform', async (original) => ({
  ...await original(), isH5Runtime: () => true, isWechatMiniProgram: () => false,
}));

let page;
let storage;
const bearer = (id) => `jwt.${window.btoa(JSON.stringify({ id }))}.sig`;
async function open(section) {
  if (section === 'correct') {
    page = shallowMount(Editor, {
      props: {
        active: true, tab: section, features: { ready: true, hasEntryCreate: true },
      },
    });
  } else if (section === 'corrections') {
    page = shallowMount(Records);
    Records.onLoad.call(page.vm, { tab: section });
    Records.onShow.call(page.vm);
  } else page = shallowMount(section === 'articles' ? ArticleStream : PhraseStream);
  await flushPromises();
  return page.vm;
}

beforeEach(() => {
  vi.clearAllMocks();
  storage = {};
  vi.stubGlobal('uni', { navigateTo: vi.fn(), getStorageSync: (key) => storage[key] });
  stationActionEnabled.mockReturnValue(true);
  Object.assign(productProfile, fallbackProductProfile('pxm.test.example.invalid'));
});

afterEach(() => {
  if (page) {
    if (page.vm.tab === 'corrections') Records.onUnload.call(page.vm);
    page.unmount();
    page = null;
  }
  vi.unstubAllGlobals();
  Object.assign(productProfile, fallbackProductProfile());
});

it('loads phrase pages for a single search and retains the original query', async () => {
  heritage.mockResolvedValue({ results: [], next: null });
  const vm = await open('phrases');
  vm.filter.q = '月亮';
  heritage.mockResolvedValueOnce({ results: [{ id: 1, character: '甲禾' }], next: 'page2' });
  await vm.load();
  vm.filter.q = '未提交';
  await vm.load(true);
  expect(heritage).toHaveBeenLastCalledWith('expressions', { page: 2, q: '月亮' });
  expect(vm.items.map((row) => row.id)).toEqual([1]);
});

describe('personal corrections', () => {
  it('discards a late submission after logging out and back into the same account', async () => {
    Object.assign(storage, { id: '7', token: bearer('7') });
    signedIn.mockReturnValue(true);
    const vm = await open('correct');
    vm.suggestion = { writing: '原草稿', body: '说明', reason: '' };
    let finish;
    request.mockImplementationOnce(() => new Promise((resolve) => { finish = resolve; }));
    const pending = vm.correct();
    expect(vm.posting).toBe(true);
    storage.id = '8';
    window.dispatchEvent(new StorageEvent('storage', { key: 'id' }));
    expect(vm.suggestion.writing).toBe('');
    expect(vm.posting).toBe(false);
    storage.id = '7';
    window.dispatchEvent(new StorageEvent('storage', { key: 'id' }));
    vm.suggestion.writing = '新草稿';
    finish({});
    await pending;
    expect(vm.suggestion.writing).toBe('新草稿');
    expect(uni.navigateTo).not.toHaveBeenCalled();
  });

  it('loads every status from the owner endpoint and clears old rows on an account change', async () => {
    const vm = await open('corrections');
    expect(request).not.toHaveBeenCalled();
    expect(page.text()).not.toContain('某个词');

    expect(signedIn).toHaveBeenCalledWith('corrections');
    Object.assign(storage, { id: '7', token: bearer('7') });
    const records = ['旧站记录', '待复核', '采纳', '退回'].map((status, id) => (
      {
        id, writing: '某个词', body: '我的说明', status,
      }
    ));
    heritage.mockResolvedValueOnce({ results: records, next: 'page2' });
    vm.refreshOwner();
    await flushPromises();
    expect(vm.rows.map((row) => row.status)).toEqual(records.map((row) => row.status));
    expect(vm.more).toBe(true);
    expect(heritage).toHaveBeenCalledWith(
      'corrections',
      { page: 1 },
      'GET',
      expect.objectContaining({ context: { section: 'heritageMine', tab: 'corrections' } }),
    );
    let finish;
    heritage.mockImplementationOnce(() => new Promise((resolve) => { finish = resolve; }));
    const pending = vm.load(2);
    storage.token = bearer('8');
    window.dispatchEvent(new StorageEvent('storage', { key: 'token' }));
    expect(vm.rows).toEqual([]);
    expect(vm.owner).toBe('');
    expect(heritage).toHaveBeenCalledTimes(2);
    storage.id = '8';
    heritage.mockResolvedValueOnce({ results: [], next: null });
    vm.refreshOwner();
    await flushPromises();
    finish({ results: records, next: false });
    await pending;
    expect(vm.rows).toEqual([]);
    expect(vm.more).toBe(false);
    expect(vm.owner).toBe('8');
  });
});

it('puts the original publication day before the article title and keeps its detail link', async () => {
  const rows = [
    {
      id: 2, title: '旧版公告', published: '2021-12-31T16:15:00.555555Z', updated: '2026-12-12',
    },
    { id: 3, title: '日期完整', published: '2020-01-12' },
    {
      id: 4, title: '发布日期缺失', published: null, updated: '2026-12-12',
    },
    { id: 5, title: '日期错误', published: '2022-02-30' },
  ];
  heritage.mockResolvedValueOnce({ results: rows, next: null });
  await open('articles');
  const cards = page.findAll('.station-article');
  expect(cards.map((item) => item.get('.station-article__date').text()))
    .toEqual(['2022-01-01 发布', '2020-01-12 发布', '发布日期未记录', '发布日期未记录']);
  expect(cards[0].findAll('text')[0].text()).toBe('2022-01-01 发布');
  expect(cards[0].attributes('aria-label')).toContain('2022-01-01');
  await cards[0].trigger('tap');
  expect(page.emitted('open')).toEqual([[2]]);
});
