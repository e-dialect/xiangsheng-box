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

export function quickPromptSeed(row, dialect) {
  const dialectId = Number(dialect?.id);
  if (!validRecordingId(dialect?.id) || !String(dialect.qualified_code || '').trim()
    || !eligibleCard(row, 'prompt', dialectId) || row.status !== 'reviewed') return null;
  const writing = typeof row.display_writing === 'string' ? row.display_writing.trim() : '';
  const gloss = typeof row.summary === 'string' ? row.summary.trim() : '';
  if (!writing || writing.length > 100 || !gloss || gloss.length > 300) return null;
  return {
    entryId: Number(row.id), dialectId, writing, gloss,
  };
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
