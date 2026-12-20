import { reactive } from 'vue';
import request from '@/utils/request';
import { readAppSession } from './session';
import { membershipSession } from './circleMembership';
import { PRODUCT_EVENTS, trackProductEvent } from './productAnalytics';

const path = '/usage-signals/';
const kinds = ['same_word_and_sound', 'same_word_diff_sound', 'different_word'];
function id(value) {
  const number = Number(value);
  return Number.isSafeInteger(number) && number > 0 ? number : 0;
}

// A suggested, superseded or ambiguous association is not evidence for a reading.
export function signalTarget(recording, expectedEntry) {
  if (recording?.visibility !== true || recording.status !== 'published'
      || recording.is_test || !id(recording.id)
      || !Array.isArray(recording.entry_links)) return null;
  const links = recording.entry_links.filter((link) => (
    link.is_current === true && link.role === 'primary' && link.status === 'accepted'
  ));
  const entry = links[0]?.entry;
  if (links.length !== 1 || !id(entry?.id) || entry.status === 'redirected'
      || (expectedEntry && id(entry.id) !== id(expectedEntry))) return null;
  return { entryId: id(entry.id), recordingId: id(recording.id) };
}

let active;
export function signalOwner() {
  const { id: owner, user } = readAppSession();
  return [owner, user?.primary_dialect?.id || ''].join(':');
}

function channel() {
  const owner = signalOwner();
  const account = membershipSession();
  if (active?.owner !== owner || active?.account !== account) {
    active?.rows.forEach(({ state }) => {
      Object.assign(state, {
        mine: null, primary: null, count: 0, loaded: false, busy: false, available: false,
      });
    });
    active = {
      owner, account, rows: new Map(), batch: [],
    };
  }
  return active;
}

export function currentSignal(handle) {
  return handle && channel().rows.get(handle.key) === handle;
}

function matches(row, target) {
  return id(row?.recording_id) === target.recordingId && id(row?.entry_id) === target.entryId;
}

function applyResult(state, row, signedIn) {
  const count = row?.public_count;
  const mine = signedIn && kinds.includes(row?.mine?.kind) && id(row.mine.dialect_id)
    ? { kind: row.mine.kind, dialectId: id(row.mine.dialect_id) } : null;
  Object.assign(state, {
    count: Number.isSafeInteger(count) && count >= 3 ? count : 0,
    mine: state.mine?.kind === mine?.kind && state.mine?.dialectId === mine?.dialectId
      ? state.mine : mine,
    loaded: true,
    available: Boolean(row),
  });
}

const pending = new WeakMap();

function currentLookup(lookup) {
  return pending.get(lookup.handle) === lookup && currentSignal(lookup.handle);
}

async function readBatch(scope, lookups) {
  const visible = lookups.filter(currentLookup);
  try {
    if (!visible.length) return;
    const { id: viewer, user } = readAppSession();
    const response = await request.get(path, {
      recording_ids: visible.map(({ handle }) => handle.target.recordingId).join(','),
    }, true, { loading: false, auth: Boolean(viewer) });
    if (!Array.isArray(response?.results) || channel() !== scope) return;
    const primary = response.primary_dialect === undefined
      ? user?.primary_dialect : response.primary_dialect;
    visible.forEach((lookup) => {
      const { target, state } = lookup.handle;
      if (!currentLookup(lookup) || state.busy) return;
      const row = response.results.find((item) => matches(item, target));
      state.primary = viewer && id(primary?.id) ? primary : null;
      applyResult(state, row, Boolean(viewer));
    });
  } catch {
    // A press can retry a failed lookup. Never guess that there was no previous vote.
  } finally {
    lookups.forEach((lookup) => {
      if (pending.get(lookup.handle) === lookup) pending.delete(lookup.handle);
      lookup.resolve();
    });
  }
}

function queueRead(scope, handle) {
  const existing = pending.get(handle);
  if (existing) return existing.promise;
  if (!scope.batch.length) {
    Promise.resolve().then(() => {
      while (scope.batch.length) readBatch(scope, scope.batch.splice(0, 50));
    });
  }
  const lookup = { handle };
  lookup.promise = new Promise((resolve) => { lookup.resolve = resolve; });
  pending.set(handle, lookup);
  scope.batch.push(lookup);
  return lookup.promise;
}

export function readSignal(handle) {
  if (!currentSignal(handle) || handle.state.loaded) return Promise.resolve();
  return queueRead(channel(), handle);
}

function refreshEntry(scope, { entryId, recordingId }, accepted = null) {
  scope.rows.forEach((handle) => {
    if (handle.target.entryId !== entryId || !handle.references) return;
    // A word's regional group can hide or restore counts on any of its clips.
    const { state } = handle;
    pending.delete(handle);
    state.count = 0;
    if (handle !== accepted) state.loaded = false;
    queueRead(scope, handle);
  });
  uni.$emit?.('usage-signal-change', { entryId, recordingId });
}

// Share a single row between the feed, the detail pane and any retained tab.
// Rows live only while displayed. No personal signal is stored on the device.
export function observeSignal(target) {
  const scope = channel();
  const key = [target.entryId, target.recordingId].join(':');
  let handle = scope.rows.get(key);
  if (!handle) {
    handle = {
      key,
      target,
      references: 0,
      state: reactive({
        mine: null, primary: null, count: 0, loaded: false, busy: false, available: false,
      }),
    };
    scope.rows.set(key, handle);
    readSignal(handle);
  }
  handle.references += 1;
  return handle;
}

export function releaseSignal(handle) {
  if (!currentSignal(handle)) return;
  Object.assign(handle, { references: handle.references - 1 });
  if (!handle.references && !handle.state.busy) active.rows.delete(handle.key);
}

export async function writeSignal(handle, kind, surface) {
  if (!currentSignal(handle) || !readAppSession().id) return false;
  const { target, state } = handle;
  const withdraw = kind === 'withdraw';
  const dialect = id(state.primary?.id);
  if (state.busy || !state.loaded || !state.available
      || (withdraw ? !state.mine : !dialect || !kinds.includes(kind))
      || state.mine?.kind === kind) return false;
  const { entryId, recordingId } = target;
  const scope = channel();
  pending.delete(handle);
  state.busy = true;
  try {
    const row = await request.post(path, {
      entry_id: entryId,
      recording_id: recordingId,
      ...(!withdraw && { dialect_id: dialect }),
      kind,
    }, true, {
      loading: false,
      redirectOnUnauthorized: true,
      authIntent: { action: 'attest_usage', context: { page: surface, entryId, recordingId } },
    });
    if (!currentSignal(handle)) return false;
    if (!matches(row, target) || (withdraw ? row.mine !== null
      : row.mine?.kind !== kind || id(row.mine?.dialect_id) !== dialect)) {
      throw new Error('没有收到这段录音的确认结果');
    }
    // The POST confirms this recording's personal feedback. A fresh batch
    // supplies counts even if another recording's write finished meanwhile.
    applyResult(state, { ...row, public_count: 0 }, true);
    refreshEntry(scope, target, handle);
    trackProductEvent(PRODUCT_EVENTS.EVIDENCE_SUBMIT, { surface, result: 'success' });
    return true;
  } catch (error) {
    if (!currentSignal(handle)) return false;
    // A lost response may have changed the group on the server as well.
    refreshEntry(scope, target);
    trackProductEvent(PRODUCT_EVENTS.EVIDENCE_SUBMIT, { surface, result: 'error' });
    throw error;
  } finally {
    state.busy = false;
    if (!handle.references && currentSignal(handle)) active.rows.delete(handle.key);
  }
}
