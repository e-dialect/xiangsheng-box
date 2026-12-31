import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import rawRequest from '@/utils/rawRequest';
import * as canvasPainter from '@/utils/posterCanvas';
import { miniPosterBase, miniPosterFields, posterFields } from '@/utils/recordingPoster';
import { buildMiniPoster, canMakeMiniPoster, saveMiniPoster } from '@/utils/miniRecordingPoster';
import { sharedRecording } from '@/services/sharedRecording';
import { recordingShareMessage, publicPageShareMessage } from '@/services/contentShare';
import { ROUTES } from '@/services/navigation';
import {
  registerPaneFrame, removePaneFrame, detailQuery, resizeLayout,
} from '@/services/layoutState';

vi.mock('@/utils/rawRequest', () => ({ default: { get: vi.fn() } }));

const row = {
  id: 34,
  visibility: true,
  status: 'published',
  media_id: 'private-media',
  original_writing: '落雨',
  original_gloss: '下雨',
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
    const card = posterFields(row, `${origin}/private/path?token=private`, '/sub/');
    expect(card.url).toBe(`${origin}/sub/pages/recordings/details?id=34&share_kind=recording`);
    expect(JSON.stringify(card)).not.toContain('private');
    expect(card.units.map(({ char, syllable }) => [char, syllable])).toEqual([['落', 'lo'], ['雨', 'ho']]);
    expect(posterFields({ ...row, original_writing: '下大雨' }, origin).units).toEqual([]);
    expect(posterFields(row, origin, '//elsewhere.invalid/')).toBeNull();
    expect(recordingShareMessage(row)?.query).toBe('id=34&share_kind=recording');
  });

  it('uses only the approved public dialect path for the provenance label', () => {
    const card = posterFields({
      ...row,
      usage_dialect: { qualified_code: '闽.合成片区', path_names: ['闽语', '合成片区'] },
      recorded_place: { name: '合成私有地点', latitude: 10, longitude: 20 },
      recorder: { nickname: '合成账户' },
    }, origin);
    expect(card.region).toBe('闽语 › 合成片区');
    expect(JSON.stringify(card)).not.toMatch(/合成私有地点|合成账户|latitude|longitude/);
  });

  it('builds a mini-program QR from the configured HTTPS station and public route only', () => {
    const fields = miniPosterFields(row, `${origin}/%E4%B9%A1%E9%9F%B3/`);
    expect(fields.url).toBe(`${origin}/%E4%B9%A1%E9%9F%B3/pages/recordings/details?id=34&share_kind=recording`);
    expect(JSON.stringify(fields)).not.toContain('private');
    expect(miniPosterFields({ ...row, status: 'withdrawn' }, origin)).toBeNull();
    [
      '',
      'http://test.example.invalid',
      'https://account@test.example.invalid',
      `${origin}?query=1`,
      `${origin}/#fragment`,
      `${origin}/other/..`,
      `${origin}/%2e%2e`,
      `${origin}/%2f`,
      `${origin}/%xx`,
    ].forEach((invalid) => expect(miniPosterBase(invalid)).toBe(''));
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
    calls
      .mockResolvedValueOnce(row)
      .mockResolvedValueOnce({ ids: [34] })
      .mockResolvedValueOnce(row)
      .mockResolvedValueOnce({ ids: [] })
      .mockResolvedValueOnce({ ...row, id: 35 })
      .mockResolvedValueOnce({ ids: [34] });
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
    [
      { loading: true },
      { error: 'offline' },
      { id: 35 },
      { recording: { ...row, id: 35 } },
    ].forEach((stale) => {
      expect(message(stale).path).toBe(ROUTES.home);
    });
  });

  it('keeps only a valid recording marker across a timeline or split-pane roundtrip', () => {
    resizeLayout(840);
    ['recording', 'untrusted'].forEach((value) => {
      window.history.replaceState({}, '', '/');
      const frame = registerPaneFrame('listen', {
        detail: 'recording',
        detail_id: '34',
        detail_share_kind: value,
        detail_token: 'secret',
      });
      try {
        expect(detailQuery(frame.detailTarget)).toEqual({
          detail: 'recording',
          detail_id: '34',
          ...(value === 'recording' ? { detail_share_kind: value } : {}),
        });
      } finally {
        removePaneFrame(frame);
        window.history.replaceState({}, '', '/');
      }
    });
  });
});

describe('WeChat poster canvas and save', () => {
  beforeEach(() => {
    vi.stubEnv('VITE_H5_BASE_URL', origin);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it('draws the card locally into a fixed-size native PNG without saving on generation', async () => {
    const canvas = {};
    const paint = vi.spyOn(canvasPainter, 'paintPoster').mockImplementation(() => {});
    const scope = {};
    const query = {
      in: vi.fn(() => query),
      select: vi.fn(() => query),
      fields: vi.fn((options, done) => {
        done({ node: canvas });
        return query;
      }),
      exec: vi.fn(),
    };
    const saveImageToPhotosAlbum = vi.fn();
    vi.stubGlobal('uni', { createSelectorQuery: () => query, saveImageToPhotosAlbum });
    const canvasToTempFilePath = vi.fn(({ success }) => success({ tempFilePath: 'wxfile://card.png' }));
    vi.stubGlobal('wx', { canvasToTempFilePath });
    expect(canMakeMiniPoster()).toBe(true);
    expect(await buildMiniPoster(row, scope)).toBe('wxfile://card.png');
    expect(query.in).toHaveBeenCalledWith(scope);
    expect(paint).toHaveBeenCalledOnce();
    expect(paint).toHaveBeenCalledWith(canvas, expect.objectContaining({
      region: '示例口音',
      url: `${origin}/pages/recordings/details?id=34&share_kind=recording`,
    }));
    expect(canvasToTempFilePath).toHaveBeenCalledWith(expect.objectContaining({
      canvas, fileType: 'png', width: 1080, height: 1350, destWidth: 1080, destHeight: 1350,
    }));
    expect(saveImageToPhotosAlbum).not.toHaveBeenCalled();
    await expect(buildMiniPoster({ ...row, visibility: false }, scope)).rejects.toThrow('未公开');
    expect(canvasToTempFilePath).toHaveBeenCalledTimes(1);
    paint.mockRestore();
  });

  it('handles an unavailable mini-program address and denied album request', async () => {
    vi.stubEnv('VITE_H5_BASE_URL', '');
    vi.stubGlobal('wx', { canvasToTempFilePath: vi.fn() });
    const save = vi.fn(({ fail }) => fail({ errMsg: 'auth deny' }));
    vi.stubGlobal('uni', { saveImageToPhotosAlbum: save });
    expect(canMakeMiniPoster()).toBe(false);
    expect(await saveMiniPoster('wxfile://card.png')).toBe(false);
    expect(save).toHaveBeenCalledTimes(1);
  });

  it('supports Xiaohongshu xhs.canvasToTempFilePath and uni fallback when wx global is absent', async () => {
    const canvas = {};
    const paint = vi.spyOn(canvasPainter, 'paintPoster').mockImplementation(() => {});
    const scope = {};
    const query = {
      in: vi.fn(() => query),
      select: vi.fn(() => query),
      fields: vi.fn((options, done) => {
        done({ node: canvas });
        return query;
      }),
      exec: vi.fn(),
    };
    vi.stubGlobal('wx', undefined);
    const xhsHost = {
      marker: 'xhs-host',
      canvasToTempFilePath: vi.fn(function exportXhs({ success }) {
        expect(this).toBe(xhsHost);
        success({ tempFilePath: 'xhsfile://card.png' });
      }),
    };
    vi.stubGlobal('xhs', xhsHost);
    vi.stubGlobal('uni', { createSelectorQuery: () => query });

    expect(canMakeMiniPoster()).toBe(true);
    expect(await buildMiniPoster(row, scope)).toBe('xhsfile://card.png');
    expect(xhsHost.canvasToTempFilePath).toHaveBeenCalledTimes(1);

    // Also verify uni.canvasToTempFilePath fallback when both wx and xhs are absent
    vi.stubGlobal('xhs', undefined);
    const uniHost = {
      createSelectorQuery: () => query,
      canvasToTempFilePath: vi.fn(function exportUni({ success }) {
        expect(this).toBe(uniHost);
        success({ tempFilePath: 'unifile://card.png' });
      }),
    };
    vi.stubGlobal('uni', uniHost);

    expect(canMakeMiniPoster()).toBe(true);
    expect(await buildMiniPoster(row, scope)).toBe('unifile://card.png');
    expect(uniHost.canvasToTempFilePath).toHaveBeenCalledTimes(1);
    paint.mockRestore();
  });
});
