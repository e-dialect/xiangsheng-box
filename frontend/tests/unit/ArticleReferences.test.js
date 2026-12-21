import { afterEach, describe, expect, it, vi } from 'vitest';
import rawRequest from '@/utils/rawRequest';
import { articleClipCandidate, articleParts, playableArticleWords, publicArticleClip } from '@/services/articleReferences';
import { publicRecordingAvailable } from '@/services/audioPlayer';

vi.mock('@/utils/rawRequest', () => ({ default: { get: vi.fn() } }));
afterEach(() => vi.resetAllMocks());

it('preserves ordinary prose and only parses supported whole-line blocks or inline entries', () => {
  const content = '🌙#月[entry:3]。\n#概念：月亮\n#对比[entry:3, entry:9]\nhttps://www.bilibili.com/video/BV1234567890';
  expect(articleParts(content).filter((part) => part.kind).map((part) => part.kind))
    .toEqual(['entry', 'concept', 'compare', 'video']);
  for (const literal of ['<script>x</script>', '#甲[entry:01]', '#甲[entry:9999999999999999]',
    '#对比[entry:1, entry:1]', 'https://www.bilibili.com.evil.example/video/BV1234567890',
    'https://www.bilibili.com/video/BV1234567890?private=1']) {
    expect(articleParts(literal)).toEqual([{ text: literal }]);
  }
});

describe('public article playback', () => {
  const link = { role: 'primary', status: 'accepted', is_current: true };
  const entry = { id: 3, visibility: true, status: 'reviewed', public_recordings: [{ id: 8, entry_links: [{ ...link, entry_id: 3 }] }] };
  const row = { id: 8, status: 'published', visibility: true, recording_type: 'word', media_id: 98,
    entry_links: [{ ...link, entry: { id: 3 } }] };
  it('looks up both records without account credentials', async () => {
    rawRequest.get.mockResolvedValueOnce(entry).mockResolvedValueOnce(row);
    expect(publicRecordingAvailable(await publicArticleClip('3'), 8)).toBe(true);
    expect(rawRequest.get.mock.calls.map(([url, , options]) => [url, options.auth]))
      .toEqual([['/heritage/article-words/3/', false], ['/heritage/article-clips/8/', false]]);
  });
  it.each([
    [{ ...entry, id: 2 }, row],
    [{ ...entry, visibility: false }, row],
    [{ ...entry, status: 'pending' }, row],
    [{ ...entry, public_recordings: [] }, row],
    [entry, { ...row, recording_type: 'sentence' }],
    [entry, { ...row, entry_links: [{ ...link, entry: { id: 4 } }] }],
    [entry, { ...row, entry_links: [{ ...link, is_current: false, entry: { id: 3 } }] }],
    [entry, { ...row, entry_links: [{ ...link, status: 'proposed', entry: { id: 3 } }] }],
  ])('rejects stale or unreviewed targets', async (input, recording) => {
    rawRequest.get.mockResolvedValueOnce(input).mockResolvedValueOnce(recording);
    await expect(publicArticleClip(3)).rejects.toThrow();
  });
  it.each([{ visibility: false }, { status: 'withdrawn' }, { id: 7 }, { media_id: null }])
    ('rejects playback after recording availability changes', (change) => {
      expect(publicRecordingAvailable({ ...row, ...change }, 8)).toBe(false);
    });
});

describe('article speaker availability', () => {
  it('sends only unique requested ids, never prose or media requests, and discards extraneous rows', async () => {
    rawRequest.get.mockResolvedValueOnce({ ids: [21, 77] });
    expect(await playableArticleWords(['21', '21', '22', '正文', '0'])).toEqual(['21']);
    expect(rawRequest.get).toHaveBeenCalledTimes(1);
    expect(rawRequest.get).toHaveBeenCalledWith('/heritage/article-words/playable/',
      { ids: '21,22' }, { auth: false, loading: false });
  });
  it('caps anonymous lookups at four batches of 50, failing closed per batch', async () => {
    rawRequest.get.mockRejectedValueOnce(new Error('offline')).mockResolvedValue({ ids: [51] });
    expect(await playableArticleWords(Array.from({ length: 500 }, (_, i) => i + 1))).toEqual(['51']);
    expect(rawRequest.get).toHaveBeenCalledTimes(4);
    rawRequest.get.mock.calls.forEach(([, query]) => expect(query.ids.split(',')).toHaveLength(50));
  });
  it('reuses comparison references only with the same current accepted primary entry', async () => {
    const link = { entry_id: 2, status: 'accepted', role: 'primary', is_current: true };
    const clip = { id: 4, entry_links: [link] };
    const entry = { id: 2, visibility: true, status: 'reviewed', public_recordings: [clip] };
    expect(articleClipCandidate(entry)).toEqual(clip);
    expect(articleClipCandidate({ ...entry, id: 3 })).toBeFalsy();
    expect(articleClipCandidate({ ...entry, public_recordings: [] })).toBeFalsy();
    expect(await playableArticleWords([])).toEqual([]);
    expect(rawRequest.get).not.toHaveBeenCalled();
  });
});
