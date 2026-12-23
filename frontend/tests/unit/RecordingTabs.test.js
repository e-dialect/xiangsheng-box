import { flushPromises, mount, shallowMount } from '@vue/test-utils';
import {
  afterEach, beforeEach, expect, it, vi,
} from 'vitest';
import EntryRecordingCard from '@/components/EntryRecordingCard.vue';
import RecordingTabs from '@/components/details/RecordingTabs.vue';
import Details from '@/components/details/RecordingDetailBody.vue';
import { listRecordings } from '@/services/entryRecording';
import { canPlayRecording } from '@/services/playbackAvailability';
import { goRecordingDetail } from '@/services/navigation';
import { layoutState } from '@/services/layoutState';
import { markRecordingSubmitted } from '@/services/recordingSubmissionFeedback';
import {
  isCurrentPosterRequest, pendingRecordingPoster, requestRecordingPoster, startRecordingTabs,
  takeRecordingPosterRequest, takeRecordingTabs,
} from '@/services/recordingTabs';

vi.mock('@/services/entryRecording', async (original) => ({
  ...(await original()), listRecordings: vi.fn(),
}));
vi.mock('@/services/playbackAvailability', () => ({ canPlayRecording: vi.fn() }));
vi.mock('@/services/navigation', async (original) => ({
  ...(await original()), goRecordingDetail: vi.fn(),
}));

let token;
const clip = (id, extra = {}) => ({
  id,
  visibility: true,
  status: 'published',
  recording_type: 'word',
  usage_dialect: { name: '城里' },
  pronunciation: { source: 'legacy_recording', pinyin: 'gia2' },
  recorder: { nickname: '隐藏投稿人' },
  audio_url: 'secret',
  entry_links: [{
    is_current: true, status: 'accepted', role: 'primary', entry: { id: 9, display_writing: '行' },
  }],
  ...extra,
});

beforeEach(() => {
  token = 'a';
  vi.stubGlobal('uni', { getStorageSync: () => token });
  canPlayRecording.mockImplementation(async (id) => id !== 5);
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.clearAllMocks();
});

it('keeps the new receipt when the previous pane resumes before its replacement', () => {
  const previous = { id: 18, load: vi.fn() };
  const submitted = { id: '17', load: vi.fn() };
  markRecordingSubmitted(17);
  Details.methods.showDetail.call(previous);
  expect(previous.justSubmitted).toBe(false);
  Details.methods.showDetail.call(submitted);
  expect(submitted.justSubmitted).toBe(true);
  Details.methods.showDetail.call(submitted);
  expect(submitted.justSubmitted).toBe(false);
});

it('shows only public playable clips attached to the same accepted word', async () => {
  listRecordings.mockResolvedValue({
    results: [
      clip(1), clip(2), clip(2), clip(3, { visibility: false }), clip(4, { status: 'pending' }),
      clip(5), clip(6, { entry_links: [] }),
    ],
  });
  const wrapper = mount(RecordingTabs, { props: { recording: clip(1) } });
  await flushPromises();
  expect(listRecordings).toHaveBeenCalledWith(
    expect.objectContaining({ entry_id: 9, public: true }),
  );
  const tabs = wrapper.findAll('[role="tab"]');
  expect(tabs).toHaveLength(2);
  expect(tabs[0].attributes('aria-selected')).toBe('true');
  expect(tabs[1].text()).toContain('gia2');
  expect(tabs[1].text()).not.toBe(tabs[0].text());
  expect(wrapper.html()).not.toMatch(/secret|隐藏投稿人/u);
  await tabs[0].trigger('click');
  await tabs[1].trigger('keydown', { key: 'Enter' });
  expect(wrapper.emitted('choose')).toEqual([[2]]);
  await wrapper.setProps({ recording: clip(5) });
  await flushPromises();
  expect(wrapper.find('[role="tablist"]').exists()).toBe(false);
  wrapper.unmount();
});

it('falls back to a bounded public list for clips without a headword and hides singleton lists', async () => {
  const recording = clip(1, { entry_links: [] });
  startRecordingTabs(1, [recording, clip(2), clip(3, { visibility: false }), clip(5)]);
  const { feed } = takeRecordingTabs(1);
  expect(JSON.stringify(feed)).not.toMatch(/secret|隐藏投稿人/u);
  const wrapper = mount(RecordingTabs, { props: { recording, feed } });
  await flushPromises();
  expect(listRecordings).not.toHaveBeenCalled();
  expect(wrapper.findAll('[role="tab"]')).toHaveLength(2);
  expect(wrapper.text()).toContain('列表');
  wrapper.unmount();
  const single = mount(RecordingTabs, { props: { recording } });
  await flushPromises();
  expect(single.find('[role="tablist"]').exists()).toBe(false);
  single.unmount();
});

it('replaces the active clip, stops the player and scopes drafts to the same clip and session', () => {
  const draft = { recordingId: 1, body: '评论草稿' };
  const editor = {
    discussionEditor: () => ({ context: draft }),
    canWrite: true,
    form: { body: '' },
    restoreDiscussion: vi.fn(),
  };
  const player = { stopPlayback: vi.fn() };
  const page = {
    id: 1,
    tabState: takeRecordingTabs(1),
    discussionActive: true,
    recording: clip(1),
    $refs: { discussion: editor, player },
  };
  Details.methods.switchRecording.call(page, 2);
  expect(player.stopPlayback).toHaveBeenCalled();
  expect(goRecordingDetail).toHaveBeenCalledWith(2, { replace: true, sibling: true });
  page.tabState = takeRecordingTabs(2);
  page.id = 2;
  page.recording = clip(2);
  Details.methods.restoreTabDraft.call(page);
  expect(editor.restoreDiscussion).not.toHaveBeenCalled();
  Details.methods.switchRecording.call(page, 1);
  page.tabState = takeRecordingTabs(1);
  page.id = 1;
  page.recording = clip(1);
  Details.methods.restoreTabDraft.call(page);
  expect(editor.restoreDiscussion).toHaveBeenCalledWith(draft);
  Details.methods.switchRecording.call(page, 2);
  token = 'b';
  expect(takeRecordingTabs(2).drafts.size).toBe(0);
});

it('carries a poster preview only once for the same recording and session', () => {
  requestRecordingPoster(7);
  expect(takeRecordingPosterRequest('7')).toMatchObject({ id: '7' });
  expect(takeRecordingPosterRequest('7')).toBeNull();
  requestRecordingPoster(7);
  expect(takeRecordingPosterRequest(9)).toBeNull();
  expect(takeRecordingPosterRequest(7)).toBeNull();
  requestRecordingPoster(7);
  token = 'b';
  expect(takeRecordingPosterRequest(7)).toBeNull();
});

it('lets only the active matching pane claim an intent after navigation', () => {
  const previous = layoutState.detailTarget;
  try {
    layoutState.detailTarget = { token: 2, key: 'recording' };
    requestRecordingPoster(7);
    const request = pendingRecordingPoster.value;
    const pane = {
      discussionActive: true,
      fromShare: false,
      id: 7,
      paneTarget: { token: 1 },
      previewRequestedPoster: vi.fn(),
    };
    Details.watch.incomingPoster.call(pane, request);
    expect(pane.previewRequestedPoster).not.toHaveBeenCalled();
    pane.paneTarget = layoutState.detailTarget;
    Details.watch.incomingPoster.call(pane, request);
    expect(pane.previewRequestedPoster).toHaveBeenCalledOnce();
    expect(pane.requestedPoster).toBe(request);
    expect(pendingRecordingPoster.value).toBeNull();
  } finally {
    layoutState.detailTarget = previous;
  }
});

it('expires a recording poster preview request', () => {
  vi.useFakeTimers();
  try {
    requestRecordingPoster(7);
    const inFlight = takeRecordingPosterRequest(7);
    requestRecordingPoster(7);
    vi.setSystemTime(Date.now() + 6001);
    expect(isCurrentPosterRequest(inFlight, 7)).toBe(false);
    expect(takeRecordingPosterRequest(7)).toBeNull();
  } finally {
    vi.useRealTimers();
  }
});

it('preserves long original transcriptions and reads the full submitted register on word tabs', async () => {
  const ipa = 'tɕʰiŋ³³'.repeat(7);
  const original = 'kia2 '.repeat(9).trim();
  listRecordings.mockResolvedValue({
    results: [clip(2, {
      pronunciation: { source: 'legacy_recording', ipa },
      reading_type: 'colloquial',
    })],
  });
  const recording = clip(1, {
    pronunciation: { source: 'entry', pinyin: 'other', reading_type: 'colloquial' },
    original_pronunciation: original,
    reading_type: 'literary',
  });
  const wrapper = mount(RecordingTabs, { props: { recording } });
  await flushPromises();
  const [first, second] = wrapper.findAll('[role="tab"]');
  expect(first.get('.clip-switch__hint').text()).toContain(original);
  expect(first.get('.reading-stratum').text()).toBe('文');
  expect(first.attributes('aria-label')).toContain(`${original} · 文读`);
  expect(second.get('.clip-switch__hint').text()).toContain(ipa);
  expect(second.get('.reading-stratum').text()).toBe('白');
  expect(second.attributes('aria-label')).toContain(`${ipa} · 白读`);
  expect(wrapper.text()).not.toMatch(/other|文读|白读/u);
  wrapper.unmount();
});

it('prefers the submitted reading on ordinary cards and keeps unknown detail labels', async () => {
  const recording = {
    id: 22,
    recording_type: 'word',
    reading_type: 'both',
    pronunciation: { source: 'entry', reading_type: 'literary' },
  };
  const card = shallowMount(EntryRecordingCard, {
    props: { recording },
    global: { stubs: { ReadingStratumBadge: false } },
  });
  expect(card.get('.reading-stratum').text()).toBe('文白');
  expect(card.get('.reading-stratum').attributes('aria-label')).toBe('文白同读');
  await card.setProps({ recording: { ...recording, reading_type: 'unknown' } });
  expect(card.find('.reading-stratum').exists()).toBe(false);
  expect(card.text()).not.toContain('未确定');
  await card.setProps({ detailLink: false });
  expect(card.text()).toContain('未确定');
  card.unmount();
});
