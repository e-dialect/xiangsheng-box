import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import rawRequest from '@/utils/rawRequest';
import lexiconPosterFields, { comparisonRows } from '@/services/lexiconPoster';

vi.mock('@/utils/rawRequest', () => ({ default: { get: vi.fn() } }));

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
