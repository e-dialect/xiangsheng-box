import { flushPromises, shallowMount } from '@vue/test-utils';
import { hydrateAppSessionFromStorage } from '@/services/session';
import { hydrateCapabilities, resetCapabilitiesForTests } from '@/services/capabilities';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';

vi.mock('station-materials.json', () => import('../fixtures/stationExample'));

vi.mock('@/services/dialectCapabilities', async (original) => ({
  ...await original(),
  useDialectCapabilities: vi.fn(() => ({})),
}));

vi.mock('@/utils/request', () => ({
  default: {
    get: vi.fn(),
    post: vi.fn(),
  },
}));

vi.mock('@/utils/httpClient', () => ({
  request: vi.fn(() => Promise.resolve({ accepted: 1 })),
}));

vi.mock('@/services/guantou', () => ({
  listAllDialects: vi.fn(async () => []),
}));

const request = (await import('@/utils/request')).default;
const { selectBrowsingDialect, useDialectCapabilities } = await import('@/services/dialectCapabilities');
afterEach(() => { selectBrowsingDialect(null); });
const { listAllDialects } = await import('@/services/guantou');
const { request: analyticsRequest } = await import('@/utils/httpClient');
const SearchPage = (await import('@/pages/search.vue')).default;
const {
  fallbackProductProfile, productProfile, productSwitchUrl,
} = await import('@/services/productProfile');

function deferred() {
  let resolve;
  const promise = new Promise((done) => {
    resolve = done;
  });
  return { promise, resolve };
}

function pageContext() {
  return {
    ...SearchPage.data(),
    ...SearchPage.methods,
    caps: {},
  };
}

describe('writing type compatibility', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.stubGlobal('uni', { showToast: vi.fn() });
    request.get.mockResolvedValue({ count: 0, results: [] });
  });

  afterEach(() => {
    resetCapabilitiesForTests();
    vi.unstubAllGlobals();
  });

  const extended = ['unclassified', 'missing_glyph', 'semantic_loan', 'proposed'];
  it.each(extended)('drops unsupported %s from direct links and keeps other filters', async (type) => {
    analyticsRequest.mockResolvedValueOnce({ version: 1, capabilities: {} });
    await hydrateCapabilities();
    const page = pageContext();
    await SearchPage.onLoad.call(page, { key: '同', writing_type: type, source_type: 'book' });
    const [, params] = request.get.mock.calls.find(([path]) => path === '/entries/');
    expect(params).toMatchObject({ search: '同', source_type: 'book' });
    expect(params).not.toHaveProperty('writing_type');
    expect(page.filters.writingType).toBe('');
    expect(page.appliedFilters.writingType).toBe('');
    expect(uni.showToast).toHaveBeenCalledOnce();
  });

  it.each(extended)('waits for startup before applying shared %s filters', async (type) => {
    const reply = deferred();
    analyticsRequest.mockReturnValueOnce(reply.promise);
    const startup = hydrateCapabilities();
    const page = pageContext();
    const opened = SearchPage.onLoad.call(page, {
      filters: encodeURIComponent(JSON.stringify({ writingType: type })),
    });
    await flushPromises();
    expect(request.get).not.toHaveBeenCalled();
    reply.resolve({ supports_reviewed_writing_types: true });
    await Promise.all([opened, startup]);
    expect(request.get).toHaveBeenCalledWith(
      '/entries/',
      expect.objectContaining({ writing_type: type }),
      true,
      { loading: false },
    );
    expect(page.appliedFilters.writingType).toBe(type);
  });

  it('does not fetch every entry for an unsupported filter-only share', async () => {
    const page = pageContext();
    await SearchPage.onLoad.call(page, { filters: JSON.stringify({ writingType: 'proposed' }) });
    expect(request.get).not.toHaveBeenCalled();
    expect(page.filters.writingType).toBe('');
  });

  it('clears stale results when the only filter is lost during paging', async () => {
    analyticsRequest.mockResolvedValueOnce({ supports_reviewed_writing_types: true });
    await hydrateCapabilities();
    const page = pageContext();
    request.get.mockResolvedValueOnce({ count: 2, results: [{ id: 1 }], next: '/entries/?page=2' });
    await SearchPage.onLoad.call(page, { writing_type: 'proposed' });
    expect(page.entries).toHaveLength(1);
    analyticsRequest.mockResolvedValueOnce({});
    await hydrateCapabilities();
    request.get.mockClear();
    await page.loadMore();
    expect(request.get).not.toHaveBeenCalled();
    expect(page.entries).toEqual([]);
    expect(page.appliedFilters).toBeNull();
    expect(page.searched).toBe(false);
  });

  it('never appends unfiltered pages if site support disappears', async () => {
    analyticsRequest.mockResolvedValueOnce({ supports_reviewed_writing_types: true });
    await hydrateCapabilities();
    const page = pageContext();
    request.get.mockResolvedValueOnce({ count: 2, results: [{ id: 1 }], next: '/entries/?page=2' });
    await SearchPage.onLoad.call(page, { key: '同', writing_type: 'proposed' });
    analyticsRequest.mockResolvedValueOnce({});
    await hydrateCapabilities();
    request.get.mockClear();
    await page.loadMore();
    expect(request.get.mock.calls[0][1]).toMatchObject({ page: 1, search: '同' });
    expect(request.get.mock.calls[0][1]).not.toHaveProperty('writing_type');
    expect(page.entries).toEqual([]);
  });
});

describe('entry-first search page orchestration', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listAllDialects.mockReset().mockResolvedValue([]);
  });

  it('refreshes only submitted searches for quick region changes and clears', () => {
    const page = pageContext();
    page.search = vi.fn();
    page.onDialectChange({ value: 3 });
    expect(page.search).not.toHaveBeenCalled();
    page.searched = true;
    page.appliedFilters = { dialectId: 3 };
    page.onDialectChange({ value: '3' });
    page.openDialectPicker(false);
    page.onDialectChange({ value: 4 });
    page.openDialectPicker(true);
    page.onDialectChange({ value: 4 });
    expect(page.search).toHaveBeenCalledOnce();
    page.appliedFilters.dialectId = 4;
    page.openDialectPicker(false);
    page.clearDialect(false);
    page.openDialectPicker(true);
    page.clearDialect(true);
    expect(page.search).toHaveBeenCalledTimes(2);
    expect(page.filters.dialectId).toBe('');
    page.openDialectPicker(false);
    page.onDialectChange({ value: 5 });
    page.clearDialect(false);
    expect(page.search).toHaveBeenCalledTimes(2);
  });

  it.each(['3', ''])('ignores late results after switching back to region "%s"', async (original) => {
    const page = pageContext();
    page.filters.keyword = '行怎么读';
    page.filters.dialectId = original;
    request.get.mockResolvedValue({ count: 1, results: [{ id: 1 }] });
    await page.search();
    page.siteScopeReady = Promise.resolve();
    const stale = deferred();
    const search = vi.spyOn(page, 'search');
    request.get.mockReturnValueOnce(stale.promise);
    page.onDialectChange({ value: '4' });
    const first = search.mock.results[0].value;
    await Promise.resolve();
    if (original) page.onDialectChange({ value: original });
    else page.clearDialect();
    expect(search).toHaveBeenCalledTimes(2);
    await search.mock.results[1].value;
    stale.resolve({ count: 1, results: [{ id: 4 }] });
    await first;
    expect(request.get).toHaveBeenCalledTimes(3);
    expect(page.entries).toEqual([{ id: 1 }]);
    expect(page.appliedFilters.dialectId).toBe(original);
    expect(page.submittedKeyword).toBe('行怎么读');
  });

  it('changes region without submitting pending search edits', async () => {
    const page = pageContext();
    request.get.mockResolvedValue({ count: 0, results: [] });
    page.filters.keyword = '行';
    await page.search();
    Object.assign(page.filters, {
      keyword: '草稿', status: 'draft', dialectMatch: 'exact', dialectId: 4,
    });
    await page.search({ regionOnly: true });
    expect(page.appliedFilters).toMatchObject({ keyword: '行', dialectId: 4, dialectMatch: 'subtree' });
    expect(page.appliedFilters.status).not.toBe('draft');
    expect(page.filters).toMatchObject({ keyword: '草稿', status: 'draft', dialectMatch: 'exact' });
  });

  it('retries the failed quick region request while keeping unsubmitted edits', async () => {
    const page = pageContext();
    page.filters.keyword = '行';
    request.get.mockResolvedValue({ count: 1, results: [{ id: 7 }] });
    await page.search();

    Object.assign(page.filters, { keyword: '草稿', status: 'draft', dialectMatch: 'exact' });
    request.get.mockRejectedValueOnce(new Error('offline'));
    const search = vi.spyOn(page, 'search');
    page.onDialectChange({ value: 4 });
    await search.mock.results[0].value;
    expect(page.errorMessage).toBeTruthy();
    const failedRequest = request.get.mock.calls[1];
    expect(failedRequest[1]).toMatchObject({ search: '行', dialect_id: 4, dialect_scope: 'subtree' });

    await page.handleErrorAction();
    expect(request.get).toHaveBeenCalledTimes(3);
    expect(request.get.mock.calls[2]).toEqual(failedRequest);
    expect(page.errorMessage).toBe('');
    expect(page.entries).toEqual([{ id: 7 }]);
    expect(page.submittedKeyword).toBe('行');
    expect(page.filters).toMatchObject({ keyword: '草稿', status: 'draft', dialectMatch: 'exact' });
  });

  it('starts a shared keyword search before the optional region catalog settles', async () => {
    const catalog = deferred();
    listAllDialects.mockReturnValueOnce(catalog.promise);
    const page = pageContext();
    page.search = vi.fn().mockResolvedValue();
    request.get.mockResolvedValue({ results: [] });

    const loading = SearchPage.onLoad.call(page, { key: 'hiŋ' });
    await Promise.resolve();
    const callsBeforeCatalog = page.search.mock.calls.length;
    catalog.resolve([{ id: 1, name: '莆仙方言' }]);
    await loading;

    expect(callsBeforeCatalog).toBe(1);
    expect(page.search).toHaveBeenCalledOnce();
    expect(request.get.mock.calls.some(([path]) => path === '/entries/popular/')).toBe(false);
  });

  it('distinguishes the implicit station root from explicit links to that root', async () => {
    listAllDialects.mockResolvedValue([{ id: 20, qualified_code: '闽.莆仙' }]);
    request.get.mockResolvedValue({ results: [] });
    Object.assign(productProfile, fallbackProductProfile('pxm.test.example.invalid'));
    try {
      await SearchPage.onLoad.call(pageContext(), { key: '仙游话里外婆叫什么' });
      expect(request.get.mock.calls.at(-1)[1]).toMatchObject({
        dialect_id: 20, dialect_scope: 'subtree', implicit_station_root: 1,
      });
      await SearchPage.onLoad.call(pageContext(), { key: '仙游话里外婆叫什么', dialect: '闽.莆仙' });
      expect(request.get.mock.calls.at(-1)[1]).not.toHaveProperty('implicit_station_root');
    } finally {
      Object.assign(productProfile, fallbackProductProfile());
    }
  });

  it('applies the local browse default without changing an explicitly selected or cleared region', async () => {
    const dialects = [
      { id: 20, name: '莆仙方言', qualified_code: '闽.莆仙' },
      { id: 23, name: '城里', qualified_code: '闽.莆仙.莆田.城里' },
    ];
    listAllDialects.mockResolvedValue(dialects);
    Object.assign(productProfile, fallbackProductProfile('pxm.test.example.invalid'));
    try {
      const local = pageContext();
      await local.initializeSiteScope({});
      expect(local.filters).toMatchObject({ dialectId: 20, dialectMatch: 'subtree' });
      const switched = pageContext();
      await switched.initializeSiteScope({
        dialect: dialects[1].qualified_code,
        dialect_scope: 'exact',
        has_recording: 'false',
      });
      expect(switched.filters).toMatchObject({
        dialectId: 23, dialectMatch: 'exact', hasRecording: false,
      });
      const keyword = pageContext();
      await keyword.initializeSiteScope({ key: '行' });
      expect(keyword.filters.dialectId).toBe(20);
      selectBrowsingDialect(dialects[1]);
      const browsing = pageContext();
      await browsing.initializeSiteScope({ key: '行' });
      expect(browsing.requestParams(1)).toMatchObject({ dialect_id: 23, dialect_scope: 'subtree' });
      const globalSearch = pageContext();
      await globalSearch.initializeSiteScope({ key: '行', dialect: 'all' });
      expect(globalSearch.filters.dialectId).toBe('');
      expect(globalSearch.requestParams(1)).not.toHaveProperty('dialect_id');
      const explicit = pageContext();
      Object.assign(explicit.filters, { dialectId: 20, dialectMatch: 'exact' });
      await explicit.initializeSiteScope({ key: '行' });
      expect(explicit.requestParams(1)).toMatchObject({ dialect_id: 20, dialect_scope: 'exact' });
      const catalog = deferred();
      listAllDialects.mockReturnValueOnce(catalog.promise);
      const opened = pageContext();
      const ready = opened.initializeSiteScope({ dialect: dialects[1].qualified_code });
      opened.clearDialect();
      catalog.resolve(dialects);
      await ready;
      expect(opened.filters.dialectId).toBe('');
    } finally {
      Object.assign(productProfile, fallbackProductProfile());
    }
  });

  it.each(['', '23'])('preserves the source region "%s" when switching to a local site before the catalog loads', async (dialectId) => {
    const source = pageContext();
    Object.assign(source.filters, { keyword: '红团', dialectId, dialectMatch: 'exact' });
    const target = { key: 'pxm', name: '兴化语记', origin: 'https://pxm.test.example.invalid' };
    const params = SearchPage.computed.productSwitchParams.call(source);
    const url = productSwitchUrl(target, { pathname: '/pages/search' }, '/', params);
    const query = Object.fromEntries(new URL(url).searchParams);
    expect(query.keywords).toBe('红团');
    expect(dialectId ? query.dialect_id : query.dialect).toBe(dialectId || 'all');
    Object.assign(productProfile, fallbackProductProfile('pxm.test.example.invalid'));
    try {
      listAllDialects.mockResolvedValue([{ id: 20, qualified_code: '闽.莆仙' }]);
      const destination = pageContext();
      await destination.initializeSiteScope(query);
      expect(destination.filters.dialectId).toBe(dialectId);
      if (dialectId) expect(destination.filters.dialectMatch).toBe('exact');
    } finally {
      Object.assign(productProfile, fallbackProductProfile());
    }
  });

  it('includes a pending region when switching sites unless the user clears it', async () => {
    const source = pageContext();
    const catalog = deferred();
    listAllDialects.mockReturnValueOnce(catalog.promise);
    const code = '闽.莆仙';
    const ready = source.initializeSiteScope({ dialect: code, dialect_scope: 'exact' });
    const switchParams = () => SearchPage.computed.productSwitchParams.call(source);

    expect(switchParams()).toMatchObject({ dialect: code, dialect_scope: 'exact' });
    catalog.resolve([]);
    await ready;
    expect(switchParams()).toMatchObject({ dialect: code, dialect_scope: 'exact' });

    source.clearDialect();
    expect(switchParams()).toMatchObject({ dialect: 'all', dialect_scope: '' });
  });

  it('retries an explicit site scope without sending an unscoped search', async () => {
    const page = pageContext();
    page.filters.keyword = '行';
    listAllDialects.mockRejectedValueOnce(new Error('offline'));
    request.get.mockResolvedValue({ results: [] });

    page.siteScopeReady = page.initializeSiteScope({ dialect: '闽.莆仙', dialect_scope: 'exact' });
    await page.search();
    expect(request.get).not.toHaveBeenCalled();
    expect(page.errorMessage).toContain('指定的地区');

    page.filters.keyword = '未提交';
    listAllDialects.mockResolvedValueOnce([{ id: 23, qualified_code: '闽.莆仙' }]);
    await page.handleErrorAction();
    expect(request.get).toHaveBeenCalledOnce();
    expect(page.appliedFilters).toMatchObject({ keyword: '行', dialectId: 23, dialectMatch: 'exact' });
    expect(page.filters.keyword).toBe('未提交');
  });

  it('keeps a newer region search when a catalog retry completes', async () => {
    const page = pageContext();
    page.filters.keyword = '行';
    listAllDialects.mockRejectedValueOnce(new Error('offline'));
    page.siteScopeReady = page.initializeSiteScope({ dialect: '闽.莆仙' });
    await page.search();
    const catalog = deferred();
    listAllDialects.mockReturnValueOnce(catalog.promise);
    const firstRetry = page.handleErrorAction();
    const duplicateRetry = page.handleErrorAction();

    request.get.mockResolvedValue({ results: [{ id: 7 }] });
    const search = vi.spyOn(page, 'search');
    page.onDialectChange({ value: 4 });
    await search.mock.results[0].value;
    catalog.resolve([{ id: 23, qualified_code: '闽.莆仙' }]);
    await Promise.all([firstRetry, duplicateRetry]);
    expect(request.get).toHaveBeenCalledOnce();
    expect(page.appliedFilters.dialectId).toBe(4);
  });

  it('reports a failed region catalog and retries without replacing search state', async () => {
    const page = pageContext();
    page.filters.keyword = '行';
    page.filters.dialectId = 23;
    page.filters.hasRecording = false;
    page.entries = [{ id: 7 }];
    page.appliedFilters = { ...page.filters, keyword: '前次查询', hasRecording: true };
    const appliedFilters = { ...page.appliedFilters };
    page.next = '/entries/?page=2';
    listAllDialects.mockRejectedValueOnce(new Error('offline'));

    await page.loadDialects();
    expect(page.dialectsError).toBeTruthy();
    expect(page.dialectsLoading).toBe(false);

    const filters = { ...page.filters };
    listAllDialects.mockResolvedValueOnce([{ id: 23, name: '城里' }]);
    await page.loadDialects();
    expect(page.dialects).toEqual([{ id: 23, name: '城里' }]);
    expect(page.dialectsError).toBe('');
    expect(page.filters).toEqual(filters);
    expect(page.appliedFilters).toEqual(appliedFilters);
    expect(page.entries).toEqual([{ id: 7 }]);
    expect(page.next).toBe('/entries/?page=2');
    expect(request.get).not.toHaveBeenCalled();
  });

  it.each([
    [{ has_recording: 'false' }, { has_recording: false }],
    [{ writing_type: 'phonetic', source_type: 'oral' }, { writing_type: 'phonetic', source_type: 'oral' }],
    [{ dialect: '闽.莆仙', dialect_scope: 'exact' }, { dialect_id: 20, dialect_scope: 'exact' }],
  ])('runs a filter-only station landing with the restored criteria %o', async (query, expected) => {
    listAllDialects.mockResolvedValue([{ id: 20, qualified_code: '闽.莆仙' }]);
    request.get.mockResolvedValue({ results: [{ id: 7 }], count: 1 });
    const destination = pageContext();
    await SearchPage.onLoad.call(destination, query);
    expect(request.get).toHaveBeenCalledWith('/entries/', expect.objectContaining(expected), true, { loading: false });
    expect(destination.entries).toEqual([{ id: 7 }]);
  });

  it.each([{}, { dialect: 'all' }])('keeps an empty station landing idle for %o', async (query) => {
    const destination = pageContext();
    destination.search = vi.fn();
    await SearchPage.onLoad.call(destination, query);
    expect(destination.search).not.toHaveBeenCalled();
  });

  it('makes an empty region catalog recoverable', async () => {
    const page = pageContext();
    await page.loadDialects();
    expect(page.dialectsError).toBeTruthy();
    expect(page.dialectsLoading).toBe(false);
  });

  it('admits only one region retry at a time', async () => {
    const catalog = deferred();
    listAllDialects.mockReturnValueOnce(catalog.promise);
    const page = pageContext();
    const first = page.loadDialects();
    const second = page.loadDialects();
    expect(page.dialectsLoading).toBe(true);
    expect(listAllDialects).toHaveBeenCalledOnce();
    catalog.resolve([{ id: 1, name: '莆仙方言' }]);
    await Promise.all([first, second]);
    expect(page.dialectsLoading).toBe(false);
  });

  it('keeps existing region choices when refreshing the catalog fails', async () => {
    const page = pageContext();
    page.dialects = [{ id: 23, name: '城里' }];
    page.filters.dialectId = 23;
    listAllDialects.mockRejectedValueOnce(new Error('offline'));
    await page.loadDialects();
    expect(page.dialects).toEqual([{ id: 23, name: '城里' }]);
    expect(page.filters.dialectId).toBe(23);
  });

  it('round-trips the submitted keyword in WeChat without unsaved filters', async () => {
    const page = pageContext();
    page.submittedKeyword = '行 & hiŋ+? %2F';
    page.filters.keyword = '尚未提交';
    page.filters.dialectId = 12;
    page.entries = [{ id: 1 }];
    Object.defineProperty(page, 'keywordShare', {
      get: () => SearchPage.computed.keywordShare.call(page),
    });

    const friend = SearchPage.onShareAppMessage.call(page);
    const timeline = SearchPage.onShareTimeline.call(page);
    expect(friend.path).toBe('/pages/search?sharedKeyword=%E8%A1%8C%20%26%20hi%C5%8B%2B%3F%20%252F');
    expect(friend.title).toContain(page.submittedKeyword);
    expect(timeline).toEqual({
      title: friend.title,
      query: friend.path.split('?')[1],
      imageUrl: '/static/share-cover.png',
    });
    request.get.mockResolvedValue({ results: [] });
    const recipient = pageContext();
    await SearchPage.onLoad.call(recipient, { sharedKeyword: timeline.query.split('=')[1] });
    expect(recipient.filters.keyword).toBe(page.submittedKeyword);
    expect(request.get).toHaveBeenCalledWith('/entries/', expect.objectContaining({
      search: page.submittedKeyword,
    }), true, { loading: false });
    page.loading = true;
    expect(SearchPage.onShareAppMessage.call(page).path).toBe('/pages/search');
    expect(SearchPage.onShareTimeline.call(page).query).toBe('sharedKeyword=');
  });

  it('restores only the published filter snapshot for both H5 and WeChat', async () => {
    const sender = pageContext();
    sender.entries = [{ id: 8 }];
    sender.submittedKeyword = '菜名';
    sender.appliedFilters = {
      ...sender.filters,
      dialectId: 21,
      dialectMatch: 'exact',
      hasRecording: false,
      source: '资料 & 50% / 1',
      status: 'reviewed',
      owner: 'private',
    };
    sender.filters.dialectId = 99;
    const shared = SearchPage.computed.keywordShare.call(sender);
    const h5 = Object.fromEntries(new URL(shared.path, 'https://example.com').searchParams);
    const wechat = Object.fromEntries(shared.query.split('&').map((part) => part.split('=')));
    request.get.mockResolvedValue({ results: [] });
    await Promise.all([h5, wechat].map(async (options) => {
      const recipient = pageContext();
      await SearchPage.onLoad.call(recipient, options);
      expect(recipient.filters).toMatchObject({
        keyword: '菜名',
        dialectId: '21',
        dialectMatch: 'exact',
        hasRecording: false,
        source: '资料 & 50% / 1',
        status: 'reviewed',
      });
      expect(recipient.filters).not.toHaveProperty('owner');
    }));
    expect(shared.filtered).toBe(true);
  });

  it('keeps the shared district in the first query when the local station catalog is offline', async () => {
    const recipient = pageContext();
    Object.assign(productProfile, fallbackProductProfile('pxm.test.example.invalid'));
    listAllDialects.mockRejectedValueOnce(new Error('offline'));
    request.get.mockResolvedValue({ results: [] });
    try {
      await SearchPage.onLoad.call(recipient, {
        key: '菜名',
        filters: JSON.stringify({ dialectId: 21, dialectMatch: 'exact', hasRecording: false }),
      });
      const queries = request.get.mock.calls.filter(([path]) => path === '/entries/');
      expect(queries).toHaveLength(1);
      expect(queries[0][1]).toMatchObject({
        search: '菜名', dialect_id: '21', dialect_scope: 'exact', has_recording: false,
      });
      expect(recipient.dialectsError).toBeTruthy();
    } finally {
      Object.assign(productProfile, fallbackProductProfile());
    }
  });

  it('opens a filters-only share and ignores malformed filter payloads', async () => {
    const page = pageContext();
    page.search = vi.fn();
    const options = { filters: JSON.stringify({ hasRecording: false, dialectMatch: 'bad' }) };
    await SearchPage.onLoad.call(page, options);
    expect(page.search).toHaveBeenCalledOnce();
    expect(page.filters).toMatchObject({ hasRecording: false, dialectMatch: 'subtree' });
    const broken = pageContext();
    broken.search = vi.fn();
    await SearchPage.onLoad.call(broken, { filters: '%7Bbroken' });
    expect(broken.search).not.toHaveBeenCalled();
  });

  it('keeps same-writing results as separate entries', async () => {
    const page = pageContext();
    page.filters.keyword = '行';
    request.get.mockResolvedValue({
      count: 2,
      next: null,
      results: [
        { id: 1, display_writing: '行', summary: '步行' },
        { id: 2, display_writing: '行', summary: '银行用字' },
      ],
    });

    await page.search();

    expect(request.get).toHaveBeenCalledWith('/entries/', expect.objectContaining({
      search: '行',
      page: 1,
      page_size: 20,
    }), true, { loading: false });
    expect(page.entries.map((entry) => entry.id)).toEqual([1, 2]);
    expect(page.total).toBe(2);
    expect(analyticsRequest).toHaveBeenCalledWith(
      'POST',
      '/product-events/',
      expect.objectContaining({
        event_name: 'entry_search',
        result: 'success',
        metadata: { result_bucket: '1-5', filter_count: 0 },
      }),
      expect.objectContaining({ auth: false, visitor: false, loading: false }),
    );
    expect(JSON.stringify(analyticsRequest.mock.calls[0])).not.toContain('银行用字');
  });

  it('uses the extracted term when paging without replacing the question or selected region', async () => {
    const page = pageContext();
    Object.assign(page.filters, { keyword: '「行」怎么读？', dialectId: 23, dialectMatch: 'exact' });
    request.get.mockResolvedValueOnce({ results: [{ id: 1 }], next: '/entries/?page=2' })
      .mockResolvedValueOnce({ results: [{ id: 2 }], next: null });

    await page.search();
    page.filters.keyword = '正在编辑的下一句';
    await page.loadMore();

    const calls = request.get.mock.calls.map(([, params]) => params);
    expect(calls).toEqual([1, 2].map((number) => expect.objectContaining({
      search: '行', raw_q: '「行」怎么读？', dialect_id: 23, dialect_scope: 'exact', page: number,
    })));
    expect(page.submittedKeyword).toBe('「行」怎么读？');
    expect(page.filters.keyword).toBe('正在编辑的下一句');
    expect(page.entries.map(({ id }) => id)).toEqual([1, 2]);
  });

  it.each([
    ['害怕什么意思？', '害怕'],
    ['“银行 行业”是什么意思？', '银行 行业'],
    ['行哪里这样说', '行'],
    ['电话怎么读？', '电话'],
    ['语音是什么意思？', '语音'],
    ['在意是什么意思？', '在意'],
    ['使用怎么读？', '使用'],
    [' hiŋ ', 'hiŋ'],
    ['害怕莆田话怎么说？', '害怕莆田话怎么说？'],
    ['行在莆田怎么读？', '行在莆田怎么读？'],
    ['害怕用莆田怎么说？', '害怕用莆田怎么说？'],
    ['闽语是什么意思？', '闽语'],
    ['怎么读？', '怎么读？'],
  ])('uses %s as a question or a literal keyword', async (input, expected) => {
    const page = pageContext();
    page.dialects = [{ id: 23, name: '莆田' }, { id: 24, name: '闽语' }];
    page.filters.keyword = input;
    request.get.mockResolvedValueOnce({ results: [], next: null });

    await page.search();

    expect(request.get).toHaveBeenCalledWith('/entries/', expect.objectContaining({
      search: expected,
    }), true, { loading: false });
  });

  it('cancels a dialect inference for the committed question, even when editing', async () => {
    const page = pageContext();
    page.filters.keyword = '仙游话里外婆叫什么';
    request.get.mockResolvedValueOnce({
      results: [], search_meta: { inferred_dialect: { id: 8, name: '仙游' }, normalized_query: '外婆' },
    }).mockResolvedValueOnce({ results: [] });
    await page.search();
    expect(page.searchMeta.inferred_dialect.id).toBe(8);
    page.filters.keyword = '下一句';
    await page.clearInference();
    expect(request.get.mock.calls.at(-1)[1]).toMatchObject({
      search: '仙游话里外婆叫什么', infer_dialect: 0,
    });
    expect(page.searchMeta).toBeNull();
  });

  it('shows the actual suggestion label and pronunciation', () => {
    expect(pageContext().suggestionLabel({
      display_writing: '郎罢',
      plan_romanization: 'lorng2 ba5',
      summary: '父亲',
      match_info: { label: '近音候选' },
    })).toBe('郎罢 · lorng2 ba5 · 父亲 · 近音候选');
  });

  it('looks up suggestions using the ordinary word in a question', async () => {
    vi.useFakeTimers();
    try {
      const page = pageContext();
      request.get.mockResolvedValueOnce({ results: [{ id: 1 }] });
      SearchPage.watch['filters.keyword'].call(page, '电话怎么读？');
      await vi.advanceTimersByTimeAsync(250);

      expect(request.get).toHaveBeenCalledWith('/entries/suggestions/', { q: '电话' }, true, {
        loading: false,
      });
      expect(page.suggestions).toEqual([{ id: 1 }]);
    } finally {
      vi.useRealTimers();
    }
  });

  it('keeps paging with the submitted term when the dialect catalog loads later', async () => {
    const page = pageContext();
    page.filters.keyword = '行在莆田怎么读？';
    request.get.mockResolvedValueOnce({ results: [{ id: 1 }], next: '/entries/?page=2' })
      .mockResolvedValueOnce({ results: [{ id: 2 }], next: null });

    await page.search();
    page.dialects = [{ id: 23, name: '莆田' }];
    await page.loadMore();

    const params = request.get.mock.calls.map(([, value]) => value);
    expect(params[1]).toEqual({ ...params[0], page: 2 });
  });

  it('preserves false and exact values in advanced filters', () => {
    const page = pageContext();
    page.filters.dialectId = 23;
    page.filters.dialectMatch = 'exact';
    page.filters.hasRecording = false;
    page.filters.ipa = 'hiŋ';

    expect(page.requestParams(3)).toMatchObject({
      dialect_id: 23,
      dialect_scope: 'exact',
      has_recording: false,
      ipa: 'hiŋ',
      page: 3,
    });
  });

  it('discards a stale search response after a newer query wins', async () => {
    const first = deferred();
    const second = deferred();
    request.get
      .mockReturnValueOnce(first.promise)
      .mockReturnValueOnce(second.promise);
    const page = pageContext();

    page.filters.keyword = '月';
    const firstRequest = page.search();
    page.filters.keyword = '月亮';
    const secondRequest = page.search();
    second.resolve({ results: [{ id: 2, display_writing: '月亮' }], count: 1 });
    await secondRequest;
    first.resolve({ results: [{ id: 1, display_writing: '月' }], count: 1 });
    await firstRequest;

    expect(page.entries).toHaveLength(1);
    expect(page.entries[0].display_writing).toBe('月亮');
  });

  it('starts a suggested search without changing filter semantics', () => {
    const page = pageContext();
    page.filters.hasRecording = false;
    page.search = vi.fn();

    page.quickSearch('hiŋ');

    expect(page.filters.keyword).toBe('hiŋ');
    expect(page.filters.hasRecording).toBe(false);
    expect(page.search).toHaveBeenCalledOnce();
  });

  it('clears advanced filters while preserving the current query', () => {
    const page = pageContext();
    page.filters = {
      ...page.filters,
      keyword: '害怕',
      dialectId: 23,
      dialectMatch: 'exact',
      hasRecording: false,
      sourceType: 'fieldwork',
    };
    page.search = vi.fn();

    page.resetAdvancedFilters();

    expect(page.filters).toMatchObject({
      keyword: '害怕',
      dialectId: '',
      dialectMatch: 'subtree',
      hasRecording: '',
      sourceType: '',
    });
    expect(page.search).toHaveBeenCalledOnce();
  });

  it('keeps later pages on the applied filters until the user applies new choices', async () => {
    const page = pageContext();
    page.filters.keyword = '行';
    request.get.mockResolvedValueOnce({ results: [{ id: 1 }], next: '/entries/?page=2' });
    await page.search();

    page.openSections = ['advanced'];
    page.filters.hasRecording = true;
    request.get.mockResolvedValueOnce({ results: [{ id: 2 }], next: null });
    await page.loadMore();
    expect(request.get.mock.calls[1][1]).toMatchObject({ search: '行', page: 2 });
    expect(request.get.mock.calls[1][1]).not.toHaveProperty('has_recording');
    expect(page.entries.map((entry) => entry.id)).toEqual([1, 2]);

    request.get.mockResolvedValueOnce({ results: [{ id: 3 }], next: null });
    await page.applyAdvancedFilters();
    expect(page.openSections).toEqual([]);
    expect(request.get.mock.calls[2][1]).toMatchObject({ page: 1, has_recording: true });
    expect(page.entries.map((entry) => entry.id)).toEqual([3]);
  });

  it('discards an old next page after a new search starts', async () => {
    const page = pageContext();
    const oldNext = deferred();
    request.get.mockResolvedValueOnce({ results: [{ id: 1 }], next: '/entries/?page=2' })
      .mockReturnValueOnce(oldNext.promise);
    await page.search();
    await flushPromises();
    const oldLoad = page.loadMore();

    page.filters.hasRecording = false;
    request.get.mockResolvedValueOnce({ results: [{ id: 3 }], next: null });
    await page.applyAdvancedFilters();
    oldNext.resolve({ results: [{ id: 2 }], next: '/entries/?page=3' });
    await oldLoad;

    expect(page.entries.map((entry) => entry.id)).toEqual([3]);
    expect(page.next).toBeNull();
    expect(page.loadingMore).toBe(false);
  });

  it('prefetches page two without displaying it and retries the same page after a failed prefetch', async () => {
    const page = pageContext();
    request.get.mockResolvedValueOnce({ results: [{ id: 1 }], next: '/entries/?page=2' })
      .mockRejectedValueOnce(new Error('offline'));
    await page.search();
    await flushPromises();
    expect(page.entries).toEqual([{ id: 1 }]);
    expect(page.page).toBe(1);
    expect(page.pageFailed).toBe(false);
    expect(request.get.mock.calls.map(([, { page: number }]) => number)).toEqual([1, 2]);

    request.get.mockResolvedValueOnce({
      results: [{ id: 1, summary: '已更新' }, { id: 2 }], next: '/entries/?page=3',
    });
    await page.loadMore();
    expect(page.entries).toEqual([{ id: 1, summary: '已更新' }, { id: 2 }]);
    expect(page.page).toBe(2);
    expect(request.get.mock.calls.map(([, { page: number }]) => number)).toEqual([1, 2, 2]);
  });

  it('drops prefetched results when the bearer changes even with the same account id', async () => {
    const page = pageContext();
    const stale = deferred();
    let token = 'old-test-token';
    vi.stubGlobal('uni', {
      getStorageSync: (name) => {
        if (name === 'token') return token;
        return name === 'id' ? '7' : '';
      },
    });
    try {
      request.get.mockResolvedValueOnce({ results: [{ id: 1 }], next: '/entries/?page=2' })
        .mockReturnValueOnce(stale.promise)
        .mockResolvedValueOnce({ results: [{ id: 3 }], next: null });
      await page.search();
      await flushPromises();
      const loading = page.loadMore();
      token = 'new-test-token';
      stale.resolve({ results: [{ id: 2 }], next: null });
      await loading;
      await flushPromises();
      expect(page.entries).toEqual([{ id: 3 }]);
      expect(page.page).toBe(1);
      expect(request.get.mock.calls.map(([, { page: number }]) => number)).toEqual([1, 2, 1]);
    } finally {
      vi.unstubAllGlobals();
    }
  });
});

describe('search modes and concept navigation', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    listAllDialects.mockResolvedValue([]);
  });

  it('restores an example search from a shared path without reinterpreting the phrase', async () => {
    const page = pageContext();
    request.get.mockResolvedValue({ count: 0, results: [] });
    await SearchPage.onLoad.call(page, { key: '这个词怎么读', mode: 'example' });

    const [, params] = request.get.mock.calls.find(([path]) => path === '/entries/');
    expect(page.searchMode).toBe('example');
    expect(params).toMatchObject({ search: '这个词怎么读', mode: 'example' });
    expect(params).not.toHaveProperty('include_concepts');
    expect(page.appliedFilters.searchMode).toBe('example');
  });

  it('restores cross-accent results, and clears this scope on a new mode', async () => {
    const page = pageContext();
    request.get.mockResolvedValue({ count: 1, results: [{ id: 3 }] });
    await SearchPage.onLoad.call(page, { key: 'buai', mode: 'sound', sound_scope: 'cross_accent' });
    const [, params] = request.get.mock.calls.find(([path]) => path === '/entries/');
    expect(params).toMatchObject({ search: 'buai', mode: 'sound', sound_scope: 'cross_accent' });
    expect(SearchPage.computed.submittedMode.call(page)).toEqual({
      mode: 'sound', sound_scope: 'cross_accent',
    });
    await page.toggleSoundScope();
    expect(SearchPage.computed.submittedMode.call(page)).toEqual({ mode: 'sound' });
    await page.toggleSoundScope();
    await page.selectMode('literal');
    expect(page.filters.soundScope).toBe('');
    expect(page.requestParams(1)).not.toHaveProperty('sound_scope');
  });

  it('updates concept cards in the same response and clears them in literal mode', async () => {
    const page = pageContext();
    page.filters.keyword = '月球';
    page.filters.dialectId = '3';
    request.get.mockResolvedValueOnce({
      count: 0,
      results: [],
      concepts: [{ id: 17, code: 'moon', label: '月亮' }],
    });
    await page.selectMode('concept');

    expect(request.get).toHaveBeenCalledWith('/entries/', expect.objectContaining({
      search: '月球', mode: 'concept', dialect_id: '3', include_concepts: 1,
    }), true, { loading: false });
    expect(page.concepts).toEqual([{ id: 17, code: 'moon', label: '月亮' }]);
    expect(page.entries).toEqual([]);

    request.get.mockResolvedValueOnce({ count: 1, results: [{ id: 18 }] });
    await page.selectMode('literal');
    expect(page.concepts).toEqual([]);
    expect(page.appliedFilters.searchMode).toBe('literal');
  });

  it('keeps a legacy all-mode route and omits the default mode from the request', async () => {
    const page = pageContext();
    request.get.mockResolvedValue({ count: 0, results: [] });
    await SearchPage.onLoad.call(page, { key: '行', mode: 'unknown' });

    const [, params] = request.get.mock.calls.find(([path]) => path === '/entries/');
    expect(page.searchMode).toBe('all');
    expect(params).not.toHaveProperty('mode');
    expect(params).toMatchObject({ search: '行', include_concepts: 1 });
  });
});

describe('pronunciation match presentation', () => {
  it('shows planned spelling for versioned readings and keeps other dialects unchanged', () => {
    const page = pageContext();
    const match = {
      plan_version: 'plan-v1',
      plan_romanization: 'bue5',
      base_romanization: 'buai533',
      surface_romanization: 'buai21',
      ipa: 'pua5',
    };
    expect(page.readingMatchLabel({ ...match, kind: 'cross_accent' })).toBe('跨口音匹配');
    expect(page.readingMatchLabel({ ...match, kind: 'original' })).toBe('原书检索命中');
    expect(page.readingSpelling(match)).toBe('本调 bue5');
    expect(page.readingSpelling({ ...match, plan_romanization: '' })).toBe('方案拼音待核');
    expect(page.readingSpelling({ ...match, plan_version: '' })).toBe('buai533 · buai21');
    expect(page.readingMatchLabel({ kind: 'original' })).toBe('');
    page.caps.hasReadingScheme = true;
    expect(page.readingSpelling({ ...match, plan_version: '', plan_romanization: '' })).toBe('方案拼音待核');
    expect(page.readingSpelling({ ...match, plan_romanization: 'ga21 na13' })).toBe('方案拼音待核');
    expect(page.readingSpelling({ ...match, plan_romanization: 'ga2na2' })).toBe('本调 ga2 na2');
  });
});

describe('search controls and reading cards', () => {
  const station = { id: 20, name: '莆仙方言', qualified_code: '闽.莆仙' };
  const city = { id: 23, name: '城里', qualified_code: '闽.莆仙.莆田.城里' };
  const town = { id: 24, name: '城关', qualified_code: '闽.莆仙.仙游.城关' };

  function mountSearch(data = {}) {
    return shallowMount(SearchPage, {
      global: {
        stubs: {
          AppShell: { props: ['scopeLabel'], template: '<main><slot /></main>' },
          BaseButton: {
            props: ['text'],
            emits: ['click'],
            template: '<button @click="$emit(\'click\')">{{ text }}</button>',
          },
          DelightBentoGrid: false,
          ProPhonologyDrawer: false,
          teleport: true,
          ConceptPreview: false,
          ReadingIndex: false,
          ReadingStratumBadge: false,
          ResultHeadword: false,
          UniversalLexiconRow: false,
          ReadingHeadword: false,
          RubyWordBlock: false,
        },
      },
      data: () => data,
    });
  }

  beforeEach(() => {
    vi.stubGlobal('getApp', () => ({ globalData: {} }));
    useDialectCapabilities.mockReturnValue({
      hasReadingScheme: true, hasAtlas: true, hasCharacterReadings: true,
    });
    Object.assign(productProfile, fallbackProductProfile('pxm.test.example.invalid'));
  });

  afterEach(() => {
    Object.assign(productProfile, fallbackProductProfile());
    vi.unstubAllGlobals();
  });

  it('opens the requested meaning immediately and groups alternatives before pages of mentions', async () => {
    const navigateTo = vi.fn();
    vi.stubGlobal('uni', { navigateTo });
    const moon = {
      id: 77, code: 'hinghwa-moon', label: '月亮', aliases: ['月球'],
    };
    const wrapper = mountSearch({
      entries: ['甲禾', '乙禾', '甲禾', '示例词'].map((writing, i) => ({
        id: i + 1, display_writing: writing, in_writing_index: true, concepts: i < 3 ? [moon] : [],
      })),
      appliedFilters: { keyword: '月球', searchMode: 'all' },
      searched: true,
      concepts: [moon],
    });
    expect(wrapper.vm.directMeaning.examples).toBe('甲禾、乙禾');
    expect(wrapper.vm.relatedSayings).toEqual([]);
    await wrapper.get('[aria-label="查看月亮的各地说法和地图"]').trigger('tap');
    expect(navigateTo).toHaveBeenCalledWith({ url: '/pages/concepts/details?code=hinghwa-moon' });
    await wrapper.setData({ appliedFilters: { keyword: '月亮', searchMode: 'literal' } });
    expect(wrapper.vm.directMeaning).toBeNull();
    wrapper.unmount();
  });

  it('keeps the shelf, dialect scope, search modes and advanced filters available', async () => {
    const filters = { ...SearchPage.data().filters, dialectId: station.id };
    const wrapper = mountSearch({ filters, dialects: [station, city], history: ['月亮'] });
    const button = (label) => wrapper.findAll('button').find((item) => item.text() === label);
    const shell = wrapper.getComponent(SearchPage.components.AppShell);
    expect(shell.props('scopeLabel')).toBe('莆仙话');
    expect(wrapper.findComponent(SearchPage.components.OfficialShelf).exists()).toBe(true);
    expect(wrapper.findAll('.search-mode').map((row) => row.text())).toEqual(['综合', '字面', '概念', '读音', '例句']);
    expect(button('多字逐字注音')).toBeUndefined();
    expect(button('合成试读')).toBeUndefined();
    const quickSearch = vi.spyOn(wrapper.vm, 'quickSearch').mockImplementation(() => {});
    await button('月亮').trigger('click');
    expect(quickSearch).toHaveBeenCalledWith('月亮');
    expect(wrapper.find('#entry-search-tools').exists()).toBe(false);
    expect(wrapper.find('#entry-search-filters').exists()).toBe(false);

    expect(wrapper.find('[aria-label="更多查找方式"]').exists()).toBe(false);
    expect(button('各地说法')).toBeDefined();
    expect(wrapper.find('.search-lenses').exists()).toBe(false);
    expect(wrapper.get('[aria-label="搜索"]').attributes('title')).toBe('搜索');

    await wrapper.get('[aria-label="专业音系与筛选"]').trigger('click');
    expect(button('按声韵调找字')).toBeDefined();
    expect(button('多字逐字注音')).toBeDefined();
    expect(wrapper.find('#entry-search-tools').exists()).toBe(false);
    expect(wrapper.find('#entry-search-filters').exists()).toBe(true);
    expect(wrapper.findAll('.search-lenses')).toHaveLength(1);
    expect(wrapper.find('#entry-search-expert-filters').exists()).toBe(false);
    await button('更多筛选条件').trigger('click');
    expect(wrapper.get('#entry-search-expert-filters').text()).toContain('整理状态');
    await button('不限地区').trigger('click');
    expect(wrapper.vm.filters.dialectId).toBe('');
    expect(shell.props('scopeLabel')).toBe('不限地区');

    await button('使用本站默认').trigger('click');
    expect(wrapper.vm.filters.dialectId).toBe(station.id);
    expect(shell.props('scopeLabel')).toBe('莆仙话');
    wrapper.unmount();
  });

  it('opens regional calculator materials without requiring a catalog topic or numeric ID', async () => {
    const navigateTo = vi.fn();
    vi.stubGlobal('uni', { navigateTo });
    useDialectCapabilities.mockReturnValue({ hasKinship: true });
    const wrapper = mountSearch({
      filters: { ...SearchPage.data().filters, dialectId: city.id },
      dialects: [city],
    });
    const shortcut = () => wrapper.findAll('button').find((row) => row.text() === '亲属称谓计算器');
    await shortcut().trigger('click');
    const url = new URL(navigateTo.mock.calls[0][0].url, 'http://localhost');
    expect(url.pathname).toBe('/pages/collections/details');
    expect(Object.fromEntries(url.searchParams)).toEqual({
      preset: 'kinship', mode: 'calculator', dialect: city.qualified_code,
    });
    productProfile.enabled_tools = [];
    await wrapper.vm.$nextTick();
    expect(shortcut()).toBeUndefined();
    wrapper.unmount();
  });

  it('removes only the requested criterion without submitting draft edits or changing accent', async () => {
    const applied = {
      ...SearchPage.data().filters,
      keyword: '已查词',
      ipa: 'a',
      hasRecording: false,
      source: '来源甲',
      dialectId: city.id,
      dialectMatch: 'exact',
    };
    const wrapper = mountSearch({
      filters: { ...applied, keyword: '未查词', source: '来源乙' },
      requestedFilters: { ...applied },
      appliedFilters: { ...applied },
      dialects: [city],
    });
    const search = vi.spyOn(wrapper.vm, 'search').mockImplementation(({ filters }) => {
      wrapper.vm.requestedFilters = filters;
    });
    await wrapper.get('[aria-label="移除筛选：IPA a"]').trigger('click');
    expect(search).toHaveBeenLastCalledWith({ filters: { ...applied, ipa: '' } });
    await wrapper.get('[aria-label="移除筛选：仅洋面 · 城里"]').trigger('click');
    expect(search).toHaveBeenLastCalledWith({
      filters: {
        ...applied, ipa: '', dialectId: '', dialectMatch: 'subtree',
      },
    });
    expect(wrapper.vm.filters).toMatchObject({
      keyword: '未查词', source: '来源乙', hasRecording: false, ipa: '', dialectId: '',
    });
    wrapper.unmount();
  });

  it('shows applied filters when the panel is closed', async () => {
    const filters = { ...SearchPage.data().filters, dialectId: city.id, hasRecording: true };
    const wrapper = mountSearch({ filters, appliedFilters: filters, dialects: [station, city] });
    expect(wrapper.get('[aria-label="移除筛选：洋面 · 城里"]').exists()).toBe(true);
    expect(wrapper.get('[aria-label="移除筛选：有录音"]').exists()).toBe(true);
    expect(wrapper.find('#entry-search-filters').exists()).toBe(false);
    const search = vi.spyOn(wrapper.vm, 'search').mockImplementation(() => {});
    await wrapper.findAll('button').find((item) => item.text() === '清空筛选').trigger('click');
    expect(wrapper.vm.filters).toMatchObject({ dialectId: '', hasRecording: '' });
    expect(search).toHaveBeenCalledOnce();
    wrapper.unmount();
  });

  it('renders the matched spelling and locality once while keeping alternate tones in the entry', () => {
    const dialect = city;
    const variant = {
      id: 7, dialect, plan_version: 'puxian-v1', plan_romanization: 'bue3',
    };
    const wrapper = mountSearch({
      searched: true,
      entries: [{
        id: 88,
        status: 'reviewed',
        display_writing: '尾',
        usage_dialect: station,
        summary: '',
        pronunciation_variants: [variant, { ...variant, id: 8, plan_romanization: 'bue5' }],
        reading_match: {
          ...variant, kind: 'cross_accent', variant_id: 7, dialect_id: 23, dialect_name: '城里',
        },
      }],
    });
    const result = wrapper.get('.entry-result');
    expect(result.text().match(/bue3/g)).toHaveLength(1);
    expect(result.text().match(/洋面 · 城里/g)).toHaveLength(1);
    expect(result.text()).not.toContain('另有 1 种读音');
    expect(result.get('[data-testid="search-reading-match"]').text()).toBe('跨口音匹配');
    expect(result.find('.entry-result__summary').exists()).toBe(false);
    wrapper.unmount();
  });

  it('shows a documented reading and its actual accent when the preferred accent has no match', () => {
    vi.stubGlobal('getApp', () => ({ globalData: { userInfo: { id: 3, primary_dialect: town } } }));
    vi.stubGlobal('uni', { getStorageSync: (key) => ({ token: 'active', id: 3 }[key]) });
    const wrapper = mountSearch({
      searched: true,
      entries: [{
        id: 88,
        status: 'reviewed',
        display_writing: '尾',
        usage_dialect: city,
        summary: '末尾',
        pronunciation_variants: [{
          id: 7, dialect: city, plan_version: 'puxian-v1', plan_romanization: 'bue3',
        }],
      }],
    });
    const result = wrapper.get('.entry-result');
    expect(result.text()).toContain('末尾');
    expect(result.text()).toContain('洋面 · 城里');
    expect(result.text()).toContain('bue3');
    wrapper.unmount();
  });

  it('prefers Jiangkou within the same writing without narrowing the search region', async () => {
    const jiangkou = { id: 42, name: '江口', qualified_code: '闽.莆仙.莆田.江口' };
    const globalData = { userInfo: { id: 3, primary_dialect: city } };
    vi.stubGlobal('getApp', () => ({ globalData }));
    vi.stubGlobal('uni', { getStorageSync: (key) => ({ token: 'active', id: 3 }[key]) });
    const filters = { ...SearchPage.data().filters, dialectId: station.id };
    const wrapper = mountSearch({
      filters,
      appliedFilters: filters,
      dialects: [station, city, jiangkou],
      searched: true,
      entries: [
        {
          id: 88,
          in_writing_index: true,
          display_writing: '甲禾',
          summary: '月亮',
          usage_dialect: city,
          pronunciation_variants: [{ id: 7, dialect: city, plan_romanization: 'gue3 nio2' }],
        },
        {
          id: 89,
          in_writing_index: true,
          display_writing: '甲禾',
          summary: '月亮',
          usage_dialect: jiangkou,
          pronunciation_variants: [{ id: 8, dialect: jiangkou, plan_romanization: 'ge3 nio5' }],
        },
      ],
    });
    expect(wrapper.findAll('.entry-result')).toHaveLength(1);
    expect(wrapper.get('.entry-result').text()).toContain('洋面 · 城里');
    globalData.userInfo = { id: 3, primary_dialect: jiangkou };
    hydrateAppSessionFromStorage();
    await wrapper.vm.$nextTick();
    expect(wrapper.get('.entry-result').text()).toContain('洋面 · 江口');
    expect(wrapper.get('.entry-result').text()).toContain('ge3');
    expect(wrapper.vm.requestParams(1)).toMatchObject({
      dialect_id: station.id, dialect_scope: 'subtree',
    });
    wrapper.unmount();
  });

  it('refreshes results and the dialect shortcut owner when the live session changes', async () => {
    const storage = { token: 'first', id: 3 };
    const globalData = { id: 3, userInfo: { id: 3, primary_dialect: city } };
    vi.stubGlobal('getApp', () => ({ globalData }));
    vi.stubGlobal('uni', { getStorageSync: (key) => storage[key] });
    hydrateAppSessionFromStorage();
    request.get.mockResolvedValueOnce({ results: [{ id: 102, display_writing: '甲禾', summary: '公开结果' }] });
    const filters = { ...SearchPage.data().filters, keyword: '甲禾' };
    const wrapper = mountSearch({
      filters, requestedFilters: filters, searched: true, entries: [{ id: 101, display_writing: '甲禾', summary: '前一账户结果' }],
    });
    expect(wrapper.vm.dialectOwnerScope).toBe(3);
    expect(wrapper.get('.entry-result').text()).toContain('前一账户结果');

    Object.assign(storage, { token: 'second', id: 4 });
    hydrateAppSessionFromStorage();
    await flushPromises();
    expect(wrapper.vm.dialectOwnerScope).toBe(4);
    expect(wrapper.vm.primaryDialect).toBeNull();
    expect(wrapper.get('.entry-result').text()).toContain('公开结果');
    expect(wrapper.text()).not.toContain('前一账户结果');
    wrapper.unmount();
  });

  it('keeps a distinct matched tone or accent and the original IPA evidence', () => {
    const page = pageContext();
    page.dialects = [station, city, town];
    const variant = { id: 7, dialect: city, plan_romanization: 'bue3' };
    const entry = {
      display_writing: '尾',
      usage_dialect: city,
      reading_match: {
        variant_id: 8,
        dialect_id: city.id,
        kind: 'plan',
        plan_version: 'puxian-v1',
        plan_romanization: 'bue5',
        ipa: 'pue53',
      },
    };
    expect(page.readingMatchPresentation(entry, variant)).toEqual({
      reason: '方案匹配', location: '', spelling: '本调 bue5', ipa: 'pue53',
    });
    entry.reading_match.dialect_id = town.id;
    entry.reading_match.plan_romanization = 'bue3';
    expect(page.readingMatchPresentation(entry, variant)).toMatchObject({
      location: '仙溪 · 城关', spelling: '本调 bue3',
    });
  });

  it('keeps specialist modes visible beside an independent cross-accent filter', async () => {
    useDialectCapabilities.mockReturnValue({});
    const wrapper = mountSearch();
    const button = (label) => wrapper.findAll('button').find((item) => item.text() === label);
    await wrapper.get('#mode-sound').trigger('tap');
    expect(wrapper.vm.searchMode).toBe('sound');
    expect(wrapper.vm.focusSearch).toBe(true);
    expect(button('只看跨口音')).toBeDefined();
    const soundFilter = wrapper.findAll('button').find((item) => item.text() === '只看跨口音');
    await soundFilter.trigger('click');
    expect(wrapper.vm.filters.soundScope).toBe('cross_accent');
    await wrapper.get('#mode-example').trigger('keydown', { key: 'Enter' });
    expect(wrapper.vm.searchMode).toBe('example');
    expect(wrapper.vm.filters.soundScope).toBe('');
    wrapper.unmount();
  });

  it('groups exact writing across pages and opens the writing with the matched entry and reading', async () => {
    const makeEntry = (id, writing, summary, dialect, plan) => ({
      id,
      display_writing: writing,
      in_writing_index: true,
      summary,
      usage_dialect: dialect,
      pronunciation_variants: [{
        id: id + 100, dialect, plan_version: 'v1', plan_romanization: plan,
      }],
    });
    const lead = makeEntry(1, '甲禾', '月亮', city, 'gue3 nio2');
    const second = makeEntry(2, '甲禾', '合成长释义'.repeat(18), town, 'ge3 nio5');
    const unique = makeEntry(3, '乙禾', '另一写法', city, 'gue3 gong1');
    const traditional = makeEntry(4, '月孃', '字面须精确', city, 'gue3 nio2');
    const later = makeEntry(5, '甲禾', '后续页收录', city, 'gue3 nio2');
    lead.book_sources = [{ title: '合成来源', locator: '第 1 页' }];
    lead.concepts = [
      { id: 8, code: 'MONTH', label: '月份' },
      { id: 9, code: 'MOON', label: '月亮' },
    ];
    lead.reading_match = {
      kind: 'cross_accent',
      variant_id: 101,
      dialect_id: city.id,
      plan_version: 'v1',
      plan_romanization: 'gue3 nio2',
    };
    request.get.mockResolvedValueOnce({ results: [later, lead], next: null });
    const navigateTo = vi.fn();
    vi.stubGlobal('uni', { navigateTo });
    const wrapper = mountSearch({
      entries: [lead, unique, traditional, second],
      searched: true,
      total: 5,
      next: '/entries/?page=2',
      appliedFilters: { keyword: '月亮', searchMode: 'concept' },
      concepts: [{ id: 6, label: '天体' }],
    });
    expect(wrapper.findAll('.entry-result')).toHaveLength(3);
    const related = wrapper.get('[data-testid="search-concepts"]');
    expect(related.text()).not.toContain('天体');
    await related.get('button').trigger('click');
    expect(related.text()).toContain('天体');
    expect(wrapper.get('.entry-result').text()).toContain('跨口音匹配');
    expect(wrapper.get('.entry-result').text()).not.toContain('合成来源');
    expect(wrapper.get('.entry-results__summary-title').text()).toBe('已显示 3 个结果');
    expect(wrapper.get('.entry-result').text().match(/月亮/g)).toHaveLength(1);
    const links = related.findAll('#related-sayings button');
    expect(links.map((link) => link.text())).toEqual(['天体', '月份', '月亮']);
    await links[2].trigger('click');
    expect(navigateTo.mock.calls).toEqual([[{ url: '/pages/concepts/details?code=MOON' }]]);
    await links[1].trigger('click');
    expect(navigateTo).toHaveBeenLastCalledWith({ url: '/pages/concepts/details?code=MONTH' });
    await wrapper.findAll('button').find((item) => item.text() === '加载更多词条').trigger('click');
    await flushPromises();
    expect(wrapper.findAll('.entry-result')).toHaveLength(3);
    expect(wrapper.get('.entry-results__summary-title').text()).toBe('找到 3 个结果');
    await wrapper.get('[aria-label="查看写法：甲禾"]').trigger('tap');
    expect(navigateTo).toHaveBeenLastCalledWith({
      url: '/pages/concepts/word?writing=%E7%94%B2%E7%A6%BE&entry=1&reading=101',
    });
    await wrapper.get('[aria-label="查看词条：乙禾"]').trigger('tap');
    expect(navigateTo).toHaveBeenLastCalledWith({
      url: '/pages/concepts/word?writing=%E4%B9%99%E7%A6%BE&entry=3',
    });
    wrapper.unmount();
  });

  it('retains the variant under the chosen prefix without matching an identically prefixed sibling', async () => {
    const first = { ...city, qualified_code: '闽.莆仙.样本.甲', name: '甲' };
    const second = { ...town, qualified_code: '闽.莆仙.样本.甲乙', name: '甲乙' };
    const hits = [
      {
        id: 1,
        display_writing: '甲项',
        usage_dialect: second,
        pronunciation_variants: [{ id: 17, dialect: first }, { id: 18, dialect: second }],
      },
      { id: 2, display_writing: '乙项', usage_dialect: second },
    ];
    const wrapper = mountSearch({
      searched: true,
      appliedFilters: { keyword: '测试', searchMode: 'all' },
      entries: hits,
    });
    expect(wrapper.vm.resultDialects.map((row) => row.qualified_code))
      .toEqual([second.qualified_code, first.qualified_code]);
    wrapper.vm.applyResultPrefix(first.qualified_code);
    await wrapper.vm.$nextTick();
    expect(wrapper.vm.visibleEntries.map(({ id }) => id)).toEqual([1]);
    expect(wrapper.vm.headwordVariants[1].id).toBe(17);

    await wrapper.setData({ appliedFilters: { keyword: 'a', searchMode: 'sound' } });
    await wrapper.setData({
      entries: [{ ...hits[0], reading_match: { variant_id: 18, dialect_id: second.id } }, hits[1]],
    });
    expect(wrapper.vm.visibleEntries).toEqual([]);
    expect(wrapper.findComponent({ name: 'EmptyState' }).props('title')).toBe('这个方言范围暂无匹配词条');
    wrapper.unmount();
  });

  it('opens the exact local reading and gloss from the compact character index', async () => {
    const navigateTo = vi.fn();
    vi.stubGlobal('uni', { navigateTo });
    const local = { id: 7, name: '甲', qualified_code: '测试.甲' };
    const remote = { id: 8, name: '乙', qualified_code: '测试.乙' };
    const result = (id, region, reading) => ({
      id,
      entry_id: id + 10,
      writing: '行',
      region,
      pronunciations: [{
        id: id + 20, region, base_romanization: reading, reading_type: 'literary', status: 'reviewed',
      }],
    });
    request.get.mockResolvedValueOnce({
      results: [{ id: 11, display_writing: '行', in_writing_index: true }],
    }).mockResolvedValueOnce({
      writing: '行',
      results: [result(1, local, 'hang2'), result(2, remote, 'hong5'), result(3, local, 'hang2')],
      senses: [
        { id: 1, gloss: { text: '行业' } },
        { id: 2, gloss: { text: '异地义项' } },
        { id: 3, gloss: { text: '行业' } },
      ],
    });
    const wrapper = mountSearch({ dialects: [local, remote] });
    await wrapper.vm.search({ filters: { keyword: '行', dialectId: 7, dialectMatch: 'exact' } });
    await flushPromises();
    expect(request.get).toHaveBeenCalledWith('/lexicon/forms/', {
      writing: '行', view: 'readings', preferred_dialect_id: 7,
    }, true, { loading: false });
    expect(wrapper.findAll('.reading-index__row')).toHaveLength(1);
    expect(wrapper.find('.entry-result').exists()).toBe(false);
    const row = wrapper.get('.reading-index__row');
    expect(row.get('[aria-label="文读"]').text()).toBe('文');
    ['hang2', '行业', '甲'].forEach((text) => expect(row.text()).toContain(text));
    expect(wrapper.text()).not.toContain('异地义项');
    await row.trigger('keydown', { key: 'Enter' });
    expect(navigateTo).toHaveBeenCalledWith({
      url: '/pages/concepts/word?writing=%E8%A1%8C&entry=11&reading=21',
    });
    wrapper.unmount();
  });

  it('deduplicates corrected writing links and merges them into later results', async () => {
    const navigateTo = vi.fn();
    vi.stubGlobal('uni', { navigateTo });
    const revision = {
      writing: '后', corrected_form: '後', entry_id: 5, questionable: true,
    };
    request.get.mockResolvedValueOnce({
      results: [], revised_writings: [revision, revision, { ...revision, corrected_form: '他' }],
    });
    const wrapper = mountSearch();
    await wrapper.vm.search({ filters: { keyword: '後' } });
    expect(wrapper.find('[data-search-state="empty"]').exists()).toBe(false);
    expect(wrapper.findAll('.entry-result')).toHaveLength(1);
    expect(wrapper.get('.entry-result').text()).toContain('待核');
    await wrapper.setData({ entries: [{ id: 7, display_writing: '后', in_writing_index: true }] });
    expect(wrapper.findAll('.entry-result')).toHaveLength(1);
    await wrapper.get('.entry-result__content').trigger('tap');
    expect(navigateTo).toHaveBeenCalledWith({
      url: '/pages/concepts/word?writing=%E5%90%8E&entry=5',
    });
    wrapper.unmount();
  });

  it('keeps advanced filters on the existing search route', async () => {
    request.get.mockResolvedValueOnce({
      results: [{ id: 11, display_writing: '行', in_writing_index: true }],
    });
    const wrapper = mountSearch();
    await wrapper.vm.search({ filters: { keyword: '行', hasRecording: false } });
    expect(request.get.mock.calls.some(([path]) => path === '/lexicon/forms/')).toBe(false);
    wrapper.unmount();
  });

  it('groups other dialects with their recorded readings and keeps different writings apart', () => {
    useDialectCapabilities.mockReturnValue({});
    const reading = (id, name, romanization) => ({
      id, dialect: { id, name }, base_romanization: romanization,
    });
    const wrapper = mountSearch({
      searched: true,
      entries: [
        {
          id: 1, display_writing: '行', in_writing_index: true, pronunciation_variants: [reading(21, '广州', 'haang4')],
        },
        {
          id: 2, display_writing: '行', in_writing_index: true, pronunciation_variants: [reading(22, '厦门', 'kiann5')],
        },
        { id: 3, display_writing: '行路' },
      ],
    });
    expect(wrapper.findAll('.entry-result')).toHaveLength(2);
    expect(wrapper.get('.entry-result').get('[aria-label="查看写法：行"]').exists()).toBe(true);
    const accents = wrapper.get('.entry-result').text();
    expect(accents).toContain('广州');
    expect(accents).toContain('haang4');
    expect(accents).not.toContain('厦门');
    expect(wrapper.get('[aria-label="查看词条：行路"]').exists()).toBe(true);
    wrapper.unmount();
  });

  it('gives longer headwords a full row and keeps three or four pairs together', () => {
    const entries = [
      ['天光', 'tien1 gong1'],
      ['天光朝', 'tien1 gong1 ziau1'],
      ['天光朝起', 'tien1 gong1 ziau1 ki2'],
      ['天光朝起身', 'tien1 gong1 ziau1 ki2 sing1'],
    ].map(([writing, plan], index) => ({
      id: index + 1,
      display_writing: writing,
      status: 'reviewed',
      usage_dialect: city,
      pronunciation_variants: [{ id: index + 10, dialect: city, plan_romanization: plan }],
    }));
    const wrapper = mountSearch({ searched: true, entries });
    const rows = wrapper.findAll('.entry-result');
    expect(rows.every((row) => row.find('.entry-result__content > .entry-result__body').exists()))
      .toBe(true);
    expect(rows.map((row) => row.findAll('.headword__pair').map((pair) => (
      pair.get('.headword__writing').text()
    )).join(''))).toEqual(entries.map((entry) => entry.display_writing));
    expect(wrapper.find('.headword__pairs--aligned-row').exists()).toBe(false);
    wrapper.unmount();
  });

  it('offers annotation for both whole-word hits and misses without duplicating the action', async () => {
    const filters = { ...SearchPage.data().filters, keyword: '月娘' };
    const wrapper = mountSearch({ filters, searched: true });
    expect(wrapper.get('.search-annotate').text()).toContain('查看「月娘」的逐字本调与文白注音');
    await wrapper.setData({
      entries: [{ id: 2, display_writing: '月娘', summary: '月亮' }],
    });
    expect(wrapper.findAll('.search-annotate')).toHaveLength(1);
    wrapper.vm.filters.keyword = '月！';
    await wrapper.vm.$nextTick();
    expect(wrapper.find('.search-annotate').exists()).toBe(false);
    wrapper.unmount();
  });

  it('keeps same-writing hits without indexed senses individually accessible', async () => {
    const standalone = [
      {
        id: 1, display_writing: '行', in_writing_index: false, summary: '走路',
      },
      { id: 2, display_writing: '行', summary: '行业' },
    ];
    const navigateTo = vi.fn();
    vi.stubGlobal('uni', { navigateTo });
    const wrapper = mountSearch({ searched: true, entries: standalone });
    const details = wrapper.findAll('[aria-label="查看词条：行"]');
    expect(details).toHaveLength(2);
    expect(wrapper.get('.entry-results__summary-title').text()).toBe('找到 2 个结果');
    await details[0].trigger('tap');
    await details[1].trigger('tap');
    expect(navigateTo.mock.calls).toEqual([
      [{ url: '/pages/entries/details?id=1' }],
      [{ url: '/pages/entries/details?id=2' }],
    ]);
    await wrapper.setData({
      entries: [
        { id: 3, display_writing: '行', in_writing_index: true },
        { id: 4, display_writing: '行', in_writing_index: true },
        ...standalone,
      ],
    });
    expect(wrapper.get('[aria-label="查看写法：行"]').exists()).toBe(true);
    expect(wrapper.findAll('[aria-label="查看词条：行"]')).toHaveLength(2);
    wrapper.unmount();
  });

  it('prefers a classified local entry with a gloss unless a specific reading was matched', async () => {
    const literary = {
      id: 1,
      display_writing: '月',
      in_writing_index: true,
      usage_dialect: station,
      book_sources: [{ title: '示例字汇' }],
      pronunciation_variants: [{
        id: 11, dialect: station, plan_version: 'v1', plan_romanization: 'gue2',
      }],
    };
    const local = {
      id: 2,
      display_writing: '月',
      in_writing_index: true,
      usage_dialect: city,
      summary: '月亮。',
      pronunciation_variants: [{
        id: 22, dialect: city, plan_version: 'v1', plan_romanization: 'ga2',
      }],
    };
    const wrapper = mountSearch({ searched: true, entries: [literary, local] });
    expect(wrapper.get('.entry-result').text()).toContain('ga2');
    expect(wrapper.get('.entry-result').text()).toContain('月亮。');
    expect(wrapper.get('.entry-result').text()).not.toContain('gue2');
    await wrapper.setData({
      entries: [{
        ...literary,
        reading_match: {
          kind: 'plan',
          variant_id: 11,
          dialect_id: station.id,
          plan_version: 'v1',
          plan_romanization: 'gue2',
        },
      }, local],
    });
    expect(wrapper.get('.entry-result').text()).toContain('gue2');
    expect(wrapper.get('.entry-result').text()).not.toContain('方案匹配');
    wrapper.unmount();
  });

  it('keeps exact button labels and accessible ornaments on the highlighted bento grid', () => {
    useDialectCapabilities.mockReturnValue({
      hasAtlas: true,
      hasVoiceLookup: true,
      hasSelfTest: true,
      hasKinship: true,
    });
    productProfile.enabled_tools = ['kinship'];
    const wrapper = mountSearch({
      filters: { ...SearchPage.data().filters, dialectId: city.id },
      dialects: [city],
    });
    const grid = wrapper.get('[aria-label="查词工具"]');
    expect(grid.findAll('button').map((node) => node.text())).toEqual([
      '亲属称谓计算器',
      '各地说法',
      '各地读音 & 有声地图',
      '主题集盒',
      '听音找字',
      '方言自测',
    ]);
    expect(grid.get('.shortcut--primary').text()).toBe('亲属称谓计算器');
    expect(grid.find('.shortcut--atlas').exists()).toBe(true);
    expect(grid.find('.shortcut--shelf').exists()).toBe(true);
    const ornaments = grid.findAll('.shortcut__ornament');
    expect(ornaments.length).toBeGreaterThan(0);
    ornaments.forEach((node) => expect(node.attributes('aria-hidden')).toBe('true'));
    wrapper.unmount();
  });

  it('prefills sanitized clue <= 80 chars on empty-state record CTA while keeping exact label', async () => {
    const navigateTo = vi.fn();
    vi.stubGlobal('uni', { navigateTo });
    const longTerm = `  ${'外婆怎么说'.repeat(20)}  `;
    const wrapper = mountSearch({
      searched: true,
      entries: [],
      appliedFilters: { keyword: longTerm, searchMode: 'all' },
    });
    const empty = wrapper.find('[data-search-state="empty"]').findComponent({ name: 'EmptyState' });
    expect(empty.props('actionText')).toBe('录一段，让大家帮忙整理');
    const remember = vi.spyOn(wrapper.vm, 'rememberResultPosition');
    empty.vm.$emit('action');
    expect(remember).toHaveBeenCalledOnce();
    expect(navigateTo).toHaveBeenCalledOnce();
    const url = new URL(navigateTo.mock.calls[0][0].url, 'http://localhost');
    expect(url.pathname).toBe('/pages/recordings/create');
    const clue = url.searchParams.get('initial_gloss');
    expect(Array.from(clue)).toHaveLength(80);
    expect(clue.startsWith('外婆怎么说')).toBe(true);
    wrapper.unmount();
  });

  it.each(['di', 'dṳ̂', '郎ba'])('keeps %s as a clue without search metadata', (keyword) => {
    const navigateTo = vi.fn();
    vi.stubGlobal('uni', { navigateTo });
    const wrapper = mountSearch({
      searched: true,
      entries: [],
      appliedFilters: { keyword, searchMode: 'all', romanization: 'di' },
    });
    wrapper.get('[data-search-state="empty"]').getComponent({ name: 'EmptyState' }).vm.$emit('action');
    const url = new URL(navigateTo.mock.calls[0][0].url, 'http://localhost');
    expect(url.searchParams.get('clue')).toBe(keyword);
    expect(url.searchParams.has('initial_gloss')).toBe(false);
    wrapper.unmount();
  });

  it('searches the confirmed value even before the last change reaches v-model', () => {
    const page = pageContext();
    page.filters.keyword = '郎罢';
    page.search = vi.fn(() => page.filters.keyword);
    expect(page.confirmKeyword({ value: 'di-ah' })).toBe('di-ah');
    expect(page.confirmKeyword('dṳ̂')).toBe('dṳ̂');
    expect(page.confirmKeyword({})).toBe('dṳ̂');
    expect(page.search).toHaveBeenCalledTimes(3);
  });

  it('resets searchMode and soundScope on quickSearch history click without forcing input focus', () => {
    const page = pageContext();
    page.searchMode = 'sound';
    page.filters.soundScope = 'cross_accent';
    page.filters.hasRecording = false;
    page.search = vi.fn();

    page.quickSearch('月亮');

    expect(page.searchMode).toBe('all');
    expect(page.filters.soundScope).toBe('');
    expect(page.filters.keyword).toBe('月亮');
    expect(page.filters.hasRecording).toBe(false);
    expect(page.focusSearch).toBe(false);
    expect(page.search).toHaveBeenCalledOnce();
  });

  it('re-triggers scroll restoration on consecutive returns from the same scrollTop and remembers position on relatedSayings', async () => {
    const navigateTo = vi.fn();
    vi.stubGlobal('uni', { navigateTo });
    const wrapper = mountSearch({
      searched: true,
      entries: [{ id: 1, display_writing: '甲禾', concepts: [{ id: 9, code: 'MOON', label: '月亮' }] }],
      appliedFilters: { keyword: '甲禾', searchMode: 'literal' },
      showRelatedSayings: true,
    });
    const remember = vi.spyOn(wrapper.vm, 'rememberResultPosition');
    await wrapper.get('#related-sayings button').trigger('click');
    expect(remember).toHaveBeenCalledOnce();
    expect(navigateTo).toHaveBeenCalledWith({ url: '/pages/concepts/details?code=MOON' });

    wrapper.vm.searchScrollTop = 360;
    SearchPage.onHide.call(wrapper.vm);
    SearchPage.onShow.call(wrapper.vm);
    expect(wrapper.vm.restoreScrollTop).toBe(-1);
    await wrapper.vm.$nextTick();
    expect(wrapper.vm.restoreScrollTop).toBe(360);
    expect(wrapper.vm.restoreScrollNonce).toBe(1);

    // Second return from the exact same scrollTop must transition again so watchers fire.
    SearchPage.onHide.call(wrapper.vm);
    SearchPage.onShow.call(wrapper.vm);
    expect(wrapper.vm.restoreScrollTop).toBe(-1);
    await wrapper.vm.$nextTick();
    expect(wrapper.vm.restoreScrollTop).toBe(360);
    expect(wrapper.vm.restoreScrollNonce).toBe(2);
    wrapper.unmount();
  });

  it('loads popularEntries on region-scoped zero-query landing and when clearing keyword back to discover state', async () => {
    listAllDialects.mockResolvedValue([station, city]);
    request.get.mockImplementation(async (path) => (
      path === '/entries/popular/'
        ? { results: [{ id: 51, display_writing: '落大雨' }] }
        : { results: [] }
    ));

    const scopedLanding = pageContext();
    await SearchPage.onLoad.call(scopedLanding, { dialect: station.qualified_code });
    await flushPromises();
    expect(scopedLanding.searched).toBe(false);
    expect(scopedLanding.popular).toEqual([{ id: 51, display_writing: '落大雨' }]);

    request.get.mockClear();
    const allLanding = pageContext();
    await SearchPage.onLoad.call(allLanding, { dialect: 'all' });
    await flushPromises();
    expect(allLanding.searched).toBe(false);
    expect(allLanding.popular).toEqual([{ id: 51, display_writing: '落大雨' }]);

    request.get.mockClear();
    const fromKeyword = pageContext();
    await SearchPage.onLoad.call(fromKeyword, { key: '行' });
    await flushPromises();
    expect(fromKeyword.popular).toEqual([]);
    expect(request.get.mock.calls.some(([path]) => path === '/entries/popular/')).toBe(false);

    fromKeyword.filters.keyword = '';
    SearchPage.watch['filters.keyword'].call(fromKeyword, '');
    await flushPromises();
    expect(fromKeyword.searched).toBe(false);
    expect(fromKeyword.popular).toEqual([{ id: 51, display_writing: '落大雨' }]);
  });
});
