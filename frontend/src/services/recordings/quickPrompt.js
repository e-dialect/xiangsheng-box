import { validRecordingId } from '@/services/sharedRecording';

// The account subpackage cannot import the recording subpackage. Only the
// read-only session check is shared, never the one-time submission receipt.
let submitted;
export function bindPromptCheck(check) {
  submitted = check;
}

export function hasSubmittedPrompt(entry, dialect) {
  return submitted?.(entry, dialect) === true;
}

export function eligiblePrompt(row, dialect) {
  return validRecordingId(row?.id) && Number(row.usage_dialect?.id) === Number(dialect)
    && row.needs_audio === true && row.recording_count === 0 && !!row.display_writing
    && row.status !== 'redirected';
}

export function quickPromptSeed(row, dialect) {
  const dialectId = Number(dialect?.id);
  if (!validRecordingId(dialect?.id) || !String(dialect.qualified_code || '').trim()
    || !eligiblePrompt(row, dialectId) || row.status !== 'reviewed') return null;
  const writing = typeof row.display_writing === 'string' ? row.display_writing.trim() : '';
  const gloss = typeof row.summary === 'string' ? row.summary.trim() : '';
  if (!writing || writing.length > 100 || !gloss || gloss.length > 300) return null;
  return {
    entryId: Number(row.id), dialectId, writing, gloss,
  };
}
