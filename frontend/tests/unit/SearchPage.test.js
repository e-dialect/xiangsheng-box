import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';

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
  };
}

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
    Object.assign(page.filters, { keyword: '草稿', status: 'draft', dialectMatch: 'exact', dialectId: 4 });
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
  });

  it('applies the local browse default without changing an explicitly selected or cleared region', async () => {
    const dialects = [
      { id: 20, name: '莆仙方言', qualified_code: '闽.莆仙' },
      { id: 23, name: '城里', qualified_code: '闽.莆仙.莆田.城里' },
    ];
    listAllDialects.mockResolvedValue(dialects);
    Object.assign(productProfile, fallbackProductProfile('pxm.test.edialect.top'));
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
      const legacyShare = pageContext();
      await legacyShare.initializeSiteScope({ key: '行' });
      expect(legacyShare.filters.dialectId).toBe('');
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
    const target = { key: 'pxm', name: '兴化语记', origin: 'https://pxm.test.edialect.top' };
    const params = SearchPage.computed.productSwitchParams.call(source);
    const url = productSwitchUrl(target, { pathname: '/pages/search' }, '/', params);
    const query = Object.fromEntries(new URL(url).searchParams);
    expect(query.keywords).toBe('红团');
    expect(dialectId ? query.dialect_id : query.dialect).toBe(dialectId || 'all');
    Object.assign(productProfile, fallbackProductProfile('pxm.test.edialect.top'));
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
    Object.assign(productProfile, fallbackProductProfile('pxm.test.edialect.top'));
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
      search: '行', dialect_id: 23, dialect_scope: 'exact', page: number,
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
    request.get.mockResolvedValueOnce({ results: [{ id: 1 }], next: '/entries/?page=2' });
    await page.search();
    request.get.mockReturnValueOnce(oldNext.promise);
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
});
