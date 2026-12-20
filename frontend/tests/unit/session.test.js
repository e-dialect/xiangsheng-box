import { computed, nextTick, watch } from 'vue';
import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';
import {
  hydrateAppSessionFromStorage,
  readAppSession,
  resolveSessionUserId,
} from '@/services/session';

describe('session hydration', () => {
  let app;

  beforeEach(() => {
    app = { globalData: { id: null } };
    globalThis.uni = {
      getStorageSync: vi.fn(() => ''),
    };
    globalThis.getApp = vi.fn(() => app);
  });

  it('uses a stored token and id when App.globalData has not hydrated yet', () => {
    uni.getStorageSync.mockImplementation((key) => {
      if (key === 'token') return 'token';
      if (key === 'id') return 7;
      return '';
    });

    expect(resolveSessionUserId()).toBe(7);
    expect(app.globalData.id).toBe(7);
  });

  it.each(['id', 'token'])('waits for both account writes when %s changes first', (firstKey) => {
    const bearer = (id) => `jwt.${window.btoa(JSON.stringify({ id }))}.signature`;
    const saved = { token: bearer(7), id: 7 };
    const next = { token: bearer(8), id: 8 };
    uni.getStorageSync.mockImplementation((key) => saved[key]);
    app.globalData = { id: 7, userInfo: { id: 7 }, contribution: { total: 3 } };
    expect(readAppSession().id).toBe(7);
    saved[firstKey] = next[firstKey];
    expect(hydrateAppSessionFromStorage()).toBe('');
    expect(app.globalData).toEqual({ id: null });
    Object.assign(saved, next);
    expect(hydrateAppSessionFromStorage()).toBe(8);
    expect(readAppSession()).toEqual({ id: 8, user: null });
  });

  it('does not treat a stored id without a token as a session', () => {
    uni.getStorageSync.mockImplementation((key) => (key === 'id' ? 7 : ''));
    expect(resolveSessionUserId()).toBe('');
    expect(getApp().globalData.id).toBe(null);
  });

  it('hydrates App.globalData from storage on launch', () => {
    uni.getStorageSync.mockImplementation((key) => {
      if (key === 'token') return 'token';
      if (key === 'id') return 7;
      return '';
    });
    const launchApp = { globalData: { id: null } };
    globalThis.getApp = vi.fn(() => launchApp);
    hydrateAppSessionFromStorage();
    expect(launchApp.globalData.id).toBe(7);
  });

  it('drops old private fields when another tab changes or clears its session', () => {
    app.globalData = {
      id: 7,
      userInfo: { id: 7, wechat: true },
      contribution: { recordings_total: 3 },
    };
    const storage = { token: 'other', id: 12 };
    uni.getStorageSync.mockImplementation((key) => storage[key]);
    expect(resolveSessionUserId()).toBe(12);
    expect(app.globalData).toEqual({ id: 12 });
    app.globalData.userInfo = { id: 12 };
    delete storage.token;
    hydrateAppSessionFromStorage();
    expect(app.globalData).toEqual({ id: null });
  });

  it('publishes late authenticated profiles and clears the previous user on a live account switch', async () => {
    const storage = { token: 'first', id: 7 };
    uni.getStorageSync.mockImplementation((key) => storage[key]);
    hydrateAppSessionFromStorage();
    const activeProfile = computed(() => readAppSession());
    expect(activeProfile.value).toEqual({ id: 7, user: null });
    const changed = vi.fn();
    const stop = watch(activeProfile, changed);

    app.globalData.userInfo = { id: 7, primary_dialect: { id: 14 } };
    hydrateAppSessionFromStorage();
    await nextTick();
    expect(activeProfile.value.user.primary_dialect.id).toBe(14);

    Object.assign(storage, { token: 'second', id: 8 });
    hydrateAppSessionFromStorage();
    await nextTick();
    expect(activeProfile.value).toEqual({ id: 8, user: null });
    expect(changed).toHaveBeenCalledTimes(2);
    stop();
  });
});
