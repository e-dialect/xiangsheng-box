import {
  afterEach, beforeEach, expect, it, vi,
} from 'vitest';
import {
  detachVisitForLogin, ensureGuestVisit, finishGuestVisit, installGuestVisits, pendingVisit,
  selectTransfer, transferVisit, verifiedVisitorHeaders, visitAvailable, transferSelected,
} from '@/services/guestVisit';

import { notify } from '@/services/feedback';

vi.mock('@/services/feedback', () => ({ notify: vi.fn() }));

let storage;
let send;
const visit = {
  visitor_id: 'test-guest',
  version: 'visit-history-v1',
  proof: 'private-test-value',
  expires_at: new Date(Date.now() + 86400000).toISOString(),
};
const login = (id) => {
  detachVisitForLogin(id);
  storage.set('token', `synthetic-${id}`);
  storage.set('id', id);
};

beforeEach(() => {
  storage = new Map();
  vi.stubGlobal('uni', {
    getStorageSync: (key) => storage.get(key) || '',
    setStorageSync: (key, value) => storage.set(key, value),
    removeStorageSync: (key) => storage.delete(key),
  });
  send = vi.fn(async (path) => (path === '/visitor-sessions/' ? visit
    : { visitor_id: visit.visitor_id, status: 'linked' }));
});

afterEach(() => {
  vi.useRealTimers();
  finishGuestVisit();
  vi.unstubAllGlobals();
});

it('shares one server-issued id between startup requests, never on authenticated calls', async () => {
  await Promise.all([installGuestVisits(send), ensureGuestVisit(), ensureGuestVisit()]);
  expect(send).toHaveBeenCalledOnce();
  expect(verifiedVisitorHeaders()).toEqual({
    'X-Visitor-ID': visit.visitor_id, 'X-Visitor-Proof': visit.proof,
  });
  await ensureGuestVisit();
  expect(send).toHaveBeenCalledOnce();
  login(7);
  expect(verifiedVisitorHeaders()).toEqual({});
  expect(pendingVisit(7)).toBeNull();
  expect(await transferVisit(7)).toBe(false);
  expect(send.mock.calls.map(([url]) => url)).toEqual(['/visitor-sessions/', '/visitor-sessions/end/']);
});

it('links only the chosen account, carries local search terms without uploading them and isolates drafts', async () => {
  const key = `session_${Date.now() - 60000}_same`;
  const source = `entry_search_history:v2:guest:${key}`;
  const target = 'entry_search_history:v2:user:7';
  storage.set('recording_drafts:guest_session:v2', key);
  storage.set(source, '["我的查词","重复"]');
  storage.set(target, '["重复","原记录"]');
  storage.set(`recording_drafts:v2:guest:${key}`, 'private voice');
  await installGuestVisits(send);
  selectTransfer(true);
  login(7);
  expect(await transferVisit(8)).toBe(false);
  expect(await transferVisit(7)).toBe(true);
  expect(await transferVisit(7)).toBe(false);
  expect(JSON.parse(storage.get(target))).toEqual(['我的查词', '重复', '原记录']);
  expect(JSON.stringify(send.mock.calls)).not.toMatch(/我的查词|private voice/);
  expect(storage.has('recording_drafts:v2:user:7')).toBe(false);
});

it('retries network failure for the original account only and discards conflicts', async () => {
  await installGuestVisits(send);
  selectTransfer(true);
  login(7);
  send.mockRejectedValueOnce(new Error('offline'));
  expect(await transferVisit(7)).toBe(false);
  expect(pendingVisit(7)).toBeTruthy();
  storage.set('id', 9);
  expect(await transferVisit(7)).toBe(false);
  expect(await transferVisit(9)).toBe(false);
  storage.set('id', 7);
  send.mockRejectedValueOnce({ statusCode: 409 });
  expect(await transferVisit(7)).toBe(false);
  expect(pendingVisit(7)).toBeNull();
});

it('drops delayed bootstrap after explicit handover', async () => {
  let issue;
  send.mockImplementationOnce(() => new Promise((resolve) => { issue = resolve; }));
  const open = installGuestVisits(send);
  finishGuestVisit();
  issue(visit);
  await open;
  expect(verifiedVisitorHeaders()).toEqual({});
});

it('does not apply the old checkbox to a replacement credential in another tab', async () => {
  await installGuestVisits(send);
  selectTransfer(true);
  storage.set('guest_visit_v1', { ...visit, visitor_id: 'other-visitor' });
  login(7);
  expect(await transferVisit(7)).toBe(false);
});

it('does not retry failed or non-matching bootstrap until the visit is ended', async () => {
  send.mockRejectedValueOnce(new Error('offline'));
  await installGuestVisits(send);
  expect(send).toHaveBeenCalledTimes(1);
  expect(ensureGuestVisit()).toBeNull();
  expect(ensureGuestVisit()).toBeNull();
  expect(send).toHaveBeenCalledTimes(1);

  finishGuestVisit();
  send.mockResolvedValueOnce({ ok: true });
  await ensureGuestVisit();
  expect(send).toHaveBeenCalledTimes(2);
  expect(ensureGuestVisit()).toBeNull();
  expect(send).toHaveBeenCalledTimes(2);

  finishGuestVisit();
  await ensureGuestVisit();
  expect(send).toHaveBeenCalledTimes(3);
  expect(verifiedVisitorHeaders()).toEqual({
    'X-Visitor-ID': visit.visitor_id, 'X-Visitor-Proof': visit.proof,
  });
});

it('renews an expired visit once without inheriting a transfer choice', async () => {
  await installGuestVisits(send);
  selectTransfer(true);
  storage.set('guest_visit_v1', { ...visit, expires_at: new Date(0).toISOString() });
  send.mockResolvedValueOnce({ ...visit, visitor_id: 'new' });
  const renewal = ensureGuestVisit();
  expect(visitAvailable.value).toBe(false);
  expect(transferSelected.value).toBe(false);
  expect(ensureGuestVisit()).toBe(renewal);
  await renewal;
  expect(send).toHaveBeenCalledTimes(2);
  expect(verifiedVisitorHeaders()['X-Visitor-ID']).toBe('new');
});

it('closes the visit and uses shared feedback when pending storage is full', async () => {
  await installGuestVisits(send);
  selectTransfer(true);
  vi.spyOn(uni, 'setStorageSync').mockImplementationOnce(() => { throw new Error('quota'); });
  login(7);
  expect(pendingVisit(7)).toBeNull();
  expect(send).toHaveBeenCalledWith('/visitor-sessions/end/', visit, expect.any(Object));
  expect(notify).toHaveBeenCalledWith({ title: '存储空间不足，未能带入足迹' });
});

it('stages and migrates local search history only when the guest session is currently active within 24 hours', async () => {
  const now = 1_800_000_000_000;
  const lifetime = 24 * 60 * 60 * 1000;
  vi.useFakeTimers();
  vi.setSystemTime(now);
  const freshVisit = {
    ...visit,
    expires_at: new Date(now + 86400000).toISOString(),
  };
  send = vi.fn(async (path) => (path === '/visitor-sessions/' ? freshVisit
    : { visitor_id: freshVisit.visitor_id, status: 'linked' }));

  const assertInvalidScopeSkipped = async (label, scope) => {
    storage.clear();
    if (scope) {
      storage.set('recording_drafts:guest_session:v2', scope);
      storage.set(`entry_search_history:v2:guest:${scope}`, JSON.stringify([`过期词-${label}`]));
    }
    storage.set('entry_search_history:v2:user:7', '["既有记录"]');
    await installGuestVisits(send);
    selectTransfer(true);
    login(7);
    expect(pendingVisit(7)).toEqual({ visit: freshVisit });
    expect(await transferVisit(7)).toBe(true);
    expect(JSON.parse(storage.get('entry_search_history:v2:user:7'))).toEqual(['既有记录']);
    if (scope) {
      expect(storage.has(`entry_search_history:v2:guest:${scope}`)).toBe(true);
    }
    finishGuestVisit();
  };

  await assertInvalidScopeSkipped('missing', '');
  await assertInvalidScopeSkipped('exact-24h', `session_${now - lifetime}_exact`);
  await assertInvalidScopeSkipped('future', `session_${now + 1}_future`);

  storage.clear();
  const validScope = `session_${now - lifetime + 1}_valid`;
  storage.set('recording_drafts:guest_session:v2', validScope);
  storage.set(`entry_search_history:v2:guest:${validScope}`, '["有效新词"]');
  storage.set('entry_search_history:v2:user:7', '["既有记录"]');
  await installGuestVisits(send);
  selectTransfer(true);
  login(7);
  expect(pendingVisit(7)).toEqual({ visit: freshVisit, scope: validScope });
  expect(await transferVisit(7)).toBe(true);
  expect(JSON.parse(storage.get('entry_search_history:v2:user:7'))).toEqual(['有效新词', '既有记录']);
  expect(storage.has(`entry_search_history:v2:guest:${validScope}`)).toBe(false);
});
