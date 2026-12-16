import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';

import { toIndexPage } from '@/routers';
import { toLoginPage } from '@/routers/login';
import { clearInterceptIntent, peekInterceptIntent, stageResumedTask } from '@/services/authGuard';
import { toDialectOnboarding } from '@/services/dialectOnboarding';
import {
  afterLogin, getHinghwaLoginAvailability, getLoginStatus, hinghwaPasswordLogin,
  normalLogin, pendingLoginProfileKey, retryLoginProfile,
} from '@/services/login';
import { afterThemeLogin } from '@/services/themeApi';
import rawRequest from '@/utils/rawRequest';

vi.mock('@/routers', () => ({
  toIndexPage: vi.fn(),
}));

vi.mock('@/routers/login', () => ({
  toLoginPage: vi.fn(),
}));

vi.mock('@/services/authGuard', () => ({
  clearInterceptIntent: vi.fn(),
  currentEditorIntent: vi.fn(() => null),
  stageResumedTask: vi.fn(),
  peekInterceptIntent: vi.fn(() => null),
}));

vi.mock('@/services/dialectOnboarding', async (original) => ({
  ...await original(),
  toDialectOnboarding: vi.fn(),
}));

vi.mock('@/services/themeApi', () => ({
  afterThemeLogin: vi.fn(async () => ({ merge: null })),
  afterThemeLogout: vi.fn(),
}));

vi.mock('@/utils/rawRequest', () => ({
  default: {
    get: vi.fn(),
    post: vi.fn(),
    put: vi.fn(),
  },
}));

describe('post-login dialect branch', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    const storage = {};
    globalThis.uni = {
      getStorageSync: vi.fn((key) => storage[key]),
      setStorageSync: vi.fn((key, value) => {
        storage[key] = value;
      }),
      removeStorageSync: vi.fn((key) => { delete storage[key]; }),
      showToast: vi.fn(),
      redirectTo: vi.fn(),
    };
    globalThis.getCurrentPages = vi.fn(() => []);
    globalThis.getApp = vi.fn().mockReturnValue({ globalData: {} });
  });
  afterEach(() => vi.unstubAllEnvs());

  it('checks original account availability without auth and resumes a bookmark using the test session', async () => {
    vi.stubEnv('VITE_TEST_ACCOUNT_SNAPSHOT', '1');
    rawRequest.get.mockResolvedValueOnce({ enabled: true });
    await expect(getHinghwaLoginAvailability()).resolves.toBe(true);
    expect(rawRequest.get).toHaveBeenCalledWith('/login/hinghwa/availability', {}, expect.objectContaining({
      auth: false,
    }));

    rawRequest.post.mockResolvedValueOnce({ id: 7, token: 'test-token' });
    rawRequest.get.mockResolvedValueOnce({
      user: { id: 7, has_password: false, primary_dialect: { id: 3 } },
    });
    peekInterceptIntent.mockReturnValueOnce({ action: 'bookmark_entry', context: { entryId: 42 } });
    await hinghwaPasswordLogin('legacy', 'legacy-test-password');
    expect(rawRequest.post).toHaveBeenCalledWith('/login/hinghwa', {
      username: 'legacy', password: 'legacy-test-password',
    }, { auth: false, visitor: false });
    expect(uni.getStorageSync('token')).toBe('test-token');
    expect(uni.redirectTo).toHaveBeenCalledWith({ url: '/pages/entries/details?id=42' });
  });

  it('does not call the original account endpoints outside test builds', async () => {
    vi.stubEnv('VITE_TEST_ACCOUNT_SNAPSHOT', '0');
    await expect(getHinghwaLoginAvailability()).resolves.toBe(false);
    await expect(hinghwaPasswordLogin('legacy', 'legacy-test-password')).resolves.toBeNull();
    expect(rawRequest.get).not.toHaveBeenCalled();
    expect(rawRequest.post).not.toHaveBeenCalled();
  });

  it('does not replay an original account login or reveal upstream error content', async () => {
    vi.stubEnv('VITE_TEST_ACCOUNT_SNAPSHOT', '1');
    rawRequest.post.mockRejectedValueOnce({ statusCode: 401, message: 'private upstream message' });
    await expect(hinghwaPasswordLogin('legacy', 'wrong-test-password')).resolves.toBeNull();
    expect(rawRequest.post).toHaveBeenCalledTimes(1);
    expect(uni.showToast).toHaveBeenCalledWith({ title: '原用户名或密码错误', icon: 'none' });
    expect(uni.getStorageSync('token')).toBeUndefined();
  });

  it('sends a new user without a primary dialect to welcome onboarding', async () => {
    rawRequest.get.mockResolvedValue({
      user: { id: 7, has_password: true, primary_dialect: null },
      contribution: {},
    });

    await afterLogin({ id: 7, token: 'token' }, { isNew: true });

    expect(toDialectOnboarding).toHaveBeenCalledWith('new_user', true);
    expect(toIndexPage).not.toHaveBeenCalled();
  });

  it.each([
    ['bookmark_entry', { entryId: 42 }, '/pages/entries/details?id=42'],
    ['record_recording', { entryId: 42, draftId: 'draft-7' }, '/pages/recordings/create?entry_id=42'],
  ])('resumes %s for an original account with no primary dialect', async (action, context, url) => {
    peekInterceptIntent.mockReturnValueOnce({ action, context });
    rawRequest.get.mockResolvedValueOnce({
      user: {
        id: 7, has_password: false, original_account: true, primary_dialect: null,
      },
    });
    await afterLogin({ id: 7, token: 'test-token' });
    expect(stageResumedTask).toHaveBeenCalledWith({ action, context }, 7);
    expect(uni.redirectTo).toHaveBeenCalledWith({ url });
    expect(toDialectOnboarding).not.toHaveBeenCalled();
  });

  it('recovers the bookmarked entry on an existing account after a cold bridge return', async () => {
    globalThis.getCurrentPages.mockReturnValue([{ route: 'pages/login/login' }]);
    peekInterceptIntent.mockReturnValueOnce({ action: 'bookmark_entry', context: { entryId: 42 } });
    rawRequest.get.mockResolvedValue({
      user: { id: 7, has_password: true, primary_dialect: { id: 3 } },
      contribution: {},
    });

    await afterLogin({ id: 7, token: 'token' });

    expect(uni.redirectTo).toHaveBeenCalledWith({ url: '/pages/entries/details?id=42' });
    expect(toIndexPage).not.toHaveBeenCalled();
  });

  it('retains an authenticated session and retries the original task after profile loading fails', async () => {
    rawRequest.get.mockRejectedValueOnce(new Error('offline'));
    const onProfileRetry = vi.fn();
    await afterLogin({ id: 7, token: 'token' }, { onProfileRetry });
    expect(uni.getStorageSync('id')).toBe(7);
    const key = pendingLoginProfileKey();
    expect(onProfileRetry).toHaveBeenCalledWith(key);
    expect(uni.redirectTo).toHaveBeenCalledWith({ url: `/pages/login/login?profile_retry=${key}` });
    rawRequest.get.mockResolvedValueOnce({
      user: { id: 7, has_password: true, primary_dialect: { id: 3 } },
    });
    peekInterceptIntent.mockReturnValueOnce({ action: 'bookmark_entry', context: { entryId: 42 } });
    await expect(retryLoginProfile()).resolves.toBe(true);
    expect(uni.redirectTo).toHaveBeenLastCalledWith({ url: '/pages/entries/details?id=42' });
  });

  it('clears the previous owner immediately even if the new account profile is unavailable', async () => {
    const state = getApp().globalData;
    Object.assign(state, { id: 9, userInfo: { id: 9, email: 'previous@example.invalid' }, contribution: { private: true } });
    uni.setStorageSync('id', 9);
    uni.setStorageSync('token', 'old');
    rawRequest.get.mockRejectedValueOnce(new Error('network'));
    const login = afterLogin({ id: 7, token: 'new' });
    expect(state).toEqual({ id: 7 });
    await login;
    expect(state).toEqual({ id: 7 });
    rawRequest.get.mockResolvedValueOnce({
      user: { id: 7, has_password: false, primary_dialect: { id: 3 } },
    });
    await expect(retryLoginProfile()).resolves.toBe(true);
    expect(state.userInfo.has_password).toBe(false);
  });

  it('cannot restart a cancelled profile after a late theme response', async () => {
    let releaseTheme;
    afterThemeLogin.mockImplementationOnce(() => new Promise((resolve) => {
      releaseTheme = resolve;
    }));
    const onProfilePending = vi.fn();
    const login = afterLogin({ id: 7, token: 'new' }, { onProfilePending });
    const key = pendingLoginProfileKey();
    expect(key).toBeTruthy();
    expect(onProfilePending).toHaveBeenCalledWith(key);
    uni.removeStorageSync('auth_pending_profile');
    uni.removeStorageSync('token');
    uni.removeStorageSync('id');
    releaseTheme();
    await login;
    expect(rawRequest.get).not.toHaveBeenCalled();
    expect(uni.redirectTo).not.toHaveBeenCalled();
    expect(pendingLoginProfileKey()).toBe('');
  });

  it('ignores a stale public response for an earlier login to the same account', async () => {
    let releaseProfile;
    rawRequest.get.mockImplementationOnce(() => new Promise((resolve) => {
      releaseProfile = resolve;
    }));
    const first = afterLogin({ id: 7, token: 'same-token' });
    const firstKey = pendingLoginProfileKey();
    await vi.waitFor(() => expect(rawRequest.get).toHaveBeenCalledOnce());
    rawRequest.get.mockRejectedValueOnce(new Error('offline'));
    await afterLogin({ id: 7, token: 'same-token' });
    const secondKey = pendingLoginProfileKey();
    expect(secondKey).not.toBe(firstKey);
    releaseProfile({ user: { id: 7, nickname: 'public' } });
    await first;
    expect(pendingLoginProfileKey()).toBe(secondKey);
    expect(uni.getStorageSync('token')).toBe('same-token');
    expect(toLoginPage).not.toHaveBeenCalled();
    expect(uni.redirectTo).toHaveBeenCalledTimes(1);
  });

  it('keeps the interrupted task and requests authentication when the profile is public', async () => {
    uni.setStorageSync('token', 'expired');
    uni.setStorageSync('id', 7);
    uni.setStorageSync('auth_pending_profile', { id: '7' });
    rawRequest.get.mockResolvedValueOnce({ user: { id: 7, nickname: 'public', primary_dialect: { id: 3 } } });
    await expect(retryLoginProfile()).resolves.toBe(false);
    expect(uni.getStorageSync('token')).toBeUndefined();
    expect(uni.getStorageSync('auth_pending_profile')).toBeUndefined();
    expect(getApp().globalData.userInfo).toBeUndefined();
    expect(stageResumedTask).not.toHaveBeenCalled();
    expect(clearInterceptIntent).not.toHaveBeenCalled();
    expect(toLoginPage).toHaveBeenCalled();
  });

  it('ignores a password response after the user cancelled the form', async () => {
    rawRequest.post.mockResolvedValueOnce({ id: 7, token: 'stale' });
    await normalLogin('member', 'password', { isCurrent: () => false });
    expect(uni.getStorageSync('token')).toBeUndefined();
  });

  it('leaves a cold-start pending profile to its owning login page', async () => {
    uni.setStorageSync('token', 'token');
    uni.setStorageSync('id', 7);
    uni.setStorageSync('auth_pending_profile', { id: '7', key: 'recover-this-page', isNew: true });
    await expect(getLoginStatus()).resolves.toBe(false);
    expect(rawRequest.put).not.toHaveBeenCalled();
    expect(rawRequest.get).not.toHaveBeenCalled();
    expect(pendingLoginProfileKey()).toBe('recover-this-page');
    expect(toDialectOnboarding).not.toHaveBeenCalled();
  });

  it.each(['success', 'expired'])('discards an old refresh %s between separate account writes', async (outcome) => {
    uni.setStorageSync('id', 7);
    uni.setStorageSync('token', 'old');
    let finish;
    rawRequest.put.mockReturnValueOnce(new Promise((resolve, reject) => {
      finish = () => {
        if (outcome === 'success') resolve({ id: 7, token: 'renewed' });
        else reject(Object.assign(new Error('expired'), { statusCode: 401 }));
      };
    }));
    const oldRefresh = getLoginStatus();
    uni.setStorageSync('id', 12);
    finish();
    await expect(oldRefresh).resolves.toBe(false);
    expect(uni.getStorageSync('id')).toBe(12);
    expect(uni.getStorageSync('token')).toBe('old');
  });

  it('keeps the newer session when an old refresh is rejected', async () => {
    uni.setStorageSync('id', 7);
    uni.setStorageSync('token', 'old');
    let rejectRequest;
    rawRequest.put.mockImplementationOnce(() => new Promise((_, reject) => {
      rejectRequest = reject;
    }));
    const oldRefresh = getLoginStatus();
    uni.setStorageSync('id', 12);
    uni.setStorageSync('token', 'new');
    rejectRequest({ statusCode: 401 });
    await expect(oldRefresh).resolves.toBe(false);
    expect(uni.getStorageSync('id')).toBe(12);
    expect(uni.getStorageSync('token')).toBe('new');
  });

  it('sends a ready existing user to the normal destination', async () => {
    rawRequest.get.mockResolvedValue({
      user: { id: 7, has_password: true, primary_dialect: { id: 3 } },
      contribution: {},
    });

    await afterLogin({ id: 7, token: 'token' });

    expect(toDialectOnboarding).not.toHaveBeenCalled();
    expect(toIndexPage).toHaveBeenCalledWith(true);
  });
});
