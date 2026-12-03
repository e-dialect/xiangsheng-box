function readStorage(key) {
  if (typeof uni === 'undefined' || typeof uni.getStorageSync !== 'function') return '';
  return uni.getStorageSync(key);
}

export function hydrateAppSessionFromStorage(appState) {
  const state = appState || (typeof getApp === 'function' ? getApp()?.globalData : null);
  const storedId = readStorage('id');
  const id = readStorage('token') && storedId ? storedId : '';
  if (state) {
    const owners = [state.id, state.userInfo?.id].filter(Boolean);
    if (owners.some((owner) => String(owner) !== String(id))) {
      delete state.userInfo;
      delete state.contribution;
    }
    state.id = id || null;
  }
  return id;
}

export function resolveSessionUserId() {
  return hydrateAppSessionFromStorage();
}
