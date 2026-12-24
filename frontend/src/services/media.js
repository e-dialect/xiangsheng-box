import { BASE_URL } from '@/const/urls';
import { stationHeaders } from '@/utils/httpClient';
import request from '@/utils/request';

const UUID = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/i;
const QUIET = { loading: false, redirectOnUnauthorized: false };

export function listMedia(offset = 0) {
  return request.get('/files/assets/', { offset }, true, QUIET);
}

export function quarantineMedia(url) {
  return request.del('/files', { url }, true, QUIET);
}

export function restoreMedia(id) {
  if (!UUID.test(id)) throw new Error('文件编号无效');
  return request.post(`/files/assets/${id}/restore/`, {}, true, QUIET);
}

export function mediaState(item, now = Date.now()) {
  if (item.state === 'pending' && Date.parse(item.expires_at) <= now) return 'expired';
  return item.state;
}

export function mediaActions(item, now = Date.now()) {
  const state = mediaState(item, now);
  return {
    preview: ['pending', 'attached', 'retained'].includes(state),
    quarantine: ['pending', 'expired', 'retained'].includes(state),
    restore: state === 'quarantined',
  };
}

export function mediaPreviewPath(item) {
  if (item.kind === 'image' && UUID.test(item.id)) return `/files/assets/${item.id}/`;
  if (item.kind === 'audio' && UUID.test(item.recording_media_id)) {
    return `/files/recording-media/${item.recording_media_id}/`;
  }
  throw new Error('文件预览地址无效');
}

export async function downloadMediaPreview(item, { requireLogin = true, thumb = false } = {}) {
  const path = `${BASE_URL}${mediaPreviewPath(item)}${thumb ? '?variant=thumb' : ''}`;
  const token = requireLogin ? uni.getStorageSync('token') : '';
  if (requireLogin && !token) throw new Error('请先登录');
  const header = { ...stationHeaders(), ...(token ? { Authorization: `Bearer ${token}` } : {}) };

  let preview;
  // #ifdef H5
  // Public playback must never inherit a same-origin staff session.
  const url = requireLogin ? path : new Request(path, { credentials: 'omit' });
  const response = await fetch(url, { headers: header, cache: 'no-store', redirect: 'error' });
  if (!response.ok) {
    throw Object.assign(new Error('文件暂时无法预览'), { statusCode: response.status });
  }
  const source = URL.createObjectURL(await response.blob());
  preview = { source, release: () => URL.revokeObjectURL(source) };
  // #endif

  // #ifndef H5
  const result = await uni.downloadFile({ url: path, header });
  if (result.statusCode !== 200) {
    if (result.tempFilePath) {
      uni.getFileSystemManager?.().unlink({ filePath: result.tempFilePath, fail() {} });
    }
    throw Object.assign(new Error('文件暂时无法预览'), { statusCode: result.statusCode });
  }
  preview = {
    source: result.tempFilePath,
    release() {
      uni.getFileSystemManager?.().unlink({ filePath: result.tempFilePath, fail() {} });
    },
  };
  // #endif
  return preview;
}
