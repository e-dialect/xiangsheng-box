import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import rawRequest from '@/utils/rawRequest';
import { posterFields } from '@/utils/recordingPoster';
import { sharedRecording } from '@/services/sharedRecording';
import { recordingShareMessage, publicPageShareMessage } from '@/services/contentShare';
import { ROUTES } from '@/services/navigation';
import {
  registerPaneFrame, removePaneFrame, detailQuery, resizeLayout,
} from '@/services/layoutState';

vi.mock('@/utils/rawRequest', () => ({ default: { get: vi.fn() } }));

const row = {
  id: 34, visibility: true, status: 'published', media_id: 'private-media',
  original_writing: '落雨', original_gloss: '下雨',
  pronunciation: { pinyin: 'lo ho', source: 'legacy_recording' },
  usage_dialect: { name: '示例口音' },
  recorder: { username: 'private-user' },
  recorded_place: { name: 'private-location' },
  audio_url: 'https://example.invalid/private-audio',
};
const origin = 'https://test.example.invalid';

describe('public voice cards', () => {
  beforeEach(() => {
    vi.stubGlobal('uni', { getStorageSync: () => '' });
    rawRequest.get.mockReset();
  });

  afterEach(() => { vi.unstubAllGlobals(); });

  it('builds a fresh link under the current mount with only the public id and marker', () => {
    const card = posterFields(row, origin + '/private/path?token=private', '/sub/');
    expect(card.url).toBe(origin + '/sub/pages/recordings/details?id=34&share_kind=recording');
    expect(JSON.stringify(card)).not.toContain('private');
    expect(card.units.map(({ char, syllable }) => [char, syllable])).toEqual([['落', 'lo'], ['雨', 'ho']]);
    expect(posterFields({ ...row, original_writing: '下大雨' }, origin).units).toEqual([]);
    expect(posterFields(row, origin, '//elsewhere.invalid/')).toBeNull();
    expect(recordingShareMessage(row)?.query).toBe('id=34&share_kind=recording');
  });

  it.each([
    { status: 'rejected' }, { status: 'draft' }, { status: 'pending' },
    { status: 'withdrawn' }, { status: 'unknown' }, { visibility: false }, { is_test: true },
    { id: '34&token=private' }, { id: '9999999999999999999999' },
  ])('never renders or forwards non-public or ambiguous data %j', (changes) => {
    const item = { ...row, ...changes };
    expect(recordingShareMessage(item)).toBeNull();
    expect(posterFields(item, origin)).toBeNull();
  });

  it('retains legacy links, requiring positive publication and audio evidence for an image', () => {
    const legacy = { ...row, status: undefined };
    expect(recordingShareMessage(legacy)?.query).toBe('id=34');
    expect(posterFields(legacy, origin)).toBeNull();
    expect(posterFields({ ...row, audio_url: '', media_id: null }, origin)).toBeNull();
  });

  it('does not reuse the current owner or any cached result for a different visit', async () => {
    const calls = rawRequest.get;
    calls.mockResolvedValueOnce(row).mockResolvedValueOnce({ ids: [34] })
      .mockResolvedValueOnce(row).mockResolvedValueOnce({ ids: [] })
      .mockResolvedValueOnce({ ...row, id: 35 }).mockResolvedValueOnce({ ids: [34] });
    expect(await sharedRecording(34)).toEqual(row);
    expect(await sharedRecording(34)).toBeNull();
    expect(await sharedRecording(34)).toBeNull();
    expect(await sharedRecording('34/other')).toBeNull();
    expect(calls).toHaveBeenCalledTimes(6);
    calls.mock.calls.forEach(([, , options]) => {
      expect(options).toMatchObject({ auth: false, visitor: false });
    });
  });

  it('does not share a stale recording from a pane or a failed load', () => {
    const message = (extra) => publicPageShareMessage(ROUTES.recordingDetail, { id: 34 }, {
      id: 34, recording: row, ...extra,
    });
    expect(message({}).path).toBe(recordingShareMessage(row).path);
    for (const stale of [{ loading: true }, { error: 'offline' }, { id: 35 }, { recording: { ...row, id: 35 } }]) {
      expect(message(stale).path).toBe(ROUTES.home);
    }
  });

  it('keeps only a valid recording marker across a timeline or split-pane roundtrip', () => {
    resizeLayout(840);
    for (const value of ['recording', 'untrusted']) {
      window.history.replaceState({}, '', '/');
      const frame = registerPaneFrame('listen', {
        detail: 'recording', detail_id: '34', detail_share_kind: value, detail_token: 'secret',
      });
      try {
        expect(detailQuery(frame.detailTarget)).toEqual({
          detail: 'recording', detail_id: '34',
          ...(value === 'recording' ? { detail_share_kind: value } : {}),
        });
      } finally {
        removePaneFrame(frame);
        window.history.replaceState({}, '', '/');
      }
    }
  });
});
