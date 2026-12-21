import { dialectPathNames } from '@/utils/dialectTree';
import { membershipSession } from './circleMembership';

const FEEDBACK_WINDOW_MS = 15_000;
let pendingSubmission = null;

export function markRecordingSubmitted(id) {
  if (!/^[1-9]\d*$/u.test(id)) return;
  pendingSubmission = {
    id: String(id), session: membershipSession(), expiresAt: Date.now() + FEEDBACK_WINDOW_MS,
  };
}

export function takeRecordingSubmission(id) {
  const pending = pendingSubmission;
  if (!pending) return false;
  if (pending.expiresAt <= Date.now() || pending.session !== membershipSession()) {
    pendingSubmission = null;
    return false;
  }
  // A previous detail pane can become visible before the new one.
  if (pending.id !== String(id)) return false;
  pendingSubmission = null;
  return true;
}

export function recordingSubmissionStamp(recording, viewerId) {
  if (!viewerId || String(recording?.recorder?.id) !== String(viewerId)
    || !['draft', 'published'].includes(recording.status)) return null;

  const dialect = dialectPathNames(recording.usage_dialect).join(' · ');
  // The calendar date is the date in the API's creation timestamp.
  const timestamp = recording.created_at;
  const date = typeof timestamp === 'string'
    && /^\d{4}-\d{2}-\d{2}T/u.test(timestamp)
    && Number.isFinite(Date.parse(timestamp))
    ? timestamp.slice(0, 10) : '';
  return dialect || date ? { dialect, date } : null;
}
