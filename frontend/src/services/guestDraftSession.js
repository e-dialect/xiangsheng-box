import { readAppSession } from './session';

const GUEST_SESSION_KEY = 'recording_drafts:guest_session:v2';
const LIFETIME = 24 * 60 * 60 * 1000;
export const GUEST_OWNER = /^guest:session_(\d{13})_[a-z0-9-]+$/u;

export function validGuestDraftSession(key, now = Date.now()) {
  if (typeof key !== 'string' || !key) return '';
  const created = Number(GUEST_OWNER.exec(`guest:${key}`)?.[1]);
  return created <= now && now - created < LIFETIME ? key : '';
}

export function activeGuestDraftSession(now = Date.now()) {
  return validGuestDraftSession(uni.getStorageSync(GUEST_SESSION_KEY), now);
}

export function endGuestDraftSession() {
  uni.removeStorageSync(GUEST_SESSION_KEY);
  uni.$emit?.('guest-visit-ended');
}

export function draftOwner() {
  const { id } = readAppSession();
  if (id) return `user:${id}`;
  const now = Date.now();
  const active = activeGuestDraftSession(now);
  if (active) return `guest:${active}`;
  const nonce = globalThis.crypto?.randomUUID?.() || Math.random().toString(36).slice(2);
  const next = `session_${now}_${nonce}`;
  uni.setStorageSync(GUEST_SESSION_KEY, next);
  return `guest:${next}`;
}
