import { shallowRef } from 'vue';
import { readingText } from '@/utils/pronunciationAlignment';
import confirmedHeadword, { recordingAccent } from '@/utils/recordingPresentation';
import { membershipSession } from './circleMembership';
import { recordingReadingLabel } from './recordingReadingType';

// Carry only public tab captions across one redirect. No recording objects,
// contributor information, media URLs or editor state enter the URL/storage.
export function recordingCaption(row) {
  if (row?.visibility !== true || row.status !== 'published' || !/^[1-9]\d*$/u.test(row.id)) return null;
  const unresolved = row.entry_links?.some((link) => link.is_current === true
    && ((link.role === 'competing' && link.status !== 'rejected')
      || (link.role === 'primary' && ['disputed', 'suggested'].includes(link.status))));
  const word = !unresolved && row.recording_type === 'word' ? confirmedHeadword(row)?.entry : null;
  const clip = row.pronunciation;
  const reading = clip?.source === 'legacy_recording'
    ? readingText(clip.pinyin || clip.base_romanization || clip.ipa)
    : readingText(row.original_pronunciation);
  return {
    id: Number(row.id),
    entry: Number(word?.id) || null,
    title: readingText(word?.display_writing || row.original_writing).slice(0, 32),
    place: recordingAccent(row.usage_dialect, row.pronunciation)
      || readingText(row.usage_dialect?.name),
    sound: [reading.slice(0, 32), recordingReadingLabel(row)].filter(Boolean).join(' · '),
  };
}

let pending;
let timer;

export function carryRecordingTabs(id, state) {
  clearTimeout(timer);
  pending = { id: Number(id), state };
  timer = setTimeout(() => { pending = null; }, 6000);
}

export function takeRecordingTabs(id) {
  const last = pending;
  pending = null;
  clearTimeout(timer);
  const session = membershipSession();
  if (last?.id === Number(id) && last.state.session === session) return last.state;
  return { session, feed: [], drafts: new Map() };
}

export function startRecordingTabs(id, rows) {
  const index = rows.findIndex((row) => Number(row?.id) === Number(id));
  const start = Math.max(0, Math.min(index - 10, rows.length - 24));
  const feed = rows.slice(start, start + 24).map(recordingCaption).filter(Boolean);
  if (feed.some((row) => row.id === Number(id))) {
    carryRecordingTabs(id, { session: membershipSession(), feed, drafts: new Map() });
  }
}

// Preview intent travels in memory only, never in a recording URL or a share.
export const pendingRecordingPoster = shallowRef(null);

export function requestRecordingPoster(id) {
  pendingRecordingPoster.value = {
    id: String(id), session: membershipSession(), expires: Date.now() + 6000,
  };
}

export function isCurrentPosterRequest(request, id) {
  return request?.id === String(id) && request.session === membershipSession()
    && request.expires > Date.now();
}

export function takeRecordingPosterRequest(id) {
  const request = pendingRecordingPoster.value;
  pendingRecordingPoster.value = null;
  return isCurrentPosterRequest(request, id) ? request : null;
}
