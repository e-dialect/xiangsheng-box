import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';
import { computed } from 'vue';
import { notify } from '@/services/feedback';
import { isWechatMiniProgram } from '@/services/platform';
import { trackProductEvent } from '@/services/productAnalytics';
import {
  CAPABILITIES,
  compiledCapabilities,
  ensureCapability,
  getCapabilityStatus,
  stationActionEnabled,
  observeStationActions,
  refreshStationActions,
  refreshStationActionOnDenial,
  hydrateCapabilities,
  supportsReviewedWritingTypes,
  resetCapabilitiesForTests,
} from '@/services/capabilities';
import { request } from '@/utils/httpClient';
import manifest from '@/manifest.json';
import pages from '@/pages.json';

vi.mock('@/services/platform', () => ({
  isWechatMiniProgram: vi.fn(() => false),
}));

vi.mock('@/services/feedback', () => ({ notify: vi.fn() }));
vi.mock('@/services/productAnalytics', () => ({
  PRODUCT_EVENTS: { CAPABILITY_DEGRADED: 'capability_degraded' },
  trackProductEvent: vi.fn(() => Promise.resolve(true)),
}));
vi.mock('@/utils/httpClient', () => ({
  request: vi.fn(),
}));

describe('capability matrix', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    resetCapabilitiesForTests();
    isWechatMiniProgram.mockReturnValue(false);
    globalThis.uni = {
      getStorageSync: vi.fn(() => null),
      setStorageSync: vi.fn(),
    };
  });

  it('defines WeChat auth as a compiled target capability', () => {
    expect(compiledCapabilities()[CAPABILITIES.WECHAT_AUTH]).toBe(false);
    isWechatMiniProgram.mockReturnValue(true);
    expect(compiledCapabilities()[CAPABILITIES.WECHAT_AUTH]).toBe(true);
  });

  it('does not declare WeChat location or background location permissions', () => {
    expect(manifest['mp-weixin'].permission?.['scope.userLocation']).toBeUndefined();
    expect(manifest['mp-weixin'].requiredBackgroundModes).toEqual(['audio']);
    expect(pages.requiredBackgroundModes).toEqual(['audio']);
    expect(JSON.stringify(manifest['mp-weixin'])).not.toContain('location');
  });

  it('intersects compiled capabilities with remote switches', async () => {
    request.mockResolvedValue({
      capabilities: {
        recording: false,
        wechat_auth: true,
      },
    });

    await hydrateCapabilities();

    expect(getCapabilityStatus(CAPABILITIES.RECORDING)).toMatchObject({
      compiled: true,
      remotely_enabled: false,
      enabled: false,
      reason: 'disabled_remotely',
    });
    expect(getCapabilityStatus(CAPABILITIES.WECHAT_AUTH)).toMatchObject({
      compiled: false,
      remotely_enabled: true,
      enabled: false,
      reason: 'not_compiled',
    });
  });

  it('requires live, explicit site support for reviewed writing filters', async () => {
    const supported = computed(supportsReviewedWritingTypes);
    globalThis.uni.getStorageSync.mockReturnValue({
      saved_at: Date.now(), capabilities: { supports_reviewed_writing_types: true },
    });
    expect(supported.value).toBe(false);
    request.mockResolvedValueOnce({ supports_reviewed_writing_types: true });
    await hydrateCapabilities(7);
    expect(supported.value).toBe(false);
    for (const value of [undefined, false, 'true', 1, true]) {
      request.mockResolvedValueOnce({ supports_reviewed_writing_types: value });
      await hydrateCapabilities();
      expect(supported.value).toBe(value === true);
    }
    request.mockResolvedValueOnce({});
    await hydrateCapabilities(7);
    expect(supported.value).toBe(true);
    request.mockRejectedValueOnce(new Error('offline'));
    await hydrateCapabilities();
    expect(supported.value).toBe(false);
  });

  it('uses a fresh cached kill switch when the network is unavailable', async () => {
    globalThis.uni.getStorageSync.mockReturnValue({
      saved_at: Date.now(),
      capabilities: { curation_workbench: false },
    });
    request.mockRejectedValue(new Error('offline'));

    await hydrateCapabilities();

    expect(getCapabilityStatus(CAPABILITIES.CURATION_WORKBENCH)).toMatchObject({
      enabled: false,
      config_source: 'cache',
    });
  });

  it('explains degradation and records only capability and reason', async () => {
    request.mockResolvedValue({ capabilities: { recording: false } });
    await hydrateCapabilities();

    expect(ensureCapability(CAPABILITIES.RECORDING, 'record')).toBe(false);
    expect(notify).toHaveBeenCalledWith(expect.objectContaining({
      title: '这项功能正在维护，请稍后再试',
    }));
    expect(trackProductEvent).toHaveBeenCalledWith('capability_degraded', {
      surface: 'record',
      result: 'unavailable',
      metadata: { capability: 'recording', reason: 'disabled_remotely' },
    });
  });

  it('starts WeChat in read-only mode and only trusts explicit remote booleans for writing', async () => {
    isWechatMiniProgram.mockReturnValue(true);
    globalThis.uni.getStorageSync.mockReturnValue({
      saved_at: Date.now(),
      capabilities: { article_write: true },
      actions: { article_write: true, comment_write: true },
    });
    expect(stationActionEnabled('article_read')).toBe(true);
    expect(stationActionEnabled('comment_read')).toBe(true);
    expect(stationActionEnabled('article_write')).toBe(false);
    expect(stationActionEnabled('comment_write')).toBe(false);
    request.mockResolvedValueOnce({
      actions: { article_write: 'true', comment_write: 1 },
      capabilities: { article_write: true, comment_write: true },
    });
    await hydrateCapabilities();
    expect(stationActionEnabled('article_write')).toBe(false);
    expect(stationActionEnabled('comment_write')).toBe(false);
    request.mockResolvedValueOnce({
      actions: { article_write: true, article_read: false, comment_write: true },
    });
    await hydrateCapabilities();
    expect(stationActionEnabled('article_write')).toBe(false);
    expect(stationActionEnabled('comment_write')).toBe(true);
    expect(globalThis.uni.setStorageSync.mock.lastCall[1]).not.toHaveProperty('actions');
    request.mockRejectedValueOnce(new Error('offline'));
    await hydrateCapabilities();
    expect(stationActionEnabled('article_read')).toBe(false);
    expect(stationActionEnabled('comment_read')).toBe(true);
    expect(stationActionEnabled('comment_write')).toBe(false);
  });

  it('invalidates an exposed WeChat composer reactively when its last configuration expires', async () => {
    vi.useFakeTimers();
    try {
      isWechatMiniProgram.mockReturnValue(true);
      request.mockResolvedValue({ actions: { article_write: true, comment_write: true } });
      const canPublish = computed(() => stationActionEnabled('article_write'));
      await hydrateCapabilities();
      expect(canPublish.value).toBe(true);
      vi.advanceTimersByTime(60_000);
      expect(canPublish.value).toBe(false);
      expect(stationActionEnabled('article_read')).toBe(true);
    } finally {
      resetCapabilitiesForTests();
      vi.useRealTimers();
    }
  });

  it('uses effective target actions independently and refreshes observed regions only', async () => {
    isWechatMiniProgram.mockReturnValue(true);
    request.mockImplementation(async (_method, _path, { dialect_id: dialectId }) => ({
      actions: { comment_read: dialectId !== 9, comment_write: dialectId === 7 },
    }));
    const stopAllowed = observeStationActions('7');
    const stopClosed = observeStationActions(9);
    await Promise.all([hydrateCapabilities(), hydrateCapabilities(7), hydrateCapabilities(9)]);
    expect(stationActionEnabled('comment_write')).toBe(false);
    expect(stationActionEnabled('comment_write', 7)).toBe(true);
    expect(stationActionEnabled('comment_write', 8)).toBe(false);
    expect(stationActionEnabled('comment_read', 9)).toBe(false);
    stopClosed();
    request.mockClear();
    refreshStationActions({ activeOnly: true });
    await Promise.all([hydrateCapabilities(), hydrateCapabilities(7)]);
    expect(request.mock.calls.map((call) => call[2])).toEqual([{ dialect_id: 7 }, {}]);
    stopAllowed();
    request.mockClear();
    refreshStationActions({ activeOnly: true });
    expect(request).not.toHaveBeenCalled();
  });

  it('invalidates a denial immediately and ignores an older in-flight allow result', async () => {
    isWechatMiniProgram.mockReturnValue(true);
    request.mockResolvedValueOnce({ actions: { comment_write: true } });
    await hydrateCapabilities();
    let replyWithOldActions;
    request.mockReturnValueOnce(new Promise((resolve) => { replyWithOldActions = resolve; }));
    const older = hydrateCapabilities();
    await Promise.resolve();
    request.mockResolvedValueOnce({ actions: { comment_write: false } });
    const denied = refreshStationActionOnDenial(
      { statusCode: 403, message: '当前地区或客户端暂未开放该操作' },
      'comment_write',
    );
    expect(denied).toBe(true);
    expect(stationActionEnabled('comment_write')).toBe(false);
    await hydrateCapabilities();
    replyWithOldActions({ actions: { comment_write: true } });
    await older;
    expect(stationActionEnabled('comment_write')).toBe(false);
  });

  it('keeps legacy web writes available and still honors explicit read and write closures', async () => {
    request.mockResolvedValueOnce({ capabilities: {} });
    await hydrateCapabilities();
    expect(stationActionEnabled('article_write')).toBe(true);
    expect(stationActionEnabled('comment_write')).toBe(true);
    request.mockResolvedValueOnce({ actions: { article_write: false, comment_read: false } });
    await hydrateCapabilities();
    expect(stationActionEnabled('article_read')).toBe(true);
    expect(stationActionEnabled('article_write')).toBe(false);
    expect(stationActionEnabled('comment_write')).toBe(false);
  });
});
