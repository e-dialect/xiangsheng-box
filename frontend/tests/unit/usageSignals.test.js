import { flushPromises, shallowMount } from '@vue/test-utils';
import {
  afterEach, beforeEach, expect, it, vi,
} from 'vitest';
import UsageSignalAction from '@/components/UsageSignalAction.vue';
import UsageSignalPicker from '@/components/UsageSignalPicker.vue';
import { requireAuth, takeResumedEditor } from '@/services/authGuard';
import { confirm, notify } from '@/services/feedback';
import { goRecord } from '@/services/navigation';
import { hydrateAppSessionFromStorage } from '@/services/session';
import {
  currentSignal, observeSignal, readSignal, releaseSignal, signalTarget, writeSignal,
} from '@/services/usageSignals';
import request from '@/utils/request';

vi.mock('station-materials.json', () => import('../fixtures/stationExample'));
vi.mock('@/services/feedback', () => ({
  cancelConfirmation: vi.fn(), confirm: vi.fn(), notify: vi.fn(),
}));
vi.mock('@/services/guantou', () => ({
  listAllDialects: vi.fn(async () => [{ id: 87, name: '富顺' }]),
}));
vi.mock('@/services/authGuard', () => ({
  requireAuth: vi.fn(), takeResumedEditor: vi.fn(),
}));
vi.mock('@/services/capabilities', () => ({
  CAPABILITIES: { RECORDING: 'recording', USAGE_ATTESTATION: 'usage_attestation' },
  ensureCapability: () => true,
  isCapabilityEnabled: () => true,
}));
vi.mock('@/services/navigation', async (original) => ({ ...await original(), goRecord: vi.fn() }));
vi.mock('@/services/productAnalytics', () => ({
  PRODUCT_EVENTS: { EVIDENCE_SUBMIT: 'evidence_submit' }, trackProductEvent: vi.fn(),
}));
vi.mock('@/utils/request', () => ({
  default: { get: vi.fn(), post: vi.fn(), put: vi.fn() },
}));

const primary = { id: 87, name: '富顺' };
const target = { recordingId: 11, entryId: 21 };
const row = {
  recording_id: 11, entry_id: 21, mine: null, public_count: 0,
};
const readResult = (dialect = primary) => ({ results: [row], primary_dialect: dialect });
const same = 'same_word_and_sound';
const dissent = 'different_word';
const sibling = { recordingId: 12, entryId: 21 };
const siblingRow = { ...row, recording_id: sibling.recordingId };
const mine = (kind) => ({ kind, dialect_id: primary.id });
const feedback = new Map();

function clips(...results) {
  return { results, primary_dialect: primary };
}
function deferredReply() {
  let resolve;
  const promise = new Promise((done) => { resolve = done; });
  return { promise, resolve };
}
let storage;
let state;

function setOwner(id) {
  storage = { id, token: id ? `token-${id}` : '' };
  state = { userInfo: { id } };
  hydrateAppSessionFromStorage(state);
}

async function action(surface = 'listen', pickUsageDialect = vi.fn(), clip = target) {
  const component = shallowMount(UsageSignalAction, {
    props: { target: clip, surface },
    global: { provide: { pickUsageDialect } },
  });
  await flushPromises();
  return component;
}

beforeEach(() => {
  vi.resetAllMocks();
  vi.stubGlobal('uni', {
    getStorageSync: (key) => storage[key],
    setStorageSync: (key, value) => { storage[key] = value; },
    $emit: vi.fn(),
  });
  vi.stubGlobal('getApp', () => ({ globalData: state }));
  setOwner(7);
  requireAuth.mockReturnValue(true);
  feedback.clear();
  request.get.mockImplementation(async (path, { recording_ids: ids }) => ({
    ...readResult(),
    results: ids.split(',').includes(String(target.recordingId))
      ? [{ ...row, mine: feedback.get(target.recordingId) || null }] : [],
  }));
  request.post.mockImplementation(async (path, {
    kind, dialect_id: dialect, recording_id: recording, entry_id: entry,
  }) => {
    const vote = kind === 'withdraw' ? null : { kind, dialect_id: dialect };
    feedback.set(recording, vote);
    return {
      ...row, recording_id: recording, entry_id: entry, mine: vote,
    };
  });
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

it('requires a current accepted public primary association to the displayed entry', () => {
  const link = {
    entry: { id: 21 }, is_current: true, status: 'accepted', role: 'primary',
  };
  const clip = {
    id: 11, visibility: true, status: 'published', entry_links: [link], usage_dialect: { id: 3 },
  };
  expect(signalTarget(clip, 21)).toEqual(target);
  expect(signalTarget(clip, 22)).toBeNull();
  [
    { visibility: false }, { status: 'pending' }, { is_test: true },
    { entry_links: [link, link] },
    ...[{ role: 'mention' }, { status: 'suggested' }, { is_current: false }]
      .map((patch) => ({ entry_links: [{ ...link, ...patch }] })),
  ].forEach((patch) => expect(signalTarget({ ...clip, ...patch })).toBeNull());
});

it('coalesces duplicate cards, chunks by 50, and ignores hidden or mismatched rows', async () => {
  request.get.mockResolvedValue({
    results: [{ ...row, public_count: 2 }, { ...row, recording_id: 12, entry_id: 22 }],
    primary_dialect: primary,
  });
  const handles = Array.from({ length: 51 }, (_, index) => (
    observeSignal({ ...target, recordingId: index + 11 })
  ));
  const duplicate = observeSignal(target);
  expect(duplicate).toBe(handles[0]);
  await Promise.all(handles.map(readSignal));
  expect(request.get.mock.calls.map(([, query]) => query.recording_ids.split(',').length))
    .toEqual([50, 1]);
  expect(duplicate.state.count).toBe(0);
  expect(handles[1].state.available).toBe(false);
  expect(await writeSignal(handles[1], same, 'listen')).toBe(false);
  expect(request.post).not.toHaveBeenCalled();
  handles.forEach(releaseSignal);
  expect(currentSignal(duplicate)).toBe(true);
  releaseSignal(duplicate);
});

it('never guesses an eligible recording after a failed lookup, or when a row is absent', async () => {
  request.get.mockRejectedValueOnce(new Error()).mockResolvedValueOnce({ results: [] });
  const card = await action();
  expect(card.find('.usage-signal__toggle').exists()).toBe(true);
  await card.vm.submit();
  expect(card.find('.usage-signal__toggle').exists()).toBe(false);
  expect(request.post).not.toHaveBeenCalled();
  card.unmount();
});

it('shows divergence choices for four seconds and never opens the recorder automatically', async () => {
  const card = await action();
  vi.useFakeTimers();
  await Promise.all([card.vm.submit(), card.vm.submit()]);
  expect(request.post).toHaveBeenCalledTimes(1);
  expect(request.post.mock.calls[0][1]).toEqual({
    recording_id: 11, entry_id: 21, kind: same, dialect_id: 87,
  });
  expect(confirm).not.toHaveBeenCalled();
  expect(card.text()).toContain('我在富顺也这么说');
  expect(card.find('.usage-signal__choices').exists()).toBe(true);
  await vi.advanceTimersByTimeAsync(4001);
  expect(card.find('.usage-signal__choices').exists()).toBe(false);
  await card.vm.submit();
  await card.vm.submit();
  await card.vm.submit('same_word_diff_sound');
  expect(goRecord).not.toHaveBeenCalled();
  await card.get('.usage-signal__record').trigger('click');
  expect(goRecord).toHaveBeenCalledWith({ entry_id: 21, dialect_id: 87 });
  await card.vm.submit();
  expect(request.post.mock.calls.at(-1)[1]).toEqual({
    entry_id: 21, recording_id: 11, kind: 'withdraw',
  });
  expect(uni.$emit).toHaveBeenLastCalledWith('usage-signal-change', target);
  card.unmount();
});

it('updates the original signal to a different word and reconciles a lost withdrawal', async () => {
  const card = await action();
  await card.vm.submit();
  await card.vm.submit('different_word');
  expect(card.text()).toContain('我用别的词');
  feedback.delete(target.recordingId);
  request.post.mockRejectedValueOnce(new Error('断开连接'));
  await card.vm.submit();
  await flushPromises();
  expect(notify).toHaveBeenCalledWith({ title: '断开连接' });
  expect(card.vm.row.mine).toBeNull();
  expect(request.get).toHaveBeenCalledTimes(4);
  card.unmount();
});

it('refreshes both panes after dissent and withdrawal, without relabeling the viewer’s other clip', async () => {
  const snapshots = [
    { ...row, mine: mine(same), public_count: 3 },
    { ...siblingRow, mine: mine(same), public_count: 3 },
    {
      ...row, recording_id: 13, entry_id: 22, public_count: 5,
    },
  ];
  request.get.mockImplementation(async (path, { recording_ids: ids }) => (
    clips(...snapshots.filter((item) => ids.split(',').includes(String(item.recording_id))))
  ));
  request.post.mockImplementation(async (path, { kind }) => {
    const disagree = kind === dissent;
    snapshots[0] = { ...snapshots[0], public_count: disagree ? 0 : 3 };
    snapshots[1] = {
      ...siblingRow, mine: disagree ? mine(dissent) : null, public_count: disagree ? 0 : 3,
    };
    return snapshots[1];
  });

  const [feed, detail, unrelated] = await Promise.all([
    action(),
    action('recording', vi.fn(), sibling),
    action('recording', vi.fn(), { recordingId: 13, entryId: 22 }),
  ]);
  try {
    expect(feed.text()).toContain('3 人认可这段录音');
    expect(detail.text()).toContain('3 人认可这段录音');
    await detail.vm.submit(dissent);
    await flushPromises();
    expect(request.get.mock.calls.map(([, query]) => query.recording_ids)).toEqual(['11,12,13', '11,12']);
    expect(feed.text()).toContain('我在富顺也这么说');
    expect(detail.text()).toContain('我用别的词');
    expect(feed.text()).not.toContain('人认可这段录音');
    expect(detail.text()).not.toContain('人认可这段录音');
    expect(unrelated.text()).toContain('5 人认可这段录音');

    await detail.vm.submit();
    await flushPromises();
    expect(request.get.mock.calls.map(([, query]) => query.recording_ids)).toEqual([
      '11,12,13', '11,12', '11,12',
    ]);
    expect(feed.text()).toContain('3 人认可这段录音');
    expect(detail.text()).toContain('3 人认可这段录音');
    expect(detail.vm.row.mine).toBeNull();
  } finally {
    [feed, detail, unrelated].forEach((wrapper) => wrapper.unmount());
  }
});

it('does not restore a sibling’s obsolete lookup after a newer entry refresh', async () => {
  request.get.mockResolvedValueOnce(clips(siblingRow));
  const second = observeSignal(sibling);
  await readSignal(second);
  const obsolete = deferredReply();
  request.get.mockReturnValueOnce(obsolete.promise);
  const first = observeSignal(target);
  const pendingOld = readSignal(first);
  await flushPromises();
  request.post.mockResolvedValueOnce({ ...siblingRow, mine: mine(dissent) });
  request.get.mockResolvedValueOnce(clips(row, { ...siblingRow, mine: mine(dissent) }));
  await writeSignal(second, dissent, 'recording');
  await readSignal(first);
  expect(first.state.count).toBe(0);
  obsolete.resolve(clips({ ...row, public_count: 3 }));
  await pendingOld;
  expect(first.state.count).toBe(0);
  expect(second.state.mine?.kind).toBe(dissent);
  [first, second].forEach(releaseSignal);
});

it('uses a fresh count when a prior write resolves after another clip enters dispute', async () => {
  request.get.mockResolvedValueOnce(clips(
    { ...row, public_count: 3 },
    { ...siblingRow, public_count: 3 },
  ));
  const first = observeSignal(target);
  const second = observeSignal(sibling);
  await Promise.all([readSignal(first), readSignal(second)]);
  const firstWrite = deferredReply();
  const agreed = { ...row, mine: mine(same) };
  const disagreed = { ...siblingRow, mine: mine(dissent) };
  request.post.mockReturnValueOnce(firstWrite.promise).mockResolvedValueOnce(disagreed);
  request.get.mockResolvedValue(clips(agreed, disagreed));

  const pendingFirst = writeSignal(first, same, 'listen');
  await writeSignal(second, dissent, 'recording');
  expect(first.state.count).toBe(0);
  firstWrite.resolve({ ...agreed, public_count: 3 });
  await pendingFirst;
  await flushPromises();
  expect(first.state.count).toBe(0);
  expect(first.state.mine?.kind).toBe(same);
  expect(second.state.count).toBe(0);
  expect(second.state.mine?.kind).toBe(dissent);
  [first, second].forEach(releaseSignal);
});

it('keeps a guest intent scoped to its recording and waits for another tap after login', async () => {
  setOwner('');
  requireAuth.mockReturnValueOnce(false);
  const guest = await action();
  await guest.vm.submit();
  expect(requireAuth).toHaveBeenCalledWith('attest_usage', { ...target, page: 'listen' });
  expect(request.get.mock.calls[0][3].auth).toBe(false);
  guest.unmount();
  setOwner(7);
  takeResumedEditor.mockReturnValueOnce(target);
  const member = await action('recording');
  expect(takeResumedEditor).toHaveBeenCalledWith('attest_usage', target);
  expect(member.text()).toContain('请点按');
  expect(request.post).not.toHaveBeenCalled();
  expect(request.put).not.toHaveBeenCalled();
  await member.vm.submit();
  expect(request.post).toHaveBeenCalledTimes(1);
  member.unmount();
});

it('requires explicit selection and consent before saving a primary dialect and confirming', async () => {
  request.get.mockResolvedValueOnce(readResult(null));
  const { listAllDialects } = await import('@/services/guantou');
  listAllDialects.mockResolvedValue([primary]);
  const picker = shallowMount(UsageSignalPicker);
  const pick = async () => {
    const pending = picker.vm.pick();
    await flushPromises();
    picker.vm.choose({ value: 87 });
    return pending;
  };
  const card = await action('listen', pick);
  confirm.mockResolvedValueOnce(false).mockResolvedValueOnce(true);
  await card.vm.submit();
  expect(request.put).not.toHaveBeenCalled();
  expect(request.post).not.toHaveBeenCalled();
  request.put.mockResolvedValueOnce({ token: 'updated', user: { id: 7, primary_dialect: primary } });
  await card.vm.submit();
  expect(request.put).toHaveBeenCalledWith('/users/7', { user: { primary_dialect_id: 87 } }, true);
  expect(request.post.mock.calls[0][1].dialect_id).toBe(87);
  card.unmount();
  picker.unmount();
});

it('drops a late result on account switch and does not expose the old confirmation', async () => {
  const card = await action();
  let resolve;
  request.post.mockReturnValueOnce(new Promise((done) => { resolve = done; }));
  const pending = card.vm.submit();
  await flushPromises();
  setOwner(8);
  resolve({ ...row, mine: { kind: same, dialect_id: 87 } });
  await pending;
  await flushPromises();
  expect(card.vm.row.mine).toBeNull();
  expect(uni.$emit).not.toHaveBeenCalled();
  card.unmount();
});

it('dismisses a pending dialect selection when the account changes', async () => {
  const { listAllDialects } = await import('@/services/guantou');
  listAllDialects.mockResolvedValueOnce([primary]);
  const picker = shallowMount(UsageSignalPicker);
  const selected = picker.vm.pick();
  await flushPromises();
  expect(picker.vm.visible).toBe(true);
  setOwner(8);
  await expect(selected).resolves.toBeNull();
  expect(picker.vm.visible).toBe(false);
  picker.unmount();
});
