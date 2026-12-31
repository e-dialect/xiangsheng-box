import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';
import { flushPromises, mount } from '@vue/test-utils';
import { loadLocalMaterials, readSoundSelection } from '@/services/localTools';
import { hasVoiceLookup, queryVoiceLookup } from '@/services/translation';
import { upload } from '@/utils/httpClient';
import VoiceLookup from '@/pages/search/components/VoiceLookup.vue';
import SoundLookup from '@/components/localtools/SoundLookup.vue';
import SearchPage from '@/pages/search.vue';
import { listAllDialects } from '@/services/guantou';
import request from '@/utils/request';

vi.mock('@/services/localTools', async (original) => ({
  ...await original(),
  loadLocalMaterials: vi.fn(),
}));

vi.mock('@/utils/request', () => ({
  default: {
    get: vi.fn(),
    post: vi.fn(),
  },
}));

vi.mock('@/utils/httpClient', () => ({
  request: vi.fn(() => Promise.resolve({ accepted: 1 })),
  upload: vi.fn(),
}));

vi.mock('@/services/guantou', () => ({
  listAllDialects: vi.fn(async () => []),
}));

function pageContext() {
  return { ...SearchPage.data(), ...SearchPage.methods };
}

describe('returning from sound lookup to entry search', () => {
  beforeEach(() => {
    listAllDialects.mockResolvedValue([]);
    request.get.mockResolvedValue({ results: [] });
  });

  it.each(['WeChat', 'H5'])('round-trips the character and region through %s', async (platform) => {
    const dialect = '闽.莆仙.莆田.城里';
    const navigateTo = vi.fn();
    vi.stubGlobal('uni', { ...globalThis.uni, navigateTo });
    try {
      SoundLookup.methods.searchByCharacter.call({ dialect }, '红');
      const [{ url }] = navigateTo.mock.calls[0];
      const [path, query] = url.split('?');
      expect(path).toBe('/pages/search');
      expect(query).toContain('%E7%BA%A2');
      const options = platform === 'H5'
        ? Object.fromEntries(new URLSearchParams(query))
        : { sound_lookup: query.slice('sound_lookup='.length) };
      listAllDialects.mockResolvedValue([{ id: 23, qualified_code: dialect }]);
      const page = pageContext();
      await SearchPage.onLoad.call(page, options);
      expect(page.filters).toMatchObject({ keyword: '红', dialectId: 23 });
      expect(request.get).toHaveBeenCalledWith('/entries/', expect.objectContaining({
        search: '红', dialect_id: 23,
      }), true, { loading: false });
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it('preserves an existing shared keyword with a literal escape', async () => {
    const page = pageContext();
    await SearchPage.onLoad.call(page, { key: '行 %2F', sound_lookup: '%2525ZZ' });
    expect(page.filters.keyword).toBe('行 %2F');
  });
});

describe('dictionary sound filters', () => {
  const dialect = { id: 3, qualified_code: '闽.莆仙.莆田', name: '莆田' };
  const row = {
    profile: '闽.莆仙', dialect, form: 'dy1', initial: 'd', final: 'y', tone: '1', label: '跨片区近音',
  };
  const soundFilter = {
    region: 3, initial: ':d', final: ':y', tone: ':1',
  };

  it('selects one published sound and region, then relaxes a field or restores all', async () => {
    const lookup = mount(SoundLookup, {
      props: {
        dialect: dialect.qualified_code,
        searchResults: true,
        rows: [row, row, { ...row, dialect: { id: 4, name: '仙游' } }],
      },
    });
    const buttons = () => lookup.findAllComponents({ name: 'BaseButton' });
    expect(buttons().map((b) => b.props('text'))).toEqual([
      '全部结果', 'dy1 · 跨片区近音 · 莆田', 'dy1 · 跨片区近音 · 仙游',
    ]);
    await buttons()[1].vm.$emit('click');
    expect(lookup.emitted('filter')[0]).toEqual([soundFilter]);
    await buttons().find((b) => b.props('text') === '声调 · 1').vm.$emit('click');
    lookup.vm.choose({ value: [''] });
    expect(lookup.emitted('filter')[1]).toEqual([{ ...soundFilter, tone: '' }]);
    await buttons()[0].vm.$emit('click');
    expect(lookup.emitted('filter')[2]).toEqual([null]);
    lookup.unmount();
  });

  it('sends the selection on subsequent pages and ignores late responses after clearing', async () => {
    const page = pageContext();
    const base = { keyword: 'di', searchMode: 'all' };
    const params = page.requestParams(2, { ...base, soundFilter });
    expect(params).toMatchObject({
      page: 2,
      search: 'di',
      include_sound_options: 1,
      sound_region: 3,
      sound_initial: ':d',
      sound_final: ':y',
      sound_tone: ':1',
    });
    expect(page.requestParams(1, { keyword: '郎爸' })).not.toHaveProperty('include_sound_options');
    let finish;
    request.get.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    const pending = page.search({ filters: { ...base, soundFilter } });
    request.get.mockResolvedValueOnce({ results: [{ id: 9 }] });
    await page.search({ filters: base });
    finish({ results: [{ id: 6 }], search_meta: { sound_options: [row] } });
    await pending;
    expect(page.entries.map((entry) => entry.id)).toEqual([9]);
    expect(page.searchMeta).toBeNull();
    expect(page.appliedFilters.soundFilter).toBeUndefined();
  });

  it('prefetches page two once on scroll when sounds are available', async () => {
    request.get.mockClear();
    const page = pageContext();
    const response = {
      results: [{ id: 1 }],
      next: '/entries/?page=2',
      search_meta: { sound_options: [row] },
    };
    request.get.mockResolvedValueOnce(response).mockResolvedValueOnce({ results: [{ id: 2 }] });
    await page.search({ filters: { keyword: 'di' } });
    await flushPromises();
    expect(request.get).toHaveBeenCalledTimes(1);
    page.scrollResults({ scrollTop: 90 });
    page.scrollResults({ scrollTop: 120 });
    await flushPromises();
    expect(request.get).toHaveBeenCalledTimes(2);
    expect(page.entries).toEqual([{ id: 1 }]);
    await page.loadMore();
    expect(page.entries).toEqual([{ id: 1 }, { id: 2 }]);
    expect(request.get).toHaveBeenCalledTimes(2);
    request.get.mockResolvedValueOnce(response).mockResolvedValueOnce({ results: [{ id: 3 }] });
    await page.search({ filters: { keyword: 'di' } });
    await page.search({ filters: { keyword: 'di', soundFilter } });
    page.scrollResults({ scrollTop: 200 });
    await flushPromises();
    expect(request.get).toHaveBeenCalledTimes(4);
    expect(page.entries).toEqual([{ id: 3 }]);
  });

  it('checks coverage only on jump, guards stale responses and preserves zero onset', async () => {
    const page = { ...pageContext(), soundDialect: dialect.qualified_code };
    const navigateTo = vi.fn();
    vi.stubGlobal('uni', { ...globalThis.uni, navigateTo, showToast: vi.fn() });
    const packs = { pinyin: { content: { sound_rows: [row] } } };
    try {
      loadLocalMaterials.mockResolvedValueOnce({ dialect, packs: {} });
      await page.lookupSelection(soundFilter);
      let finish;
      loadLocalMaterials.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
      const pending = page.lookupSelection(soundFilter);
      page.searchRequestId += 1;
      finish({ dialect, packs });
      await pending;
      expect(navigateTo).not.toHaveBeenCalled();
      loadLocalMaterials.mockResolvedValueOnce({ dialect, packs });
      await page.lookupSelection(soundFilter);
      const url = new URL(navigateTo.mock.calls[0][0].url, 'https://example.test');
      expect(url.pathname).toBe('/pages/phonology/filter');
      expect(readSoundSelection(Object.fromEntries(url.searchParams))).toEqual({
        initial: ':d', final: ':y', tone: ':1',
      });
      expect(readSoundSelection({ initial: '%3A', final: ':', tone: 'bad' })).toEqual({ initial: ':' });
    } finally {
      vi.unstubAllGlobals();
    }
  });
});

describe('short voice queries', () => {
  beforeEach(() => { vi.clearAllMocks(); });

  it('requires an advertised lookup contract in a supported language scope', async () => {
    const scope = (code) => SearchPage.computed.voiceScope.call({
      browseScopeReady: true,
      filters: { dialectId: 8, dialectMatch: 'exact' },
      catalogById: new Map([['8', { qualified_code: code }]]),
      dialectOwnerScope: 'guest',
    });
    expect(scope('闽.莆仙.示例')).toBe('guest:8:exact');
    expect(scope('闽.闽南')).toBe('');
    expect(scope('蒙古')).toBe('');
    request.get.mockResolvedValueOnce({ phone_search: { sites: [{}] } })
      .mockResolvedValueOnce({ phone_search: { lookup: true } });
    expect(await hasVoiceLookup(8, 'exact')).toBe(false);
    expect(await hasVoiceLookup(8, 'exact')).toBe(true);
    expect(request.get.mock.calls[1][1]).toEqual({ lookup: 1, dialect_id: 8, dialect_scope: 'exact' });
  });

  it('bounds recorded audio, permits guest union lookup, and only ranks by preference', async () => {
    const sample = { path: 'blob:test', durationMs: 100 };
    const ok = { kind: 'lookup', status: 'candidates', candidates: [] };
    upload.mockResolvedValue(ok);
    await expect(queryVoiceLookup({ ...sample, durationMs: 99 })).rejects.toThrow();
    await expect(queryVoiceLookup({ ...sample, durationMs: 5001 })).rejects.toThrow();
    expect(upload).not.toHaveBeenCalled();
    await queryVoiceLookup(sample, '', 'subtree', 3);
    expect(upload.mock.calls[0][1]).toMatchObject({
      url: '/heritage/translate/?lookup=1', formData: { preferred_dialect_id: '3' },
    });
    await queryVoiceLookup(sample, 8, 'exact');
    expect(upload.mock.calls[1][1].url).toBe('/heritage/translate/?lookup=1&dialect_id=8&dialect_scope=exact');
  });

  it('keeps a representative per tone and offers the rest for inspection', () => {
    const items = ['1', '1', '2', ''].map((tone, i) => ({ text: String(i), tone }));
    const vm = { candidates: [{ items }], expanded: {} };
    const groups = () => VoiceLookup.computed.groups.call(vm)[0];
    expect(groups().visible.map((item) => item.text)).toEqual(['0', '2', '3']);
    expect(groups().extra).toBe(1);
    vm.expanded[0] = true;
    expect(groups().visible).toHaveLength(4);
  });

  it('drops audio results after the scope closes and degrades on model loss', async () => {
    const vm = { ...VoiceLookup.data(), ...VoiceLookup.methods, $emit: vi.fn() };
    vm.changeAudio({ path: 'blob:test' });
    upload.mockRejectedValue({ statusCode: 503 });
    const pending = vm.search();
    VoiceLookup.beforeUnmount.call(vm);
    await pending;
    expect(vm.$emit).not.toHaveBeenCalled();
    vm.changeAudio({ path: 'blob:test' });
    await vm.search();
    expect(vm.$emit).toHaveBeenCalledWith('unavailable');
  });
});
