import rawRequest from '@/utils/rawRequest';
import { publicRecordingAvailable, validRecordingId } from '@/services/sharedRecording';
import { signalTarget } from '@/services/usageSignals';

const anonymous = { auth: false, visitor: false, loading: false };

export function eligibleCard(row, mode, dialect) {
  if (!validRecordingId(row?.id) || Number(row.usage_dialect?.id) !== Number(dialect)) return false;
  if (mode === 'prompt') {
    return row.needs_audio === true && row.recording_count === 0 && !!row.display_writing
      && row.status !== 'redirected';
  }
  return publicRecordingAvailable(row, row.id) && !!signalTarget(row);
}

export async function loadContributionCards(mode, dialect, page) {
  const prompt = mode === 'prompt';
  const response = await rawRequest.get(prompt ? '/entries/' : '/recordings/', {
    dialect_id: dialect,
    dialect_scope: 'exact',
    page,
    page_size: 10,
    ...(prompt ? { has_recording: false } : { public: true, status: 'published', role: 'primary' }),
  }, anonymous);
  return {
    rows: (response.results || []).filter((row) => eligibleCard(row, mode, dialect)),
    more: Boolean(response.next),
  };
}
