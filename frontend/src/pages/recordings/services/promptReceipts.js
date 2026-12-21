import { validRecordingId } from '@/services/sharedRecording';
import { captureSessionCheck } from '@/services/session';

// H5 can recreate the hub on browser Back. Keep a small, session-only list
// until the public catalog reflects a newly submitted recording after review.
let sameSession;
let pendingReceipt;
let completed = new Set();
function receipts() {
  if (!sameSession?.()) {
    sameSession = captureSessionCheck();
    pendingReceipt = null;
    completed = new Set();
  }
  return completed;
}

export function completePrompt(entry, dialect, recordingId) {
  const recent = receipts();
  pendingReceipt = validRecordingId(recordingId)
    ? { dialect: String(dialect), recordingId, expires: Date.now() + 15000 } : null;
  recent.add(`${dialect}:${entry}`);
  if (recent.size > 100) recent.delete(recent.values().next().value);
}

export function promptCompleted(entry, dialect) {
  return receipts().has(`${dialect}:${entry}`);
}

// Consume only on return to the matching prompt feed. Never persist the
// receipt or carry audio URLs and speaker information back to the hub.
export function takePromptReceipt(dialect) {
  const receipt = pendingReceipt;
  pendingReceipt = null;
  if (!receipt || !sameSession() || receipt.expires <= Date.now()
    || receipt.dialect !== String(dialect)) return null;
  return receipt.recordingId;
}
