import { ref } from 'vue';
import { notify } from './feedback';
import { activeGuestDraftSession, validGuestDraftSession } from './guestDraftSession';

const KEY = 'guest_visit_v1';
const PENDING = 'pending_guest_visit:';
const VERSION = 'visit-history-v1';
const API = '/visitor-sessions/';
const options = {
  visitor: false, auth: false, loading: false, timeout: 3500,
};
export const visitAvailable = ref(false);
export const transferSelected = ref(false);
let send;
let opening = null;
let attempted = false;
let generation = 0;
let selectedId = '';

function current() {
  const value = uni.getStorageSync(KEY);
  if (value?.version !== VERSION || !value.visitor_id || !value.proof
      || !(Date.parse(value.expires_at) > Date.now())) return null;
  return value;
}

export function selectTransfer(value) {
  selectedId = value ? current()?.visitor_id : '';
  transferSelected.value = Boolean(selectedId);
}

function clearVisit() {
  generation += 1;
  opening = null;
  attempted = false;
  selectTransfer(false);
  visitAvailable.value = false;
  uni.removeStorageSync(KEY);
  uni.removeStorageSync('visitor_id');
}

function close(visit) {
  if (send && visit) send(`${API}end/`, visit, options).catch(() => {});
}

export function finishGuestVisit() {
  const visit = current();
  clearVisit();
  close(visit);
}

export function ensureGuestVisit() {
  if (!send || uni.getStorageSync('token')) return null;
  if (current()) {
    visitAvailable.value = true;
    return null;
  }
  visitAvailable.value = false;
  selectTransfer(false);
  if (opening) return opening;
  if (attempted) return null;
  const epoch = generation;
  attempted = true;
  opening = send(API, {}, options).then((value) => {
    if (epoch !== generation || uni.getStorageSync('token') || current()) return;
    if (value?.version !== VERSION || !value.visitor_id || !value.proof
        || !(Date.parse(value.expires_at) > Date.now())) return;
    uni.setStorageSync(KEY, value);
    uni.setStorageSync('visitor_id', value.visitor_id);
    attempted = false;
    visitAvailable.value = true;
  }).catch(() => {
    // A visit tracking outage must never prevent reading or signing in.
  }).finally(() => { if (generation === epoch) opening = null; });
  return opening;
}

export function installGuestVisits(post) {
  send = post;
  if (!opening) attempted = false;
  uni.$on?.('guest-visit-ended', finishGuestVisit);
  return ensureGuestVisit();
}

export function verifiedVisitorHeaders() {
  if (!send || uni.getStorageSync('token')) return {};
  const visit = current();
  return visit ? { 'X-Visitor-ID': visit.visitor_id, 'X-Visitor-Proof': visit.proof } : {};
}

export function detachVisitForLogin(id) {
  if (!send) return;
  const visit = current();
  const transfer = id && !uni.getStorageSync('token') && visit && selectedId === visit.visitor_id;
  clearVisit();
  if (!transfer) { close(visit); return; }
  const scope = activeGuestDraftSession();
  try {
    uni.setStorageSync(PENDING + id, scope ? { visit, scope } : { visit });
  } catch {
    close(visit);
    notify({ title: '存储空间不足，未能带入足迹' });
  }
}

export function pendingVisit(id) {
  if (!id || !uni.getStorageSync('token') || String(id) !== String(uni.getStorageSync('id'))) {
    return null;
  }
  return uni.getStorageSync(PENDING + id) || null;
}

function carryHistory(id, scope) {
  if (!validGuestDraftSession(scope)) return;
  const guest = `entry_search_history:v2:guest:${scope}`;
  const account = `entry_search_history:v2:user:${id}`;
  try {
    const local = JSON.parse(uni.getStorageSync(guest) || '[]');
    const prior = JSON.parse(uni.getStorageSync(account) || '[]');
    if (!Array.isArray(local) || !local.length || !Array.isArray(prior)) return;
    const terms = [...new Set([...local, ...prior])].filter((term) => (
      typeof term === 'string' && term.length <= 120
    ));
    uni.setStorageSync(account, JSON.stringify(terms.slice(0, 10)));
    uni.removeStorageSync(guest);
  } catch { /* Preserve unreadable or quota-limited local history. */ }
}

export async function transferVisit(id) {
  if (!send) return false;
  const pending = pendingVisit(id);
  if (!pending) return false;
  const token = uni.getStorageSync('token');
  const active = () => uni.getStorageSync('token') === token
    && pendingVisit(id)?.visit?.visitor_id === pending.visit.visitor_id;
  try {
    const result = await send(`${API}claim/`, pending.visit, { ...options, auth: true });
    if (!active() || result?.status !== 'linked'
        || result.visitor_id !== pending.visit.visitor_id) return false;
    carryHistory(id, pending.scope);
    uni.removeStorageSync(PENDING + id);
    return true;
  } catch (error) {
    if (active() && [400, 404, 409, 410].includes(error?.statusCode)) {
      uni.removeStorageSync(PENDING + id);
    }
    return false;
  }
}

// Capture identity at the start. A delayed playback or exam callback must
// not be attributed to the next account on a shared device.
export function markActivity(kind) {
  if (!send) return () => {};
  const token = uni.getStorageSync('token');
  const id = current()?.visitor_id;
  let done = false;
  return () => {
    if (done || (!token && !id) || uni.getStorageSync('token') !== token
        || current()?.visitor_id !== id) return;
    done = true;
    send('/activity/', { kind }, { loading: false, timeout: 3000 }).catch(() => {});
  };
}
