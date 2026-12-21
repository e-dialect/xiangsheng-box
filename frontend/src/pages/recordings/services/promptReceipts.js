import { captureSessionCheck } from '@/services/session';

// H5 can recreate the hub on browser Back. Keep a small, session-only list
// until the public catalog reflects a newly submitted recording after review.
let sameSession;
let completed = new Set();
function receipts() {
  if (!sameSession?.()) {
    sameSession = captureSessionCheck();
    completed = new Set();
  }
  return completed;
}

export function completePrompt(entry, dialect) {
  const recent = receipts();
  recent.add(`${dialect}:${entry}`);
  if (recent.size > 100) recent.delete(recent.values().next().value);
}

export function promptCompleted(entry, dialect) {
  return receipts().has(`${dialect}:${entry}`);
}
