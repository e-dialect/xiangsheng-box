import { CAPABILITIES, isCapabilityEnabled } from '@/services/capabilities';
import { shallowReactive } from 'vue';
import request from '@/utils/request';
import { formatDialectLabel } from '@/utils/dialectDisplay';
import { membershipSession } from './circleMembership';
import { readAppSession } from './session';
import { signalOwner } from './usageSignals';

const eventName = 'usage-signal-change';
const same = 'same_word_and_sound';
const personal = new Map([
  [same, '你也这么说'],
  ['same_word_diff_sound', '你反馈了不同读音'],
  ['different_word', '你用别的词'],
]);

function positiveId(value) {
  if (!['string', 'number'].includes(typeof value) || !/^[1-9]\d*$/u.test(value)) return 0;
  return Number.isSafeInteger(Number(value)) ? Number(value) : 0;
}

function noteData(row, primary) {
  if (!row) return null;
  const mine = new Set();
  if (primary && Array.isArray(row.mine)) {
    row.mine.forEach((vote) => {
      if (positiveId(vote?.dialect_id) !== primary || !positiveId(vote.recording_id)) return;
      if (personal.has(vote.kind)) mine.add(personal.get(vote.kind));
    });
  }
  // The server publishes an entry's regional status after deduplicating people
  // across recordings. Recording counts cannot be added to obtain that status.
  const regions = new Map();
  if (Array.isArray(row.regions)) {
    row.regions.forEach((region) => {
      const id = positiveId(region?.dialect?.id);
      if (!id || ![same, 'coexist'].includes(region.status)) return;
      // Never describe a region with coexisting readings as unanimous.
      if (!regions.has(id) || region.status === 'coexist') regions.set(id, region);
    });
  }
  const requests = new Map();
  if (Array.isArray(row.requests)) {
    row.requests.forEach((item) => {
      const id = positiveId(item?.dialect?.id);
      if (id && ['audio', 'subregions'].includes(item.kind) && item.dialect.name?.trim?.()) {
        requests.set(id, { kind: item.kind, dialect: { id, name: item.dialect.name } });
      }
    });
  }
  return {
    ...(requests.size ? { requests: [...requests.values()] } : {}),
    personal: mine.size > 1 ? '你已反馈过' : [...mine][0],
    regions: [...regions.values()],
  };
}

// Resolve the public name while rendering so a browsing scope change can
// shorten the labels without issuing another request or changing the search.
export function usageNoteText(note) {
  if (!note) return '';
  const describe = (status, message) => {
    const names = note.regions.filter((row) => row.status === status)
      .map((row) => formatDialectLabel(row.dialect))
      .filter(Boolean);
    if (!names.length) return '';
    return `${names[0]}${names.length > 1 ? `等 ${names.length} 处` : ''}${message}`;
  };
  return [note.personal, describe(same, '乡亲同读'), describe('coexist', '有并存读法')]
    .filter(Boolean).join(' · ');
}

let active;

function channel() {
  const owner = signalOwner();
  let account;
  try {
    account = membershipSession();
  } catch {
    // Storage can be unavailable. In that case only request public labels.
    account = null;
  }
  if (active?.owner === owner && active.account === account) return active;
  if (active) {
    active.rows.forEach(({ state }) => { Object.assign(state, { note: null }); });
    active.detach?.();
  }
  const { id, user } = readAppSession();
  const viewer = account && positiveId(id);
  active = {
    owner,
    account,
    viewer,
    primary: viewer && positiveId(user?.primary_dialect?.id),
    rows: new Map(),
    queue: new Set(),
  };
  return active;
}

async function readBatch(scope, batch) {
  const keys = batch.map(({ handle }) => handle.id);
  try {
    const response = await request.get('/usage-signals/', { entry_ids: keys.join(',') }, true, {
      auth: Boolean(scope.viewer), loading: false,
    });
    if (scope !== active || scope !== channel() || !Array.isArray(response?.results)) return;
    const results = new Map();
    response.results.forEach((row) => {
      const id = positiveId(row?.entry_id);
      if (id) results.set(id, results.has(id) ? null : row);
    });
    batch.forEach(({ handle, revision }) => {
      if (handle.revision !== revision || scope.rows.get(handle.id) !== handle) return;
      const { state } = handle;
      state.note = noteData(results.get(handle.id), scope.primary);
    });
  } catch {
    // A missing or unavailable optional note never affects the primary result.
  } finally {
    batch.forEach(({ handle, revision }) => {
      if (handle.revision === revision) Object.assign(handle, { loading: false });
    });
  }
}

function flush(scope) {
  if (!scope.queue.size || scope !== active || scope !== channel()) return;
  const batch = [...scope.queue].map((handle) => ({ handle, revision: handle.revision }));
  scope.queue.clear();
  while (batch.length) readBatch(scope, batch.splice(0, 50));
}

function enqueue(scope, handle) {
  if (scope.queue.has(handle)) return;
  const { state } = handle;
  state.note = null;
  Object.assign(handle, { loading: true, revision: handle.revision + 1 });
  if (!scope.queue.size) Promise.resolve().then(() => flush(scope));
  scope.queue.add(handle);
}

function refresh(change) {
  const scope = channel();
  const handle = scope.rows.get(positiveId(change?.entryId));
  if (handle) enqueue(scope, handle);
}

// One event subscription and one shared row per visible entry, including
// simultaneous search and detail panes. Never persist a viewer's feedback.
export function observeUsageNote(entryId) {
  const id = positiveId(entryId);
  if (!id) return null;
  const scope = channel();
  if (!scope.rows.size && typeof uni !== 'undefined' && uni.$on) {
    uni.$on(eventName, refresh);
    scope.detach = () => uni.$off?.(eventName, refresh);
  }
  let handle = scope.rows.get(id);
  if (!handle) {
    handle = {
      id, revision: 0, references: 0, state: shallowReactive({ note: null }),
    };
    scope.rows.set(id, handle);
  }
  handle.references += 1;
  if (!handle.loading) enqueue(scope, handle);
  return handle;
}

export function releaseUsageNote(handle) {
  if (!handle || active?.rows.get(handle.id) !== handle) return;
  Object.assign(handle, { references: handle.references - 1 });
  if (handle.references) return;
  active.rows.delete(handle.id);
  active.queue.delete(handle);
  if (!active.rows.size) {
    active.detach?.();
    active = null;
  }
}

export async function checkSignalsAccess() {
  if (!isCapabilityEnabled(CAPABILITIES.CURATION_WORKBENCH)) return false;
  try {
    const response = await request.get('/curation/usage-signals/', { access_only: 1 }, true, {
      visitor: false, loading: false,
    });
    return response?.allowed === true;
  } catch {
    return false;
  }
}
