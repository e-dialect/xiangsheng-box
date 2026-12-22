import rawRequest from '@/utils/rawRequest';
import { canPlayRecording } from '@/services/playbackAvailability';
import { validRecordingId } from '@/services/sharedRecording';
import { hasSubmittedPrompt, quickPromptSeed } from '@/services/recordings/quickPrompt';

const anonymous = { auth: false, visitor: false, loading: false };
const limit = 100;

function candidates(row, dialectId) {
  return (row.public_recordings || []).filter((clip) => (
    validRecordingId(clip?.id) && !clip.is_test
    && Number(clip.usage_dialect?.id) === dialectId
    && clip.entry_links?.some((link) => (
      Number(link.entry_id) === Number(row.id) && link.role === 'primary'
      && link.is_current === true && link.status === 'accepted'
    ))
  ));
}

async function ownedClips(scope, owner, wanted, current) {
  const mine = new Set();
  const query = {
    ...scope, recorder_id: owner, public: true, role: 'primary', status: 'published', recording_type: 'word',
  };
  let page = 1;
  let lastPage = Infinity;
  let previousNext;
  while (current() && page <= lastPage && mine.size < wanted.size) {
    // Keep the original anonymous request and scope. Never fetch the server's next URL.
    // eslint-disable-next-line no-await-in-loop
    const response = await rawRequest.get('/recordings/', { ...query, page }, anonymous)
      .catch(() => null);
    if (!current() || !response?.results?.length) break;
    response.results.forEach((row) => {
      const id = Number(row.id);
      if (wanted.has(id) && row.visibility === true && row.status === 'published' && !row.is_test
          && Number(row.recorder?.id) === Number(owner)
          && Number(row.usage_dialect?.id) === scope.dialect_id) mine.add(id);
    });
    if (!response.next || response.next === previousNext) break;
    previousNext = response.next;
    if (page === 1 && Number.isSafeInteger(response.count)) {
      lastPage = Math.ceil(response.count / scope.page_size);
    }
    page += 1;
  }
  return mine;
}

// The card contains a bounded list of public clip IDs. A missing match never
// proves that nobody has made a recording, or that the viewer has not.
export default async function loadCoverageSample(dialect, owner, current) {
  const dialectId = Number(dialect?.id);
  if (!validRecordingId(dialectId) || !validRecordingId(owner)) return [];
  const scope = { dialect_id: dialectId, dialect_scope: 'exact', page_size: limit };
  const catalogue = await rawRequest.get('/entries/', {
    ...scope, status: 'reviewed', ordering: 'id',
  }, anonymous);
  if (!current()) return [];
  const seen = new Set();
  const rows = catalogue.results.filter((entry) => {
    const id = Number(entry?.id);
    if (!validRecordingId(entry?.id) || !entry.display_writing?.trim()
        || entry.status !== 'reviewed' || Number(entry.usage_dialect?.id) !== dialectId
        || seen.has(id)) return false;
    seen.add(id);
    return true;
  }).slice(0, limit);

  // One representative per entry, batched by canPlayRecording (50 per request).
  const items = await Promise.all(rows.map(async (entry) => {
    const item = { id: Number(entry.id), text: entry.display_writing.trim() };
    const [clip] = candidates(entry, dialectId);
    if (clip && await canPlayRecording(clip.id)) {
      return { ...item, state: 'public', clip: Number(clip.id) };
    }
    if (hasSubmittedPrompt(item.id, dialectId)) return { ...item, state: 'submitted' };
    if (!entry.public_recordings?.length && quickPromptSeed(entry, dialect)) {
      return { ...item, state: 'missing' };
    }
    return { ...item, state: 'unknown' };
  }));
  if (!current() || !items.some((item) => item.clip)) return items;
  try {
    const wanted = new Set(items.flatMap((item, index) => (
      item.clip ? candidates(rows[index], dialectId).map((clip) => Number(clip.id)) : []
    )));
    const mine = await ownedClips(scope, owner, wanted, current);
    if (!current()) return [];
    return Promise.all(items.map(async (item, index) => {
      if (!item.clip) return item;
      const own = candidates(rows[index], dialectId).find((clip) => mine.has(Number(clip.id)));
      return own && (item.clip === Number(own.id) || await canPlayRecording(own.id))
        ? { ...item, state: 'mine' } : item;
    }));
  } catch {
    return items;
  }
}
