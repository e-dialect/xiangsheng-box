import { mount, shallowMount } from '@vue/test-utils';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import rawRequest from '@/utils/rawRequest';
import * as canvasPainter from '@/utils/posterCanvas';
import * as platform from '@/services/platform';
import LexiconPoster from '@/components/lexicon/LexiconPoster.vue';
import WordPage from '@/pages/concepts/word.vue';
import { canUseMiniPosterCanvas, saveMiniPosterToAlbum } from '@/utils/miniPosterCanvas';
import lexiconPosterFields, { comparisonRows } from '@/services/lexiconPoster';

vi.mock('@/utils/rawRequest', () => ({ default: { get: vi.fn() } }));
vi.mock('@tdesign/uniapp/common/shared/qrcode/qrcodegen.js', async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    Ecc: { MEDIUM: 1 },
    QrSegment: { makeSegments: (url) => [url] },
    QrCode: {
      encodeSegments: () => ({
        getModules: () => Array.from({ length: 21 }, () => Array(21).fill(false)),
      }),
    },
  };
});

const origin = 'https://example.invalid/path?token=secret';
const target = {
  kind: 'entry', id: 12, reading: 5, sense: 8,
};
const variant = {
  id: 5,
  status: 'reviewed',
  plan_romanization: 'lo2 ho3',
  dialect: { id: 5, name: '东边' },
  created_by: 'secret',
};
const entry = {
  id: 12,
  status: 'reviewed',
  visibility: true,
  publication_state: 'public',
  display_writing: '落雨',
  summary: 'secret',
  in_writing_index: true,
  senses: [{ id: 8, status: 'reviewed', gloss: '下雨' }],
  pronunciation_variants: [variant],
  book_sources: [{ title: 'secret' }],
};
const concept = { id: 1, label: '降雨', definition: 'secret' };
function expression(id, name, writing = '落雨') {
  return {
    id,
    entry_id: id,
    writing,
    relation_type: 'exact',
    recordings: [{ url: 'secret' }],
    pronunciations: [{ ...variant, id, region: { id, name, path_names: [name] } }],
  };
}
const rows = [
  expression(1, '东边'), expression(2, '东边'), expression(3, '北边'),
  expression(4, '南边', '下雨'), expression(5, '西边'), expression(6, '河口'), expression(7, '山口'),
];

describe('public dictionary cards', () => {
  beforeEach(() => {
    vi.stubGlobal('uni', { getStorageSync: () => '' });
    rawRequest.get.mockReset();
  });
  afterEach(() => { vi.unstubAllGlobals(); });

  it('re-reads only the public selection, including the exact sense and reading', async () => {
    rawRequest.get.mockResolvedValue(entry);
    const fields = await lexiconPosterFields(target, origin);
    expect(rawRequest.get).toHaveBeenCalledWith(
      '/entries/12/',
      { include_writing_index: 1 },
      { auth: false, visitor: false, loading: false },
    );
    expect(fields.url).toBe('https://example.invalid/pages/entries/details?id=12&reading=5&sense=8');
    expect(fields.gloss).toBe('下雨');
    expect(fields.units.map((unit) => unit.syllable)).toEqual(['lo2', 'ho3']);
    expect(JSON.stringify(fields)).not.toContain('secret');
  });

  it.each([
    { id: 50 }, { visibility: false }, { is_test: true }, { status: 'draft' },
    { publication_state: 'private' }, { in_writing_index: false }, { senses: [] },
    { senses: [{ id: 8, status: 'pending' }] },
    { pronunciation_variants: [{ ...variant, status: 'rejected' }] },
    { pronunciation_variants: [{ ...variant, inferred: true }] },
    { pronunciation_variants: [{ ...variant, id: 4 }] },
  ])('rejects unavailable entries and stale selections %j', async (change) => {
    rawRequest.get.mockResolvedValue({ ...entry, ...change });
    expect(await lexiconPosterFields(target, origin)).toBeNull();
  });

  it('does not guess a reading or pair an ambiguous gloss with the chosen reading', async () => {
    rawRequest.get.mockResolvedValue({
      ...entry, pronunciation_variants: [variant, { ...variant, id: 7 }],
    });
    const plain = await lexiconPosterFields({ ...target, sense: 0, reading: 0 }, origin);
    expect(plain.units).toEqual([]);
    expect(plain.url).toBe('https://example.invalid/pages/entries/details?id=12');
    expect((await lexiconPosterFields({ ...target, sense: 0 }, origin)).gloss).toBe('');
  });

  it('prioritises different words, excludes related and disputed readings, caps regions', async () => {
    rawRequest.get.mockResolvedValueOnce(concept).mockResolvedValueOnce({ results: rows });
    const card = await lexiconPosterFields({ kind: 'concept', id: 1 }, origin);
    expect(card.url).toBe('https://example.invalid/pages/concepts/details?id=1&view=map');
    expect(card.regions.map((item) => item.dialect)).toEqual(['东边', '南边', '北边', '西边', '河口']);
    expect(JSON.stringify(card)).not.toContain('secret');
    expect(comparisonRows([
      { ...rows[0], relation_type: 'related' }, { ...rows[1], revision: { questionable: true } },
      { ...rows[2], pronunciations: [{ ...variant, status: 'draft', region: { name: '南边' } }] },
    ])).toEqual([]);
    rawRequest.get.mock.calls.forEach(([, , options]) => {
      expect(options).toMatchObject({ auth: false, visitor: false });
    });
  });

  it('does not fabricate extra regions, accept wrong concepts or fetch malformed ids', async () => {
    const request = { kind: 'concept', id: 1 };
    expect(await lexiconPosterFields({ ...request, id: '1?secret' }, origin)).toBeNull();
    expect(rawRequest.get).not.toHaveBeenCalled();
    rawRequest.get.mockResolvedValueOnce(concept)
      .mockResolvedValueOnce({ results: rows.slice(0, 3) });
    expect(await lexiconPosterFields(request, origin)).toBeNull();
    rawRequest.get.mockResolvedValueOnce({ ...concept, id: 2 })
      .mockResolvedValueOnce({ results: rows });
    expect(await lexiconPosterFields(request, origin)).toBeNull();
  });
});

describe('mini-program word card poster canvas and save', () => {
  const miniOrigin = 'https://mini.example.invalid/app';

  beforeEach(() => {
    vi.stubEnv('VITE_H5_BASE_URL', miniOrigin);
    rawRequest.get.mockReset();
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it('builds poster URLs with miniPosterBase when global URL is unavailable', async () => {
    vi.stubGlobal('URL', undefined);
    vi.stubGlobal('uni', { getStorageSync: () => '' });
    rawRequest.get.mockResolvedValue(entry);
    const fields = await lexiconPosterFields(target);
    expect(fields.url).toBe(`${miniOrigin}/pages/entries/details?id=12&reading=5&sense=8`);
    rawRequest.get.mockResolvedValueOnce(concept).mockResolvedValueOnce({ results: rows });
    const card = await lexiconPosterFields({ kind: 'concept', id: 1 });
    expect(card.url).toBe(`${miniOrigin}/pages/concepts/details?id=1&view=map`);
  });

  it('puts Box Rare Han first in poster serif fonts and supports accent override', () => {
    const fonts = [];
    const ctx = {
      fillStyle: '',
      strokeStyle: '',
      globalAlpha: 1,
      textAlign: '',
      set font(value) { fonts.push(value); },
      get font() { return fonts[fonts.length - 1] || ''; },
      fillRect: vi.fn(),
      strokeRect: vi.fn(),
      fillText: vi.fn(),
      beginPath: vi.fn(),
      moveTo: vi.fn(),
      lineTo: vi.fn(),
      bezierCurveTo: vi.fn(),
      arc: vi.fn(),
      fill: vi.fn(),
    };
    const origCreate = document.createElement.bind(document);
    vi.spyOn(document, 'createElement').mockImplementation((tag) => (
      tag === 'canvas' ? { getContext: () => ctx, toDataURL: () => 'data:image/png;base64,ok' } : origCreate(tag)
    ));
    vi.stubGlobal('getComputedStyle', undefined);
    expect(canvasPainter.default({
      url: miniOrigin, title: '𤻼甲', units: [], gloss: '测试', dialect: '莆田', caption: '扫码查词条',
    }, null, '#1f5c43')).toBe('data:image/png;base64,ok');
    expect(fonts.some((f) => f.includes('"Box Rare Han"'))).toBe(true);
    expect(ctx.fillStyle).toBeDefined();
  });

  it('renders offscreen 2D canvas and saves to album in WeChat mode', async () => {
    vi.spyOn(platform, 'isWechatMiniProgram').mockReturnValue(true);
    const paint = vi.spyOn(canvasPainter, 'paintPoster').mockImplementation(() => {});
    const canvas = {};
    const query = {
      in: vi.fn(() => query),
      select: vi.fn(() => query),
      fields: vi.fn((_opts, done) => {
        done({ node: canvas });
        return query;
      }),
      exec: vi.fn(),
    };
    const canvasToTempFilePath = vi.fn(({ success }) => success({ tempFilePath: 'wxfile://lex.png' }));
    const saveImageToPhotosAlbum = vi.fn(({ success }) => success());
    const showToast = vi.fn();
    vi.stubGlobal('wx', { canvasToTempFilePath });
    vi.stubGlobal('uni', {
      createSelectorQuery: () => query,
      getStorageSync: () => '',
      saveImageToPhotosAlbum,
      showToast,
    });
    expect(canUseMiniPosterCanvas()).toBe(true);

    rawRequest.get.mockResolvedValue(entry);
    const wrapper = mount(LexiconPoster, {
      props: {
        kind: 'entry', id: 12, reading: 5, sense: 8,
      },
      global: { stubs: { TPopup: { template: '<div><slot /></div>' } } },
    });
    expect(wrapper.find('canvas#lexicon-poster-canvas').exists()).toBe(true);

    await wrapper.vm.make(false);
    expect(paint).toHaveBeenCalledWith(canvas, expect.objectContaining({
      url: `${miniOrigin}/pages/entries/details?id=12&reading=5&sense=8`,
    }), expect.any(String));
    expect(canvasToTempFilePath).toHaveBeenCalledWith(expect.objectContaining({
      canvas, fileType: 'png', width: 1080, height: 1350, destWidth: 1080, destHeight: 1350,
    }));
    expect(wrapper.find('image.lexicon-poster__image').attributes('mode')).toBe('widthFix');
    expect(saveImageToPhotosAlbum).not.toHaveBeenCalled();

    await wrapper.vm.make(true);
    expect(saveImageToPhotosAlbum).toHaveBeenCalledWith(expect.objectContaining({
      filePath: 'wxfile://lex.png',
    }));
    expect(showToast).toHaveBeenCalledWith(expect.objectContaining({
      title: '卡片已保存到相册',
    }));
    wrapper.unmount();
  });

  it('guides openSetting when album permission was denied and handles refusal', async () => {
    const saveImageToPhotosAlbum = vi.fn(({ success }) => success());
    const openSetting = vi.fn(({ success }) => (
      success({ authSetting: { 'scope.writePhotosAlbum': true } })
    ));
    vi.stubGlobal('uni', {
      getSetting: ({ success }) => success({ authSetting: { 'scope.writePhotosAlbum': false } }),
      showModal: ({ success }) => success({ confirm: true }),
      openSetting,
      saveImageToPhotosAlbum,
    });
    expect(await saveMiniPosterToAlbum('wxfile://lex.png')).toEqual({
      saved: true, denied: false, openedSettings: true,
    });
    expect(openSetting).toHaveBeenCalledTimes(1);
    expect(saveImageToPhotosAlbum).toHaveBeenCalledTimes(1);

    // User cancels setting prompt.
    vi.stubGlobal('uni', {
      getSetting: ({ success }) => success({ authSetting: { 'scope.writePhotosAlbum': false } }),
      showModal: ({ success }) => success({ confirm: false }),
      openSetting: vi.fn(),
      saveImageToPhotosAlbum: vi.fn(),
    });
    expect(await saveMiniPosterToAlbum('wxfile://lex.png')).toEqual({
      saved: false, denied: true, openedSettings: false,
    });

    // Save itself fails with auth deny.
    vi.stubGlobal('uni', {
      saveImageToPhotosAlbum: ({ fail }) => fail({ errMsg: 'saveImageToPhotosAlbum:fail auth deny' }),
    });
    expect(await saveMiniPosterToAlbum('wxfile://lex.png')).toEqual({
      saved: false, denied: true, openedSettings: false,
    });
  });

  it('recreates the native word-page poster when the selected sense changes', async () => {
    vi.spyOn(platform, 'isWechatMiniProgram').mockReturnValue(true);
    vi.stubGlobal('wx', { canvasToTempFilePath: vi.fn() });
    vi.stubGlobal('uni', { getStorageSync: () => '', $on: vi.fn(), $off: vi.fn() });
    const region = { id: 5, name: '东边', qualified_code: '示例.东边' };
    const form = {
      entry_id: 12,
      writing: '落雨',
      region,
      pronunciations: [{ ...variant, region }],
      recordings: [],
    };
    const forms = [
      { ...form, id: 8, gloss: '下雨', concepts: [{ id: 101, relation_type: 'exact' }] },
      { ...form, id: 9, gloss: '比喻', concepts: [{ id: 102, relation_type: 'exact' }] },
    ];
    rawRequest.get.mockResolvedValue({
      ...entry,
      senses: [...entry.senses, { id: 9, status: 'reviewed', gloss: '比喻' }],
    });
    const wrapper = shallowMount(WordPage, {
      global: { stubs: { PageShell: { template: '<main><slot /></main>' } } },
    });
    await wrapper.setData({
      writing: '落雨', rows: forms, sharedReading: true,
      preferred: { entry: 12, reading: 5, sense: 8 },
    });
    const first = wrapper.findComponent(LexiconPoster);
    expect(first.props()).toMatchObject({ id: 12, reading: 5, sense: 8 });
    const firstInstance = first.vm;
    const firstFields = await lexiconPosterFields(first.props(), miniOrigin);
    expect(firstFields.gloss).toBe('下雨');
    expect(firstFields.url).toContain('sense=8');

    await wrapper.setData({ preferred: { entry: 12, reading: 5, sense: 9 } });
    const second = wrapper.findComponent(LexiconPoster);
    expect(second.props()).toMatchObject({ id: 12, reading: 5, sense: 9 });
    expect(second.vm).not.toBe(firstInstance);
    const secondFields = await lexiconPosterFields(second.props(), miniOrigin);
    expect(secondFields.gloss).toBe('比喻');
    expect(secondFields.url).toContain('sense=9');
    wrapper.unmount();
  });

  it.each([
    ['draft', { status: 'draft' }, {}, false, true],
    ['disputed', { status: 'disputed' }, {}, false, true],
    ['questionable variant', { status: 'reviewed', questionable: true }, {}, false, true],
    ['inferred variant', { status: 'reviewed', inferred: true }, {}, false, true],
    ['disputed active sound', { status: 'reviewed' }, { active: { disputed: true } }, false, true],
    ['questionable active sound', { status: 'reviewed' }, { active: { questionable: true } }, false, true],
    ['inferred active family', { status: 'reviewed' }, { activeFamily: { selection: { inferred: true } } }, false, true],
    ['questionable revision', { status: 'reviewed' }, { revision: { questionable: true } }, false, true],
    ['reviewed eligible reading', { status: 'reviewed' }, {}, true, false],
  ])('keeps server preview on word page for %s reading', (_label, variantPatch, extra, expectPoster, expectPreview) => {
    vi.spyOn(platform, 'isWechatMiniProgram').mockReturnValue(true);
    vi.stubGlobal('wx', { canvasToTempFilePath: vi.fn() });
    const original = { id: '12', reading: 5, key: '12-5' };
    const vm = {
      writing: '落雨',
      posterEntryId: 12,
      posterReadingId: 5,
      primaryRecord: original,
      wordCard: 'https://mini.example.invalid/lexicon/word-card.png?entry_id=12&reading=5',
      active: { originals: [original], ...(extra.active || {}) },
      activeFamily: extra.activeFamily || { selection: { inferred: false } },
      rows: [{
        id: 8,
        entry_id: 12,
        writing: '落雨',
        revision: extra.revision || null,
        pronunciations: [{ ...variant, ...variantPatch }],
      }],
    };
    const canMake = WordPage.computed.canMakePoster.call(vm);
    const showPreview = WordPage.computed.showPreviewCard.call({ ...vm, canMakePoster: canMake });
    expect(canMake).toBe(expectPoster);
    expect(showPreview).toBe(expectPreview);
  });
});
