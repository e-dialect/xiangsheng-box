import { flushPromises, shallowMount } from '@vue/test-utils';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import BookmarksPage from '@/pages/users/bookmarks.vue';
import EntryDetails from '@/components/details/EntryDetailBody.vue';
import {
  getEntry, listEntryBookmarks, listRecordings, unbookmarkEntry,
} from '@/services/entryRecording';

vi.mock('@/services/entryRecording', async (original) => ({
  ...await original(), getEntry: vi.fn(), listEntryBookmarks: vi.fn(), listRecordings: vi.fn(), unbookmarkEntry: vi.fn(),
}));
vi.mock('@/services/authGuard', async (original) => ({ ...await original(), requireAuth: () => true }));
vi.mock('@/services/feedback', async (original) => ({ ...await original(), notifySuccess: vi.fn() }));

function deferred() {
  let resolve;
  const promise = new Promise((done) => { resolve = done; });
  return { promise, resolve };
}

const wrappers = [];
function page(component, data = {}) {
  const wrapper = shallowMount(component, { data: () => data });
  wrappers.push(wrapper);
  return wrapper.vm;
}

const entry = { id: 21, is_bookmarked: true, status: 'reviewed' };
const before = { count: 1, results: [entry] };
const after = { count: 0, results: [] };

describe('bookmark changes across page navigation', () => {
  beforeEach(() => vi.resetAllMocks());
  afterEach(() => wrappers.splice(0).forEach((wrapper) => wrapper.unmount()));

  it.each([false, true])('refreshes after a detail removal completes on return (GET pending: %s)', async (reading) => {
    const list = page(BookmarksPage);
    const detail = page(EntryDetails, { id: 21, entry: { ...entry }, loading: false });
    const removal = deferred();
    unbookmarkEntry.mockReturnValueOnce(removal.promise);
    listEntryBookmarks.mockResolvedValueOnce(before);
    BookmarksPage.onShow.call(list);
    await flushPromises();
    BookmarksPage.onHide.call(list);
    const writing = detail.toggleBookmark();
    const snapshot = deferred();
    listEntryBookmarks.mockReturnValueOnce(snapshot.promise).mockResolvedValueOnce(after);
    BookmarksPage.onShow.call(list);
    if (!reading) {
      snapshot.resolve(before);
      await flushPromises();
    }
    removal.resolve({ bookmarked: false });
    await writing;
    if (reading) snapshot.resolve(before);
    await flushPromises();
    expect(listEntryBookmarks).toHaveBeenCalledTimes(3);
    expect(list.entries).toEqual([]);
    expect(list.total).toBe(0);
  });

  it('discards another visible detail’s stale GET for the same entry', async () => {
    const first = page(EntryDetails, { id: 21, entry: { ...entry }, loading: false });
    const removal = deferred();
    unbookmarkEntry.mockReturnValueOnce(removal.promise);
    const writing = first.toggleBookmark();
    const next = page(EntryDetails, { id: 21 });
    const stale = deferred();
    getEntry.mockReturnValueOnce(stale.promise).mockResolvedValueOnce({ ...entry, is_bookmarked: false });
    listRecordings.mockResolvedValue({ results: [] });
    EntryDetails.methods.showDetail.call(next);
    const reading = next.load();
    removal.resolve({ bookmarked: false });
    await writing;
    await flushPromises();
    stale.resolve({ ...entry });
    await reading;
    expect(getEntry).toHaveBeenCalledTimes(2);
    expect(next.entry.is_bookmarked).toBe(false);
  });

  it('does not apply a late detail mutation to another entry', async () => {
    const detail = page(EntryDetails, { id: 21, entry: { ...entry }, loading: false });
    const removal = deferred();
    unbookmarkEntry.mockReturnValueOnce(removal.promise);
    const writing = detail.toggleBookmark();
    detail.id = 22;
    detail.entry = { id: 22, is_bookmarked: true };
    removal.resolve({ bookmarked: false });
    await writing;
    expect(detail.entry.is_bookmarked).toBe(true);
  });
});
