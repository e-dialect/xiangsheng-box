// Visible pages re-read their own authorized data after a bookmark write.
const listeners = new Set();

export function subscribeEntryBookmarks(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function publishEntryBookmarkChange(id, source) {
  listeners.forEach((listener) => listener(id, source));
}
