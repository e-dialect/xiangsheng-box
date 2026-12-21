import {
  afterEach, describe, expect, it, vi,
} from 'vitest';

vi.mock('station-materials.json', () => import('../fixtures/stationExample'));

import {
  collectionShareMessage, currentPageShareMessage, entryShareMessage,
  openQQSharedContent, publicPageShareMessage, qqContentShareMessage, recordingShareMessage,
} from '@/services/contentShare';
import { ROUTES } from '@/services/navigation';
import { fallbackProductProfile, productProfile } from '@/services/productProfile';

describe.each([
  ['box.test.example.invalid', '乡声集盒'],
  ['pxm.test.example.invalid', '兴化语记'],
])('recording shares on %s', (host, name) => {
  const original = { key: productProfile.key, name: productProfile.name };
  afterEach(() => Object.assign(productProfile, original));

  it('shares legacy and published audio but falls back to the station home after withdrawal', () => {
    const profile = fallbackProductProfile(host);
    Object.assign(productProfile, { key: profile.key, name: profile.name });
    const legacy = { id: 34, visibility: true, original_gloss: '走路' };
    const card = recordingShareMessage(legacy);
    expect(card).toMatchObject({
      title: `乡音｜走路 · 地区待补充 · ${name}`,
      path: '/pages/recordings/details?id=34',
    });
    expect(card.query).toBe('id=34');
    const published = { ...legacy, status: 'published' };
    expect(recordingShareMessage(published)).toEqual({
      ...card,
      path: '/pages/recordings/details?id=34&share_kind=recording',
      query: 'id=34&share_kind=recording',
    });
    expect(recordingShareMessage({ ...published, is_test: true })).toBeNull();
    expect(recordingShareMessage({ ...published, id: '34&extra=1' })).toBeNull();
    for (const status of ['draft', 'disputed', 'rejected', 'withdrawn', 'unknown', '', null]) {
      const recording = { ...legacy, status };
      expect(recordingShareMessage(recording)).toBeNull();
      expect(publicPageShareMessage(ROUTES.recordingDetail, { id: '34' }, { recording }))
        .toEqual({ title: name, path: ROUTES.home });
    }
    expect(recordingShareMessage({ ...legacy, status: 'published', visibility: false })).toBeNull();
  });
});

const dialect = {
  path_names: ['闽语', '莆仙方言', '仙游'],
  qualified_code: 'private-internal-code',
};

describe('public content share cards', () => {
  it('shares only public selections from the accent catalog, for any dialect', () => {
    const left = '示例语.北片.甲点';
    const right = '示例语.南片.乙点';
    const page = { publicShareOptions: () => ({ left, right, token: 'sensitive' }) };
    const result = publicPageShareMessage(ROUTES.accents, { left: 'unknown' }, page);
    expect(result.path).toBe(ROUTES.accents + '?left=' + encodeURIComponent(left)
      + '&right=' + encodeURIComponent(right));
    expect(result.title).not.toContain('莆仙');
    const speech = publicPageShareMessage(ROUTES.synthesizer, { text: 'private' }, {
      publicShareOptions: () => ({ accent: left }),
    });
    expect(speech.path).toBe(ROUTES.synthesizer + '?accent=' + encodeURIComponent(left));
    expect(publicPageShareMessage(ROUTES.accents, { left, right }).path).toBe(ROUTES.accents);
    for (const invalid of ['x&token=secret', 'a..b', 'dialect/recording', 'a'.repeat(121)]) {
      expect(publicPageShareMessage(ROUTES.accents, {}, {
        publicShareOptions: () => ({ left: invalid, right }),
      }).path).toBe(ROUTES.accents);
    }
  });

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

  it('uses the attested microzone without the recording address or coordinates', () => {
    expect(recordingShareMessage({
      id: 34,
      visibility: true,
      original_gloss: '示例',
      usage_dialect: { qualified_code: '闽.莆仙.仙游.城关' },
      recorded_place: { name: '示例镇' },
      private_location: { local_place_id: 74, latitude: 23.4 },
    })).toEqual({
      title: '乡音｜示例 · 鲤城微片',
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
    openQQSharedContent({
      ...params, reading: '43&x=1', basis: '0', sense: '-1',
    });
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
    const params = {
      topic_id: 7, concept: 'hinghwa-father', preset: 'kinship', dialect: 'old',
    };
    const state = {
      official: true,
      topicId: 7,
      preset: 'kinship',
      officialMetadata: { mode: 'calculator', dialect: 'new', kinship: true },
      kinshipResult: { label: '祖父', code: 'hinghwa-grandfather' },
      path: 'custom path',
      sex: 'private',
      initialConcept: 'hinghwa-father',
    };
    const shared = publicPageShareMessage(ROUTES.collectionDetail, params, state);
    expect(shared.path).toBe('/pages/collections/details?preset=kinship&mode=calculator&concept=hinghwa-grandfather&topic_id=7&dialect=new');
    expect(shared.title).toContain('祖父');
    state.kinshipResult = null;
    expect(publicPageShareMessage(ROUTES.collectionDetail, params, state).path)
      .toBe('/pages/collections/details?preset=kinship&mode=calculator&topic_id=7&dialect=new');
    const pending = { ...state, officialMetadata: null };
    expect(publicPageShareMessage(ROUTES.collectionDetail, params, pending).path).toBe(ROUTES.home);
  });

  it('shares a resolved official topic or public custom box and drops edits and coordinates', () => {
    const normal = publicPageShareMessage(ROUTES.collectionDetail, {
      topic_id: '7', q: '亲属', latitude: 'private-coordinate',
    }, { official: true, topicId: 7, officialMetadata: { title: '亲属称谓', mode: 'comparison' } });
    expect(normal.path).toBe('/pages/collections/details?mode=comparison&topic_id=7');
    const box = { id: 7, title: '公开集盒', is_public: true };
    expect(publicPageShareMessage(ROUTES.collectionDetail, {}, { box, form: { title: '私下草稿' } }).path)
      .toBe('/pages/collections/details?id=7');
    box.is_public = false;
    expect(publicPageShareMessage(ROUTES.collectionDetail, {}, { box }).path).toBe(ROUTES.home);
  });

  it('shares the active public source and latest submitted term instead of the incoming topic or draft', () => {
    const source = currentPageShareMessage([{
      route: 'pages/concepts/index',
      options: { source_id: '2', q: '上次' },
      $vm: {
        mode: 'source', itemId: '2', submittedQuery: '甲禾', query: '草稿',
      },
    }]);
    expect(source.path).toBe('/pages/concepts/index?source_id=2&q=%E7%94%B2%E7%A6%BE');
    expect(publicPageShareMessage(ROUTES.characterReadings, {}, { input: '私下内容' }).path)
      .toBe(ROUTES.characterReadings);
    expect(publicPageShareMessage(ROUTES.record, { tab: 'write' }, { draft: '私下内容' }).path)
      .toBe(ROUTES.home);
    expect(publicPageShareMessage(ROUTES.concepts).path).toBe(ROUTES.concepts);
  });

  it('keeps public searches shareable without a browser URL constructor', () => {
    vi.stubGlobal('URL', undefined);
    try {
      const search = (path) => publicPageShareMessage(ROUTES.search, {}, {
        keywordShare: { path },
      });
      expect(search('/pages/search?key=buai').path).toContain('sharedKeyword=buai');
      expect(search('/pages/search?key=%GG').path).toBe(ROUTES.home);
      expect(search('https://invalid.example/pages/search?key=buai').path).toBe(ROUTES.home);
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
      submittedKeyword: 'buai',
      appliedFilters: { soundScope: 'cross_accent' },
      keywordShare: { path: '/pages/search?key=buai' },
    });
    expect(share('sound').path).toContain('sound_scope=cross_accent');
    expect(share('sound').query).toContain('sharedKeyword=buai');
    expect(share('literal').path).not.toContain('sound_scope');
  });

  it('omits private kinship, synthesis, and article state from links', () => {
    expect(publicPageShareMessage(ROUTES.collectionDetail, {
      preset: 'kinship', relation: 'private relationship',
    }, { official: true, preset: 'kinship', officialMetadata: { mode: 'calculator' } }).path)
      .toBe('/pages/collections/details?preset=kinship&mode=calculator');
    expect(publicPageShareMessage(ROUTES.synthesizer, {
      text: 'private synthesis text', audio: '/private/file.mp3',
    }).path).toBe(ROUTES.synthesizer);
    expect(publicPageShareMessage(ROUTES.articleDetail, { id: '5' }, {
      article: {
        id: 5, visible: true, published: false, title: '草稿',
      },
    }).path).toBe(ROUTES.home);
    expect(publicPageShareMessage(ROUTES.articleDetail, { id: '5' }, {
      article: {
        id: 5, visible: true, published: true, title: '公开文章',
      },
    }).path).toBe('/pages/articles/details?id=5');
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
    const quiz = publicPageShareMessage(ROUTES.phonologyFilter, { tool: 'quiz' }, {
      shareMessage: {
        path: '/pages/phonology/filter?dialect=%E9%97%BD.%E8%8E%86%E4%BB%99&tool=quiz&quiz=quiz-v1',
      },
    });
    expect(quiz.path).toBe(
      '/pages/phonology/filter?dialect=%E9%97%BD.%E8%8E%86%E4%BB%99&tool=quiz&quiz=quiz-v1',
    );
    const result = publicPageShareMessage(ROUTES.collectionDetail, {}, {
      official: true,
      preset: 'kinship',
      relation: 'private',
      officialMetadata: { dialect: '闽.莆仙', mode: 'calculator' },
      kinshipResult: { code: 'hinghwa-father' },
    });
    expect(result.path).toBe(
      '/pages/collections/details?preset=kinship&mode=calculator&concept=hinghwa-father&dialect=%E9%97%BD.%E8%8E%86%E4%BB%99',
    );
    vi.stubGlobal('uni', { reLaunch: vi.fn() });
    vi.stubGlobal('getCurrentPages', () => []);
    openQQSharedContent({
      box_share: 'collection',
      preset: 'kinship',
      dialect: '闽.莆仙',
      concept: 'hinghwa-father',
      relation: 'private',
      sex: 'private',
    });
    expect(uni.reLaunch).toHaveBeenCalledWith({ url: result.path });
  });
});
