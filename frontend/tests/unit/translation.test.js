import { describe, expect, it, vi } from 'vitest';
import request from '@/utils/request';
import { upload } from '@/utils/httpClient';
import {
  lookupTranslation, recognizeTranslation, translationCapabilities,
} from '@/services/translation';

vi.mock('@/utils/request', () => ({ default: { get: vi.fn(), post: vi.fn() } }));
vi.mock('@/utils/httpClient', () => ({ upload: vi.fn() }));

const context = { loading: false, redirectOnUnauthorized: false };

describe('legacy translation adapter', () => {
  it('reads station capabilities and sends normalized text for a lookup', () => {
    translationCapabilities();
    lookupTranslation(' 你好 ');
    expect(request.get).toHaveBeenCalledWith('/heritage/translate/', {}, true, context);
    expect(request.post).toHaveBeenCalledWith('/heritage/translate/', { text: '你好' }, true, context);
  });

  it('keeps audio local when the capability or user session is absent', async () => {
    vi.stubGlobal('uni', { getStorageSync: vi.fn(() => '') });
    try {
      await expect(recognizeTranslation({ path: 'blob:local' }, 'puxian', { voice: { puxian: 'unavailable' } }))
        .rejects.toThrow('本站暂未启用');
      await expect(recognizeTranslation({ path: 'blob:local' }, 'puxian', { voice: { puxian: 'available' } }))
        .rejects.toThrow('请登录');
      expect(upload).not.toHaveBeenCalled();
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it('sends audio only to the allowed local API mode when explicitly invoked', async () => {
    vi.stubGlobal('uni', { getStorageSync: vi.fn(() => 'fixture-token') });
    upload.mockResolvedValueOnce({
      text: '你好', transcribed: true, status: 'no_match', segments: [],
    });
    try {
      await recognizeTranslation({ path: 'blob:local' }, 'mandarin', { voice: { mandarin: 'available' } });
      expect(upload).toHaveBeenCalledWith('blob:local', {
        ...context, silent: true, url: '/heritage/translate/?mode=mandarin',
      });
    } finally {
      vi.unstubAllGlobals();
    }
  });
});
