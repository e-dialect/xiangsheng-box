// Search terms and source labels in this fixture are invented.
import {
  afterEach, describe, expect, it, vi,
} from 'vitest';
import {
  collectionShareMessage, currentPageShareMessage, entryShareMessage,
  openQQSharedContent, publicPageShareMessage, qqContentShareMessage, recordingShareMessage,
} from '@/services/contentShare';
import { ROUTES } from '@/services/navigation';

const dialect = {
  path_names: ['闽语', '莆仙方言', '仙游'],
  qualified_code: 'private-internal-code',
};

describe('public content share cards', () => {
  it('uses the Entry meaning when the writing is missing and opens that Entry', () => {
    expect(entryShareMessage({
      id: 12, visibility: true, summary: '走路', usage_dialect: dialect,
    })).toEqual({
      title: '词条｜走路 · 仙游',
      path: '/pages/entries/details?id=12',
      query: 'id=12',
    });
  });

  it('uses the Recording meaning and omits contributor information', () => {
    expect(recordingShareMessage({
      id: 34,
      visibility: true,
      original_gloss: '  走路\n 回家 ',
      recorder: { username: 'internal-account' },
    })).toEqual({
      title: '乡音｜走路 回家 · 地区待补充',
      path: '/pages/recordings/details?id=34',
      query: 'id=34',
    });
  });

  it('uses the meaning to distinguish Entries with the same writing', () => {
    expect(entryShareMessage({
      id: 21, visibility: true, display_writing: '行', summary: '步行', usage_dialect: dialect,
    })?.title).toBe('词条｜行 · 步行 · 仙游');
  });

  it('does not create cards for private or withdrawn content', () => {
    expect(entryShareMessage({ id: 1, visibility: false })).toBeNull();
    expect(entryShareMessage({ id: 1, visibility: true, status: 'redirected' })).toBeNull();
    expect(recordingShareMessage({ id: 2 })).toBeNull();
    expect(recordingShareMessage({ id: 2, visibility: true, status: 'rejected' })).toBeNull();
  });

  it('shares a public collection with its saved title and excludes private collections', () => {
    expect(collectionShareMessage({
      id: 7, is_public: true, title: '  春节\n 问候  ', description: '盒签简介',
    })).toEqual({
      title: '集盒｜春节 问候',
      path: '/pages/collections/details?id=7',
      query: 'id=7',
    });
    expect(collectionShareMessage({ id: 7, is_public: false, title: '私人' })).toBeNull();
  });
});

describe('QQ mini-program share destination', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('uses a typed QQ query for public content and omits private destinations', () => {
    const message = entryShareMessage({ id: 12, visibility: true, summary: '走路' });
    expect(qqContentShareMessage(message, 'entry')).toMatchObject({
      query: 'box_share=entry&id=12',
    });
    expect(qqContentShareMessage(null, 'recording')).not.toHaveProperty('query');
  });

  it('opens a shared recording when cold and a shared entry when already open', () => {
    const uni = { reLaunch: vi.fn(), navigateTo: vi.fn() };
    const getCurrentPages = vi.fn(() => []);
    vi.stubGlobal('uni', uni);
    vi.stubGlobal('getCurrentPages', getCurrentPages);
    openQQSharedContent({ box_share: 'recording', id: '34' });
    expect(uni.reLaunch).toHaveBeenCalledWith({ url: '/pages/recordings/details?id=34' });
    getCurrentPages.mockReturnValue([{ route: 'pages/index' }]);
    openQQSharedContent({ box_share: 'entry', id: '12' });
    expect(uni.navigateTo).toHaveBeenCalledWith({ url: '/pages/entries/details?id=12' });
  });

  it('opens a shared public collection from its QQ launch query', () => {
    vi.stubGlobal('uni', { reLaunch: vi.fn(), navigateTo: vi.fn() });
    vi.stubGlobal('getCurrentPages', () => []);
    openQQSharedContent({ box_share: 'collection', id: '19' });
    expect(uni.reLaunch).toHaveBeenCalledWith({ url: '/pages/collections/details?id=19' });
  });

  it('restores only the selected reading and evidence flags on QQ entry links', () => {
    vi.stubGlobal('uni', { reLaunch: vi.fn(), navigateTo: vi.fn() });
    vi.stubGlobal('getCurrentPages', () => [
      { route: 'pages/entries/details', options: { id: 12, reading: '41' } },
    ]);
    const params = {
      box_share: 'entry', id: '12', reading: '42', basis: '1', sense: '7', latitude: 'private', comment: 'draft',
    };
    openQQSharedContent(params);
    openQQSharedContent({ ...params, reading: '43&x=1', basis: '0', sense: '-1' });
    openQQSharedContent({ ...params, box_share: 'recording' });
    expect(uni.navigateTo.mock.calls).toEqual([
      [{ url: '/pages/entries/details?id=12&reading=42&sense=7&basis=1' }],
      [{ url: '/pages/recordings/details?id=12' }],
    ]);
  });

  it('ignores invalid routes and IDs and does not reopen the current item', () => {
    const uni = { reLaunch: vi.fn(), navigateTo: vi.fn() };
    vi.stubGlobal('uni', uni);
    vi.stubGlobal('getCurrentPages', () => [{
      route: 'pages/entries/details', options: { id: 12 },
    }]);
    openQQSharedContent({ box_share: '/pages/users/me', id: '12' });
    openQQSharedContent({ box_share: 'entry', id: '12?private=true' });
    openQQSharedContent({ box_share: 'entry', id: '12' });
    expect(uni.reLaunch).not.toHaveBeenCalled();
    expect(uni.navigateTo).not.toHaveBeenCalled();
  });
});

describe('current page share destinations', () => {
  it('shares a new result without the original kinship path, sex or an earlier result', () => {
    const params = { topic_id: 7, concept: 'fixture-father', view: 'kinship', dialect: 'old' };
    const state = {
      kinshipResult: { label: '祖父', code: 'hinghwa-grandfather' },
      path: 'custom path', sex: 'private', kinshipConcept: 'fixture-father', kinshipDialect: 'pxm',
    };
    const shared = publicPageShareMessage(ROUTES.concepts, params, state);
    expect(shared.path).toBe('/pages/concepts/index?topic_id=7&view=kinship&dialect=pxm&concept=hinghwa-grandfather');
    expect(shared.title).toContain('祖父');
    const fromTool = publicPageShareMessage(ROUTES.localTools, { ...params, tool: 'quiz' }, {
      ...state, tool: 'kinship', currentDialect: { qualified_code: 'new' },
    });
    expect(fromTool.path).toBe('/pages/tools/local?tool=kinship&dialect=new&concept=hinghwa-grandfather');
    state.kinshipResult = null;
    expect(publicPageShareMessage(ROUTES.concepts, params, state).path)
      .toBe('/pages/concepts/index?topic_id=7&view=kinship&dialect=pxm');
    expect(publicPageShareMessage(ROUTES.localTools, { ...params, tool: 'kinship' }, state).path)
      .toBe('/pages/tools/local?tool=kinship&dialect=old');
  });

  it('shares a public concept topic and supports the kinship shelf with only stable options', () => {
    const normal = publicPageShareMessage(ROUTES.concepts, {
      topic_id: '7', q: '亲属', latitude: 'private-coordinate',
    }, { title: '亲属称谓' });
    expect(normal.path).toBe('/pages/concepts/index?topic_id=7&q=%E4%BA%B2%E5%B1%9E');

    const kinship = publicPageShareMessage(ROUTES.concepts, {
      topic_id: '7', view: 'kinship',
    }, {
      shelfView: 'kinship',
      kinshipDialect: 'pxm-xianyou',
      title: '亲属称谓',
      kinshipConcept: 'fixture-father',
    });
    expect(kinship.path).toBe(
      '/pages/concepts/index?topic_id=7&view=kinship&dialect=pxm-xianyou&concept=fixture-father',
    );
  });

  it('shares the active public source and latest submitted term instead of the incoming topic or draft', () => {
    const source = currentPageShareMessage([{
      route: 'pages/concepts/index', options: { source_id: '2', q: '上次' },
      $vm: { mode: 'source', itemId: '2', submittedQuery: '词甲', query: '草稿' },
    }]);
    expect(source.path).toBe('/pages/concepts/index?source_id=2&q=%E8%AF%8D%E7%94%B2');
    expect(publicPageShareMessage(ROUTES.heritage, {}, { section: 'readings' }).query).toBe('section=readings');
    expect(publicPageShareMessage(ROUTES.heritage, {}, { section: 'write', draft: '私下内容' }).query).toBe('');
    expect(publicPageShareMessage(ROUTES.concepts).path).toBe(ROUTES.concepts);
  });

  it('keeps public searches shareable without a browser URL constructor', () => {
    vi.stubGlobal('URL', undefined);
    try {
      const search = (path) => publicPageShareMessage(ROUTES.search, {}, { keywordShare: { path } });
      expect(search('/pages/search?key=fimo').path).toContain('sharedKeyword=fimo');
      expect(search('/pages/search?key=%GG').path).toBe(ROUTES.home);
      expect(search('https://invalid.example/pages/search?key=fimo').path).toBe(ROUTES.home);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it('shares concept map and comparison views using only validated identifiers', () => {
    const map = publicPageShareMessage(ROUTES.conceptDetail, {
      code: 'family_relation', view: 'map', compare: '1', exact: 'secret',
    });
    expect(map.path).toBe(
      '/pages/concepts/details?code=family_relation&view=map&compare=1',
    );
    expect(publicPageShareMessage(ROUTES.conceptDetail, { code: '../private' }).path)
      .toBe(ROUTES.home);
  });

  it('shares search mode and applied public filters, dropping unknown fields', () => {
    const result = publicPageShareMessage(ROUTES.search, { mode: 'example' }, {
      searchMode: 'example',
      submittedKeyword: '行',
      appliedFilters: { dialectId: '12', hasRecording: false, owner: 'private-user' },
      keywordShare: { path: '/pages/search?key=%E8%A1%8C' },
    });
    const url = new URL(result.path, 'https://example.test');
    expect(url.searchParams.get('mode')).toBe('example');
    expect(url.searchParams.get('sharedKeyword')).toBe('行');
    expect(JSON.parse(url.searchParams.get('filters'))).toEqual({
      dialectId: '12', hasRecording: false,
    });
    expect(result.path).not.toContain('private-user');
  });

  it('includes the selected accent scope only in shared reading searches', () => {
    const share = (searchMode) => publicPageShareMessage(ROUTES.search, {}, {
      searchMode,
      submittedKeyword: 'fimo',
      appliedFilters: { soundScope: 'cross_accent' },
      keywordShare: { path: '/pages/search?key=fimo' },
    });
    expect(share('sound').path).toContain('sound_scope=cross_accent');
    expect(share('sound').query).toContain('sharedKeyword=fimo');
    expect(share('literal').path).not.toContain('sound_scope');
  });

  it('omits private kinship, synthesis, and article state from links', () => {
    expect(publicPageShareMessage(ROUTES.localTools, {
      tool: 'kinship', relation: 'private relationship',
    }).path).toBe('/pages/tools/local?tool=kinship');
    expect(publicPageShareMessage(ROUTES.citySpeech, {
      text: 'private synthesis text', audio: '/private/file.mp3',
    }).path).toBe(ROUTES.citySpeech);
    expect(publicPageShareMessage(ROUTES.heritageArticle, { id: '5' }, {
      article: {
        id: 5, visible: true, published: false, title: '草稿',
      },
    }).path).toBe(ROUTES.home);
    expect(publicPageShareMessage(ROUTES.heritageArticle, { id: '5' }, {
      article: {
        id: 5, visible: true, published: true, title: '公开文章',
      },
    }).path).toBe('/pages/heritage/article?id=5');
  });

  it('shares valid public exam results and sends private pages home', () => {
    const shareId = 'abcdefghijklmnopqrstuvwx';
    expect(publicPageShareMessage(ROUTES.examReport, { id: shareId }).path)
      .toBe(`/pages/exams/report?id=${shareId}`);
    expect(publicPageShareMessage(ROUTES.examReport, { id: 'private-token' }).path)
      .toBe(ROUTES.home);
    expect(currentPageShareMessage([{ route: 'pages/users/me', options: { id: 9 } }]).path)
      .toBe(ROUTES.home);
    expect(currentPageShareMessage([]).path).toBe(ROUTES.home);
  });

  it('keeps supported quiz and local dialect codes without carrying calculator state', () => {
    const quiz = publicPageShareMessage(ROUTES.localTools, { tool: 'quiz' }, {
      shareMessage: {
        path: '/pages/tools/local?dialect=%E9%97%BD.%E8%8E%86%E4%BB%99&tool=quiz&quiz=quiz-v1',
      },
    });
    expect(quiz.path).toBe(
      '/pages/tools/local?dialect=%E9%97%BD.%E8%8E%86%E4%BB%99&tool=quiz&quiz=quiz-v1',
    );
    expect(publicPageShareMessage(ROUTES.localTools, {
      tool: 'kinship', dialect: '闽.莆仙', concept: 'fixture-father', relation: 'private',
    }).path).toBe(
      '/pages/tools/local?tool=kinship&dialect=%E9%97%BD.%E8%8E%86%E4%BB%99&concept=fixture-father',
    );
  });
});
