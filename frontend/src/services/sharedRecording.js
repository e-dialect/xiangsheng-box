import rawRequest from '@/utils/rawRequest';

export function playbackUrl(value) {
  const source = typeof value === 'string' ? value.trim() : '';
  return /^(?:https?:\/\/|blob:|wxfile:\/\/|file:\/\/|\/(?!\/))\S+$/iu.test(source) ? source : '';
}

export function publicRecordingAvailable(row, id) {
  return row?.visibility === true && String(row.id) === String(id)
    && row.status === 'published' && Boolean(row.media_id || playbackUrl(row.audio_url));
}

const anonymous = { auth: false, visitor: false, loading: false };

export function recordingShareClosed(error) {
  return error?.code === 'NOT_PUBLIC' || [401, 403, 404, 410].includes(error?.statusCode);
}

export function validRecordingId(value) {
  return ['string', 'number'].includes(typeof value)
    && /^[1-9][0-9]*$/u.test(value) && Number.isSafeInteger(Number(value));
}

// The author can still read a withdrawn recording. Neither their session nor
// the player's short-lived availability cache is evidence for a public card.
export async function sharedRecording(id) {
  if (!validRecordingId(id)) return null;
  const [row, playable] = await Promise.all([
    rawRequest.get(`/recordings/${id}/`, null, anonymous),
    rawRequest.get('/recordings/playable/', { ids: String(id) }, anonymous),
  ]);
  if (!publicRecordingAvailable(row, id) || row.is_test
      || !Array.isArray(playable?.ids)
      || !playable.ids.some((key) => validRecordingId(key) && String(key) === String(id))) {
    return null;
  }
  return row;
}
