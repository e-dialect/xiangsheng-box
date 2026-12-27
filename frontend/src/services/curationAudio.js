import { getRecording } from '@/services/entryRecording';
import recordingAudio from '@/services/recordingMedia';
import {
  onExternalStop, playManaged, reservePlayback, stopManagedAudio,
} from '@/utils/audio';
// #ifdef H5
import { BASE_URL } from '@/const/urls';
import { mediaPreviewPath } from '@/services/media';
import { stationHeaders } from '@/utils/httpClient';
// #endif

export function reviewableAudio(task) {
  return task.kind === 'recording' && task.target_type === 'recording'
    && Boolean(task.media_id && task.revision);
}

async function checkDraft(task) {
  const row = await getRecording(task.id);
  if (row.id !== task.id || row.status !== 'draft'
    || row.updated_at !== task.revision || row.media_id !== task.media_id) {
    throw new Error('录音状态已变化，请刷新后重新试听');
  }
}

// Page-local, never persisted. Warming only follows an explicit listen.
// Always recheck the revision and the protected asset before reusing a blob.
export function createReviewPlayer(onChange, onError, onListened) {
  const warm = new Map();
  let current;

  function stop() {
    if (!current) return;
    const previous = current;
    current = null;
    previous.unreserve?.();
    previous.unsubscribe?.();
    if (previous.handle) stopManagedAudio(previous.handle);
    previous.media?.release();
    onChange(null);
  }

  function clear() {
    stop();
    warm.forEach((pending) => pending.then((media) => media?.release()));
    warm.clear();
  }

  function warmUpcoming(upcoming = [], valid = () => false) {
    // #ifdef H5
    if (typeof valid !== 'function' || !valid()) return;
    const next = (Array.isArray(upcoming) ? upcoming : []).filter(reviewableAudio).slice(0, 2);
    warm.forEach((pending, id) => {
      if (!next.some((item) => item.media_id === id)) {
        warm.delete(id);
        pending.then((expired) => expired?.release());
      }
    });
    next.forEach((item) => {
      const id = item.media_id;
      if (warm.has(id)) return;
      const pending = checkDraft(item)
        .then(() => (valid() && warm.get(id) === pending ? recordingAudio(id) : null))
        .catch(() => null);
      warm.set(id, pending);
    });
    // #endif
  }

  async function toggle(task, upcoming, valid) {
    const active = current?.task === task;
    stop();
    if (active || !valid()) return;
    const session = { task };
    current = session;
    const live = () => current === session && valid();
    session.unreserve = reservePlayback(stop);
    onChange(task);
    try {
      const cached = warm.get(task.media_id);
      warm.delete(task.media_id);
      const preview = cached && await cached;
      if (!live()) { preview?.release(); return; }
      session.media = preview;
      await checkDraft(task);
      if (!live()) return;
      if (!preview) {
        const media = await recordingAudio(task.media_id);
        if (!live()) { media.release(); return; }
        session.media = media;
      }
      // #ifdef H5
      if (preview) {
        const path = mediaPreviewPath({ kind: 'audio', recording_media_id: task.media_id });
        const response = await fetch(BASE_URL + path, {
          method: 'HEAD',
          cache: 'no-store',
          redirect: 'error',
          headers: { ...stationHeaders(), Authorization: `Bearer ${uni.getStorageSync('token')}` },
        });
        if (!live()) return;
        if (!response.ok) throw new Error('录音暂时无法试听');
      }
      // #endif
      session.unreserve();
      session.unsubscribe = onExternalStop((handle) => {
        if (session.handle === handle) stop();
      });
      session.handle = playManaged(session.media.source, {
        onEnded() {
          if (!live()) return;
          stop();
          onListened?.(task);
        },
        onError() { if (live()) { stop(); onError('录音播放失败'); } },
      });
      // #ifdef H5
      if (!live()) return;
      warmUpcoming(upcoming, valid);
      // #endif
    } catch (error) {
      if (live()) { stop(); onError(error?.message || '录音暂时无法试听'); }
    } finally {
      if (current === session && !valid()) clear();
    }
  }
  return {
    toggle,
    stop,
    clear,
    warm: warmUpcoming,
  };
}
