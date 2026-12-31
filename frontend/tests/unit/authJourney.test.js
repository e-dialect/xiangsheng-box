import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';

import { goLogin } from '@/services/navigation';
import { clearInterceptIntent, peekInterceptIntent, saveInterceptIntent } from '@/services/authGuard';
import {
  cancelLogin,
  openLoginFromMine,
  resolveAuthDestination,
} from '@/services/authJourney';

vi.mock('@/services/navigation', async (original) => ({
  ...await original(),
  goLogin: vi.fn(),
}));

vi.mock('@/services/authGuard', () => ({
  clearInterceptIntent: vi.fn(),
  peekInterceptIntent: vi.fn(() => null),
  saveInterceptIntent: vi.fn(),
}));

describe('auth journey', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    globalThis.uni = { reLaunch: vi.fn(), navigateBack: vi.fn() };
    globalThis.getCurrentPages = vi.fn(() => [{ route: 'pages/login/login' }]);
  });

  it('returns to the exact register reading with no editor fields in the URL', () => {
    const back = (extra) => resolveAuthDestination({
      action: 'resume_page',
      context: {
        section: 'register',
        writing: '开学',
        entryId: 12,
        reading: 22,
        editor: { reason: '私稿' },
        ...extra,
      },
    });
    expect(decodeURIComponent(back({}).url)).toBe('/pages/concepts/word?writing=开学&entry=12&reading=22');
    expect(back({ writing: '𠀀' }).kind).toBe('url');
    ['行?x', '', '行'.repeat(161)].forEach((writing) => {
      expect(back({ writing }).kind).toBe('fallback');
    });
    expect(back({ reading: '1&id=2' }).kind).toBe('fallback');
    expect(back({ entryId: 0 }).kind).toBe('fallback');
  });

  it('returns a signed-in reporter to the administrator draft for the same public object', () => {
    const destination = resolveAuthDestination({
      action: 'content_feedback',
      context: {
        object_type: 'recording', object_id: '52', id: 7, token: 'ignored',
      },
    });
    expect(destination.url).toBe('/pages/mails/send?id=-1&object_type=recording&object_id=52');
    expect(resolveAuthDestination({ action: 'content_feedback', context: { object_type: 'invalid' } }).kind)
      .toBe('fallback');
  });

  it('reopens only the requested mailbox or a valid mail id without leaking message contents', () => {
    const destination = (context) => resolveAuthDestination({
      action: 'resume_page',
      context: {
        ...context, title: '隐私', body: '正文', to: 12,
      },
    }).url;
    expect(destination({ section: 'mails', box: 'sent' })).toBe('/pages/mails/index?box=sent');
    expect(destination({ section: 'mails', box: 'inbox' })).toBe('/pages/mails/index');
    expect(destination({ section: 'mailDetail', mailId: 9 })).toBe('/pages/mails/details?id=9');
    expect(destination({ section: 'mailDetail', mailId: '9&other=1' })).toBe('/pages/mails/index');
    expect(destination({ section: 'heritageMine', tab: 'words' })).toBe('/pages/incentives/records?tab=words');
    expect(destination({ section: 'heritageMine', tab: 'other' })).toBe('/pages/incentives/records');
  });

  it('records voluntary mine login before opening the shared login page', () => {
    openLoginFromMine();

    expect(saveInterceptIntent).toHaveBeenCalledWith({
      action: 'open_mine',
      context: { page: 'mine' },
      voluntary: true,
    });
    expect(goLogin).toHaveBeenCalledTimes(1);
  });

  it('clears a cancelled intent and relaunches public search', () => {
    cancelLogin();

    expect(clearInterceptIntent).toHaveBeenCalledTimes(1);
    expect(uni.reLaunch).toHaveBeenCalledWith({ url: '/pages/search' });
  });

  it.each([
    ['bookmark_entry', { entryId: 42 }, '/pages/entries/details?id=42'],
    ['interact_recording', { recordingId: 42 }, '/pages/recordings/details?id=42'],
    ['record_recording', { page: 'main_navigation', contributionMode: 'peer' }, '/pages/recordings/index'],
    ['content_feedback', { object_type: 'collection', object_id: '42' }, '/pages/collections/details?id=42'],
    ['content_feedback', { object_type: 'kinship', object_id: '闽.莆仙' }, `/pages/collections/details?preset=kinship&dialect=${encodeURIComponent('闽.莆仙')}`],
  ])('restores a cold cancelled %s to the same-origin public object', (action, context, url) => {
    peekInterceptIntent.mockReturnValueOnce({ action, context });
    cancelLogin();

    expect(clearInterceptIntent).toHaveBeenCalledOnce();
    expect(uni.reLaunch).toHaveBeenCalledWith({ url });
    expect(uni.navigateBack).not.toHaveBeenCalled();
  });

  it.each([
    ['record_recording', { page: 'record' }],
    ['record_recording', { entryId: 'missing' }],
    ['bookmark_entry', { entryId: -1 }],
  ])('uses search when a saved %s has no valid public object', (action, context) => {
    peekInterceptIntent.mockReturnValueOnce({ action, context });
    cancelLogin();
    expect(uni.reLaunch).toHaveBeenCalledWith({ url: '/pages/search' });
  });

  it.each([
    'pages/index',
    'pages/entries/details',
    'pages/recordings/details',
    'pages/recordings/index',
    'pages/collections/details',
    'pages/users/me',
  ])(
    'returns to the existing guest page %s after clearing the action',
    (route) => {
      getCurrentPages.mockReturnValue([{ route }, { route: 'pages/login/login' }]);
      cancelLogin();

      expect(clearInterceptIntent).toHaveBeenCalledTimes(1);
      expect(uni.navigateBack).toHaveBeenCalledWith({ delta: 1 });
      expect(uni.reLaunch).not.toHaveBeenCalled();
    },
  );

  it.each([
    { route: 'pages/recordings/create' },
    { route: 'pages/collections/index', options: { mine: 'true' } },
  ])('falls back to public search from protected route $route', (page) => {
    getCurrentPages.mockReturnValue([
      page, { route: 'pages/login/login' },
    ]);
    cancelLogin();

    expect(clearInterceptIntent).toHaveBeenCalledTimes(1);
    expect(uni.reLaunch).toHaveBeenCalledWith({ url: '/pages/search' });
    expect(uni.navigateBack).not.toHaveBeenCalled();
  });

  it('returns a dm intent to the mail send page with the recipient', () => {
    expect(resolveAuthDestination({
      action: 'dm',
      context: { page: 'user_detail', userId: 9 },
    })).toEqual({
      kind: 'url',
      route: 'pages/mails/send',
      url: '/pages/mails/send?id=9',
    });
  });

  it('rejects a dm intent without a recipient', () => {
    expect(resolveAuthDestination({
      action: 'dm',
      context: { page: 'user_detail' },
    })).toEqual({ kind: 'fallback' });
  });

  it('returns a follow intent to the user without performing the follow', () => {
    expect(resolveAuthDestination({
      action: 'follow',
      context: { page: 'user_detail', userId: 12 },
    })).toEqual({
      kind: 'url',
      route: 'pages/users/details',
      url: '/pages/users/details?id=12',
    });
  });

  it('returns circle membership to its exact context', () => {
    expect(resolveAuthDestination({
      action: 'circle_join',
      context: { page: 'circle_detail', circleId: 6 },
    })).toEqual({
      kind: 'url',
      route: 'pages/circles/details',
      url: '/pages/circles/details?id=6',
    });
  });

  it('returns a guest to the original recording for an explicit usage confirmation', () => {
    expect(resolveAuthDestination({
      action: 'attest_usage',
      context: { page: 'listen', entryId: 27, recordingId: 13 },
    })).toEqual({
      kind: 'url',
      route: 'pages/recordings/details',
      url: '/pages/recordings/details?id=13',
    });
  });

  it('returns V2 recording and attestation intents to the Entry context', () => {
    expect(resolveAuthDestination({
      action: 'record_recording',
      context: { page: 'entry_detail', entryId: 27 },
    })).toEqual({
      kind: 'url',
      route: 'pages/recordings/create',
      url: '/pages/recordings/create?entry_id=27',
    });
    expect(resolveAuthDestination({
      action: 'attest_usage',
      context: { page: 'listen', entryId: 27 },
    })).toEqual({
      kind: 'url',
      route: 'pages/entries/details',
      url: '/pages/entries/details?id=27',
    });
  });
});

it('returns only to a valid suggestion target without carrying a private draft', () => {
  const route = (entryId) => resolveAuthDestination({
    action: 'suggest_entry', context: { entryId, source: '个人说明' },
  });
  expect(route(23).url).toBe('/pages/entries/details?id=23');
  expect(route('23&entry_id=4').url).toBeUndefined();
});
