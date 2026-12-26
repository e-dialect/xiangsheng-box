import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';
import { hasVoiceLookup, queryVoiceLookup } from '@/services/translation';
import { upload } from '@/utils/httpClient';
import VoiceLookup from '@/pages/search/components/VoiceLookup.vue';
import SoundLookup from '@/components/localtools/SoundLookup.vue';
import SearchPage from '@/pages/search.vue';
import { listAllDialects } from '@/services/guantou';
import request from '@/utils/request';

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

describe('short voice queries', () => {
  beforeEach(() => { vi.clearAllMocks(); });

  it('requires an advertised lookup contract in a supported language scope', async () => {
    const scope = (code) => SearchPage.computed.voiceScope.call({
      browseScopeReady: true, filters: { dialectId: 8, dialectMatch: 'exact' },
      catalogById: new Map([['8', { qualified_code: code }]]), dialectOwnerScope: 'guest',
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
