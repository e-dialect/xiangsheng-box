import { beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('@/services/navigation', async (original) => ({
  ...await original(),
  goLogin: vi.fn(),
}));

const { goLogin } = await import('@/services/navigation');
const authGuard = await import('@/services/authGuard');

let storage;

function installUniMock(token = '') {
  storage = {};
  if (token) storage.token = token;
  global.uni = {
    getStorageSync: vi.fn((key) => storage[key] || ''),
    setStorageSync: vi.fn((key, value) => {
      storage[key] = value;
    }),
    removeStorageSync: vi.fn((key) => {
      delete storage[key];
    }),
    showToast: vi.fn(),
  };
}

describe('authGuard', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    installUniMock();
  });

  it('allows unprotected actions without login', () => {
    expect(authGuard.requireAuth('read_public_entry')).toBe(true);
    expect(goLogin).not.toHaveBeenCalled();
  });

  it('stores intercept intent and redirects protected anonymous actions', () => {
    expect(authGuard.requireAuth('record_recording', { page: 'test' })).toBe(false);

    expect(uni.showToast).toHaveBeenCalledWith(expect.objectContaining({
      title: '请先登录',
      icon: 'none',
    }));
    expect(goLogin).toHaveBeenCalledTimes(1);
    expect(authGuard.peekInterceptIntent()).toMatchObject({
      action: 'record_recording',
      context: { page: 'test' },
    });
  });

  it('allows protected actions when logged in', () => {
    installUniMock('token-value');

    expect(authGuard.requireAuth('record_recording')).toBe(true);
    expect(goLogin).not.toHaveBeenCalled();
  });

  it('makes private editor state available only to its owner and consumes it once', () => {
    const task = { action: 'dm', createdAt: Date.now(), context: { userId: 42, content: '私信正文' } };
    authGuard.stageResumedTask(task, 7);
    uni.setStorageSync('id', 9);
    uni.setStorageSync('token', 'another');
    expect(authGuard.takeResumedEditor('dm', { userId: 42 })).toBeNull();
    uni.setStorageSync('id', 7);
    expect(authGuard.takeResumedEditor('dm', { userId: 43 })).toBeNull();
    expect(authGuard.takeResumedEditor('dm', { userId: '42' })).toEqual(task.context);
    expect(authGuard.takeResumedEditor('dm', { userId: 42 })).toBeNull();
  });

  it('preserves independently cancelled drafts for different private recipients', () => {
    uni.setStorageSync('id', 7);
    uni.setStorageSync('token', 'member');
    for (const userId of [42, 45]) {
      authGuard.keepCancelledEditor({
        ownerId: '7', action: 'dm', createdAt: Date.now(), context: { userId, content: String(userId) },
      });
    }
    expect(authGuard.takeResumedEditor('dm', { userId: '' })).toBeNull();
    expect(authGuard.takeResumedEditor('dm', { userId: 42 }).content).toBe('42');
    expect(authGuard.takeResumedEditor('dm', { userId: 45 }).content).toBe('45');
  });

  it('clears expired intercept intents', () => {
    authGuard.saveInterceptIntent({
      action: 'record_recording',
      context: {},
      createdAt: Date.now() - (25 * 60 * 60 * 1000),
    });

    expect(authGuard.peekInterceptIntent()).toBeNull();
    expect(uni.removeStorageSync).toHaveBeenCalledWith('auth_intercept_intent');
  });
});
