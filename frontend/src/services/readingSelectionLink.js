import { updateReadingSelection } from '@/services/layoutState';

// Keep H5's copyable URL on the current selection without adding a back step.
export default function replaceReadingLink(message, keys) {
  // #ifdef H5
  if (!message?.path || typeof window === 'undefined' || !window.history?.replaceState) return;
  const url = new URL(window.location.href);
  const shared = new URL(message.path, url.origin);
  const changes = Object.fromEntries(keys.map((key) => [key, shared.searchParams.get(key)]));
  const writing = keys.includes('writing') ? changes.writing : '';
  if (updateReadingSelection(shared.pathname, changes, writing)) return;
  if (shared.pathname !== url.pathname) return;
  keys.forEach((key) => {
    const value = shared.searchParams.get(key);
    if (value) url.searchParams.set(key, value);
    else url.searchParams.delete(key);
  });
  window.history.replaceState(window.history.state, '', url.href);
  // #endif
}
