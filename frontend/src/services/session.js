import { shallowRef } from 'vue';

const published = shallowRef({ id: '', user: null });

function readStorage(key) {
  try {
    return typeof uni !== 'undefined' ? uni.getStorageSync?.(key) : '';
  } catch {
    return '';
  }
}

function appGlobalData() {
  return typeof getApp === 'function' ? getApp()?.globalData : null;
}

function storedOwner() {
  const token = readStorage('token');
  const id = readStorage('id');
  if (!token || !id) return '';
  // H5 storage delivers account and bearer writes separately across tabs.
  // Use the JWT's owner only to suppress a mismatched pair. The API verifies the bearer.
  if (typeof window !== 'undefined' && typeof window.atob === 'function') {
    const parts = String(token).split('.');
    if (parts.length === 3) {
      try {
        const payload = JSON.parse(window.atob(parts[1].replace(/-/g, '+').replace(/_/g, '/')));
        if (String(payload.id) !== String(id)) return '';
      } catch {
        return '';
      }
    }
  }
  return id;
}

function currentSession(state) {
  const id = storedOwner();
  const profile = state?.userInfo;
  const user = id && profile?.id && String(profile.id) === String(id) ? profile : null;
  return { id, user };
}

export function readAppSession() {
  const cached = published.value;
  const current = currentSession(appGlobalData());
  return cached.id === current.id && cached.user === current.user ? cached : current;
}

// Keep credentials out of reactive page state. A replacement session can
// have the same account id, and H5 stores the two values independently.
export function captureSessionCheck() {
  const id = readStorage('id');
  const token = readStorage('token');
  return () => readStorage('id') === id && readStorage('token') === token;
}

export function hydrateAppSessionFromStorage(appState) {
  const state = appState || appGlobalData();
  const session = currentSession(state);
  const { id } = session;
  if (state) {
    const owners = [state.id, state.userInfo?.id].filter(Boolean);
    if (owners.some((owner) => String(owner) !== String(id))) {
      delete state.userInfo;
      delete state.contribution;
      session.user = null;
    }
    state.id = id || null;
  }
  const last = published.value;
  if (last.id !== id || last.user !== session.user) published.value = session;
  return id;
}

export function resolveSessionUserId() {
  return hydrateAppSessionFromStorage();
}
