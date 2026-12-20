import { request } from '@/utils/httpClient';
import { isLoggedIn, requireAuth } from '@/services/authGuard';

export const heritage = (path, data = {}, method = 'GET', authIntent = undefined) => request(
  method,
  `/heritage/${path}/`,
  data,
  { loading: false, redirectOnUnauthorized: Boolean(authIntent), authIntent },
);

export const signedIn = (section, entryId) => isLoggedIn() || requireAuth('resume_page', { section, entryId });

export function heritageDraftOwner() {
  return isLoggedIn() ? String(uni.getStorageSync('id') || '') : '';
}

// This is a retry key within the signed-in account, never an authorization token.
export function orderKey() {
  return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, (letter) => {
    const n = Math.floor(Math.random() * 16);
    return (letter === 'x' ? n : 8 + (n % 4)).toString(16);
  });
}
