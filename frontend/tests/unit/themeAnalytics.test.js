import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';
import { isLoggedIn } from '@/services/authGuard';
import { isWechatMiniProgram } from '@/services/platform';
import {
  flattenThemeAnalyticsParams,
  getThemeAnalyticsQueue,
  reportThemeEvent,
  resetThemeAnalyticsQueue,
  THEME_ANALYTICS_EVENTS,
  trackThemeApply,
  trackThemeApplyInvalid,
  trackThemeApplyMix,
  trackThemeCenterEnter,
  trackThemeCenterLeave,
  trackThemeCollect,
  trackThemeEmptyClick,
  trackThemeEmptyShow,
  trackThemeFault,
  trackThemeFilterClick,
  trackThemeGet,
  trackThemeHotSearch,
  trackThemeItemDetail,
  trackThemeListScroll,
  trackThemeMixManage,
  trackThemePerfError,
  trackThemePerfListReady,
  trackThemePerfStyle,
  trackThemePreview,
  trackThemeResetAll,
  trackThemeSaveMix,
  trackThemeSearch,
  trackThemeShare,
  trackThemeSwitchConflict,
  trackThemeTabSwitch,
  trackThemeUnsupportedEnv,
} from '@/services/themeAnalytics';
import { GLOBAL_THEMES } from '@/services/themeCenter';

vi.mock('@/services/platform', () => ({
  isWechatMiniProgram: vi.fn(() => false),
  default: vi.fn(() => false),
}));

vi.mock('@/services/authGuard', () => ({
  isLoggedIn: vi.fn(() => false),
}));

describe('theme analytics', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    resetThemeAnalyticsQueue();
    isWechatMiniProgram.mockReturnValue(false);
    isLoggedIn.mockReturnValue(false);
    global.uni = {
      getStorageSync: vi.fn(() => ''),
      setStorageSync: vi.fn(),
      report: vi.fn(),
    };
    globalThis.wx = undefined;
    window.gtag = undefined;
    window.themeAnalyticsReport = undefined;
    window.themeAnalyticsEndpoint = undefined;
  });

  it('uses one event catalog and strips privacy fields', () => {
    expect(Object.values(THEME_ANALYTICS_EVENTS)).toEqual(expect.arrayContaining([
      'theme_center_enter',
      'theme_center_leave',
      'theme_tab_switch',
      'theme_item_enter_detail',
      'theme_list_scroll',
      'theme_filter_click',
      'theme_search',
      'theme_hot_search_click',
      'theme_collect_click',
      'theme_share_click',
      'theme_preview_click',
      'theme_apply_click',
      'theme_get_click',
      'theme_save_mix',
      'theme_mix_manage',
      'theme_apply_mix',
      'theme_reset_all',
      'theme_switch_conflict',
      'theme_unsupported_env',
      'theme_apply_invalid_item',
      'theme_empty_show',
      'theme_empty_click',
      'theme_fault',
      'theme_perf_list_ready',
      'theme_perf_style',
      'theme_perf_error',
    ]));
    const flat = flattenThemeAnalyticsParams({
      item_id: 'paper',
      nickname: '乡音阿宁',
      token: 'secret',
      phone: '13' + '1'.repeat(9),
    });
    expect(flat.item_id).toBe('paper');
    const record = reportThemeEvent('theme_center_enter', {
      item_id: 'paper',
      nickname: '乡音阿宁',
      token: 'secret',
      user_id: '42',
      visitor_id: 'abc',
    });
    expect(record.params.nickname).toBeUndefined();
    expect(record.params.token).toBeUndefined();
    expect(record.params.user_id).toBeUndefined();
    expect(record.params.visitor_id).toBeUndefined();
    expect(record.params.platform).toBe('h5');
    expect(record.transport).toBe('web');
  });

  it('reports enter, tab, upcoming detail, search and filter on H5', () => {
    isLoggedIn.mockReturnValue(true);
    uni.getStorageSync.mockImplementation((key) => (key === 'ui_theme_pack' ? 'default' : ''));
    trackThemeCenterEnter();
    trackThemeTabSwitch('favorites');
    const upcoming = GLOBAL_THEMES.find((item) => item.id === 'chuankiang');
    trackThemeItemDetail('theme', upcoming);
    trackThemeListScroll({
      itemIds: ['default', 'chuankiang'],
      scrollTop: 120,
      query: {
        access: 'member',
        category: 'dialect',
        dressCategory: 'avatar',
        regions: ['chuankiang'],
        sort: 'heat',
      },
    });
    trackThemeFilterClick({
      access: 'free',
      category: 'simple',
      sort: 'name',
    });
    trackThemeHotSearch('川渝烟火');
    trackThemeSearch('川渝烟火', 2);

    const events = getThemeAnalyticsQueue().map((row) => row.event);
    expect(events).toEqual([
      'theme_center_enter',
      'theme_tab_switch',
      'theme_item_enter_detail',
      'theme_list_scroll',
      'theme_filter_click',
      'theme_hot_search_click',
      'theme_search',
    ]);
    const enter = getThemeAnalyticsQueue()[0].params;
    expect(enter.logged_in).toBe('logged');
    expect(enter.theme_id).toBe('default');
    expect(enter.platform).toBe('h5');
    const detail = getThemeAnalyticsQueue()[2].params;
    expect(detail.item_id).toBe('chuankiang');
    expect(detail.item_type).toBe('全局主题');
    expect(detail.region_tag).toBe('川渝');
    expect(detail.catalog_status).toBe('upcoming');
    const scroll = getThemeAnalyticsQueue()[3].params;
    expect(scroll.item_ids).toBe('default,chuankiang');
    expect(scroll.region_tags).toBe('川渝');
    expect(scroll.dress_category).toBe('头像挂件');
    expect(scroll.sort).toBe('热度最高');
    expect(getThemeAnalyticsQueue()[6].params.result_count).toBe('2');
  });

  it('records collect, preview, apply outcomes and mix actions', () => {
    const live = GLOBAL_THEMES[0];
    trackThemeCollect('theme', live, true);
    trackThemePreview('theme', live, 'detail');
    trackThemePreview('theme', live, 'live');
    trackThemeApply({ kind: 'theme', item: live, result: 'success' });
    trackThemeApply({
      kind: 'theme',
      item: GLOBAL_THEMES.find((item) => item.id === 'member-pine'),
      result: 'no_permission',
      permission: 'member',
    });
    trackThemeGet('theme', GLOBAL_THEMES.find((item) => item.id === 'member-pine'), 'member');
    trackThemeApplyInvalid('theme', GLOBAL_THEMES.find((item) => item.id === 'event-spring'), '已绝版');
    trackThemeUnsupportedEnv('dress', { id: 'navbar-plain' });
    trackThemeSaveMix({
      id: 'outfit-1',
      themeId: 'default',
      localDress: { navbar: 'navbar-plain' },
    });
    trackThemeApplyMix({ id: 'outfit-1' }, { hasUnavailable: true });
    trackThemeResetAll({ themeId: 'default', dressCount: 2 });
    trackThemeSwitchConflict(true);

    const byEvent = Object.fromEntries(
      getThemeAnalyticsQueue().map((row) => [row.event, row.params]),
    );
    expect(byEvent.theme_collect_click.collect_state).toBe('收藏');
    expect(byEvent.theme_preview_click.preview_type).toBe('实时模拟预览');
    expect(getThemeAnalyticsQueue().filter((row) => row.event === 'theme_preview_click')[0]
      .params.preview_type).toBe('大图预览');
    expect(byEvent.theme_apply_click.apply_result).toBe('权限不足');
    expect(byEvent.theme_apply_click.permission_type).toBe('会员');
    expect(byEvent.theme_get_click.get_method).toBe('会员');
    expect(byEvent.theme_apply_invalid_item.item_status).toBe('已绝版');
    expect(byEvent.theme_unsupported_env.item_id).toBe('navbar-plain');
    expect(byEvent.theme_save_mix.dress_ids).toBe('navbar-plain');
    expect(byEvent.theme_apply_mix.has_unavailable).toBe('1');
    expect(byEvent.theme_reset_all.dress_count).toBe('2');
    expect(byEvent.theme_switch_conflict.overlay).toBe('开启');
  });

  it('keeps H5 share channels and maps mini program share to 小程序转发', () => {
    const live = GLOBAL_THEMES[0];
    trackThemeShare('theme', live, 'copy_link');
    trackThemeShare('theme', live, 'save_poster');
    expect(getThemeAnalyticsQueue().map((row) => row.params.share_channel)).toEqual([
      '复制链接',
      '保存海报',
    ]);

    resetThemeAnalyticsQueue();
    isWechatMiniProgram.mockReturnValue(true);
    globalThis.wx = { reportEvent: vi.fn() };
    trackThemeShare('theme', live, 'wechat');
    trackThemeShare('theme', live, 'copy_link');
    trackThemeShare('theme', live, 'save_poster');
    expect(getThemeAnalyticsQueue().map((row) => row.params.share_channel)).toEqual([
      '小程序转发',
      '保存海报',
    ]);
    expect(globalThis.wx.reportEvent).toHaveBeenCalledWith(
      'theme_share_click',
      expect.objectContaining({
        platform: 'miniprogram',
        share_channel: '小程序转发',
      }),
    );
  });

  it('reports empty-state impressions and actions without duplicating the same scene', () => {
    trackThemeEmptyShow('recent');
    trackThemeEmptyShow('recent');
    trackThemeEmptyClick('favorites', 'browse');
    const events = getThemeAnalyticsQueue();
    expect(events.map((row) => row.event)).toEqual([
      'theme_empty_show',
      'theme_empty_click',
    ]);
    expect(events[0].params.scene).toBe('最近使用空');
    expect(events[1].params).toMatchObject({
      scene: '收藏空',
      empty_action: '去挑选',
    });
  });

  it('reports list-ready and style hydrate without PII', () => {
    trackThemePerfListReady({ readyMs: 120, fromCache: true, itemCount: 8 });
    trackThemePerfStyle({ hydrateMs: 12, layerCount: 3 });
    trackThemePerfError('style_json', 'paper');
    const byEvent = Object.fromEntries(
      getThemeAnalyticsQueue().map((row) => [row.event, row.params]),
    );
    expect(byEvent.theme_perf_list_ready).toMatchObject({
      ready_ms: '120',
      from_cache: 'cache',
      item_count: '8',
      device_tier: 'mid',
    });
    expect(byEvent.theme_perf_style).toMatchObject({
      hydrate_ms: '12',
      layer_count: '3',
    });
    expect(byEvent.theme_perf_error).toMatchObject({
      error_kind: 'style_json',
      item_id: 'paper',
    });
    expect(byEvent.theme_perf_list_ready.nickname).toBeUndefined();
  });

  it('reports leave dwell, mix manage and deduped faults without replaying stored events', () => {
    vi.useFakeTimers();
    vi.setSystemTime(1_700_000_000_000);
    trackThemeCenterEnter();
    vi.setSystemTime(1_700_000_000_000 + 4500);
    trackThemeCenterLeave();
    vi.useRealTimers();

    trackThemeMixManage('rename', 'mix-home');
    trackThemeMixManage('delete', 'mix-home');
    trackThemeFault('rate');
    trackThemeFault('rate');
    expect(getThemeAnalyticsQueue().filter((row) => row.event === 'theme_fault')).toHaveLength(1);

    const byEvent = Object.fromEntries(
      getThemeAnalyticsQueue().map((row) => [row.event, row.params]),
    );
    expect(byEvent.theme_center_leave.dwell_ms).toBe('4500');
    expect(byEvent.theme_mix_manage).toMatchObject({
      mix_id: 'mix-home',
      mix_action: '删除',
    });
    expect(byEvent.theme_fault.fault_kind).toBe('rate');
    expect(uni.setStorageSync).toHaveBeenCalledWith(
      'ui_theme_analytics_queue',
      expect.any(Array),
    );

    resetThemeAnalyticsQueue();
    isWechatMiniProgram.mockReturnValue(true);
    globalThis.wx = { reportEvent: vi.fn() };
    uni.getStorageSync.mockImplementation((key) => (
      key === 'ui_theme_analytics_queue'
        ? [{ event: 'theme_center_enter', params: { platform: 'miniprogram' }, at: 1 }]
        : ''
    ));
    trackThemeCenterEnter();
    expect(getThemeAnalyticsQueue()[0].event).toBe('theme_center_enter');
    expect(globalThis.wx.reportEvent).toHaveBeenCalledTimes(1);
  });
});
