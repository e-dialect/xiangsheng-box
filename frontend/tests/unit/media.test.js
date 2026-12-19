import {
  afterEach, describe, expect, it, vi,
} from 'vitest';
import request from '@/utils/request';
import {
  downloadMediaPreview, listMedia, mediaActions, mediaPreviewPath, mediaState, quarantineMedia,
  restoreMedia,
} from '@/services/media';

vi.mock('@/utils/request', () => ({ default: { get: vi.fn(), post: vi.fn(), del: vi.fn() } }));
vi.mock('@/utils/httpClient', () => ({ stationHeaders: () => ({ 'X-Box-Station': 'pxm' }) }));

const imageId = 'aa1ba126-b863-434b-8907-90df0006bc52';
const recordingId = '226265ac-7097-4e97-ba15-c0dc4c7345f0';

describe('managed media', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('sends owner list, isolation and restoration requests to the application API', () => {
    const url = `https://box.example.test/files/assets/${imageId}/`;
    listMedia(50);
    quarantineMedia(url);
    restoreMedia(imageId);
    const options = { loading: false, redirectOnUnauthorized: false };
    expect(request.get).toHaveBeenCalledWith('/files/assets/', { offset: 50 }, true, options);
    expect(request.del).toHaveBeenCalledWith('/files', { url }, true, options);
    expect(request.post).toHaveBeenCalledWith(`/files/assets/${imageId}/restore/`, {}, true, options);
    expect(() => restoreMedia('/admin/')).toThrow('文件编号无效');
  });

  it('constructs previews from opaque identifiers and ignores server supplied hosts', () => {
    const unsafe = 'https://example.test/redirect';
    expect(mediaPreviewPath({ kind: 'image', id: imageId, url: unsafe })).toBe(`/files/assets/${imageId}/`);
    expect(mediaPreviewPath({
      kind: 'audio', id: imageId, recording_media_id: recordingId, url: unsafe,
    }))
      .toBe(`/files/recording-media/${recordingId}/`);
    expect(() => mediaPreviewPath({ kind: 'audio', id: imageId, url: unsafe })).toThrow('文件预览地址无效');
  });

  it.each([true, false])('keeps station headers and sends a token only for private playback (%s)', async (requireLogin) => {
    const fetch = vi.fn().mockResolvedValue({ ok: true, blob: async () => ({}) });
    const downloadFile = vi.fn().mockResolvedValue({ statusCode: 200, tempFilePath: 'wxfile://sample' });
    vi.stubGlobal('fetch', fetch);
    vi.stubGlobal('URL', class extends URL {
      static createObjectURL() { return 'blob:sample'; }
    });
    vi.stubGlobal('uni', { getStorageSync: vi.fn(() => 'fixture-token'), downloadFile });
    await downloadMediaPreview({ kind: 'audio', recording_media_id: recordingId }, { requireLogin });
    const headers = { 'X-Box-Station': 'pxm', ...(requireLogin ? { Authorization: 'Bearer fixture-token' } : {}) };
    const url = `http://localhost:8000/files/recording-media/${recordingId}/`;
    const target = requireLogin ? url : expect.objectContaining({ url, credentials: 'omit' });
    expect(fetch).toHaveBeenCalledWith(target, {
      headers, cache: 'no-store', redirect: 'error',
    });
    expect(downloadFile).toHaveBeenCalledWith({ url, header: headers });
  });

  it('limits actions based on reference state and the upload lifetime', () => {
    const now = Date.parse('2026-12-15T05:00:00+08:00');
    const temporary = { state: 'pending', expires_at: '2026-12-15T04:59:00+08:00' };
    expect(mediaState(temporary, now)).toBe('expired');
    expect(mediaActions(temporary, now))
      .toEqual({ preview: false, quarantine: true, restore: false });
    expect(mediaActions({ state: 'attached' }))
      .toEqual({ preview: true, quarantine: false, restore: false });
    expect(mediaActions({ state: 'quarantined' }))
      .toEqual({ preview: false, quarantine: false, restore: true });
    expect(mediaActions({ state: 'purged' }))
      .toEqual({ preview: false, quarantine: false, restore: false });
  });
});
