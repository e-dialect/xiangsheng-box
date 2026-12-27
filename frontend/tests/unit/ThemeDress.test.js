import { mount } from '@vue/test-utils';
import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';
import confirmDialog from '@/components/ConfirmDialog';
import BaseButton from '@/components/BaseButton.vue';
import { notify, notifySuccess } from '@/services/feedback';
import { isWechatMiniProgram } from '@/services/platform';
import {
  getThemeAnalyticsQueue,
  resetThemeAnalyticsQueue,
} from '@/services/themeAnalytics';
import {
  getDressItem,
  hydrateOutfitStyle,
  LOCAL_DRESS_ITEMS,
  THEME_OVERLAY_STORAGE_KEY,
  resetThemeSessionState,
} from '@/services/themeCenter';
import { getAppliedOutfitVars } from '@/services/themeSchema';
import { resetThemeFaultAdapters, THEME_CATALOG_VERSION_KEY } from '@/services/themeFault';
import ThemeDressPage from '@/pages/users/theme-dress.vue';

vi.mock('@/services/feedback', () => ({
  notify: vi.fn(),
  notifySuccess: vi.fn(),
}));

vi.mock('@/services/platform', () => ({
  isH5Runtime: vi.fn(() => false),
  isWechatMiniProgram: vi.fn(() => false),
  default: vi.fn(() => false),
}));

vi.mock('@/components/ConfirmDialog', () => ({
  default: vi.fn(async () => true),
}));

describe('Theme dress page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    resetThemeAnalyticsQueue();
    resetThemeFaultAdapters();
    resetThemeSessionState();
    const store = {};
    global.getCurrentPages = vi.fn(() => [{ route: 'pages/users/theme-dress' }]);
    global.uni = {
      getStorageSync: vi.fn((key) => store[key] ?? ''),
      setStorageSync: vi.fn((key, value) => {
        store[key] = value;
      }),
      removeStorageSync: vi.fn((key) => {
        delete store[key];
      }),
      getSystemInfoSync: vi.fn(() => ({ SDKVersion: '2.10.0', theme: 'light' })),
      navigateTo: vi.fn(),
      navigateBack: vi.fn(),
      reLaunch: vi.fn(),
      setClipboardData: vi.fn(({ success }) => success && success()),
      saveImageToPhotosAlbum: vi.fn(({ complete }) => complete && complete()),
    };
  });

  function mountPage() {
    return mount(ThemeDressPage, {
      global: {
        stubs: {
          PageShell: {
            name: 'PageShell',
            props: ['title'],
            template: '<main><slot /></main>',
          },
          EmptyState: {
            name: 'EmptyState',
            props: ['title', 'actionText'],
            template: '<div class="empty">{{ title }}</div>',
          },
          'movable-area': { template: '<div class="zoom-area"><slot /></div>' },
          'movable-view': { template: '<div><slot /></div>' },
        },
      },
    });
  }

  it('applies one live item without touching other groups', async () => {
    uni.setStorageSync('ui_local_dress', { cards: 'cards-plain' });
    uni.setStorageSync(THEME_OVERLAY_STORAGE_KEY, '0');
    const wrapper = mountPage();
    wrapper.vm.groupId = 'navbar';
    wrapper.vm.refresh();
    await wrapper.vm.$nextTick();

    expect(wrapper.text()).toContain('系统默认顶栏');
    expect(wrapper.text()).toContain('方言符号顶栏');
    expect(wrapper.text()).toContain('免费');
    expect(wrapper.text()).toContain('会员专属');
    const live = wrapper.vm.items.find((item) => item.id === 'navbar-plain');
    const upcoming = wrapper.vm.items.find((item) => !item.available);
    expect(wrapper.vm.applyLabel(live)).toBe('应用');
    expect(wrapper.vm.applyLabel(upcoming)).toBe('敬请期待');
    expect(wrapper.text()).toContain('敬请期待');
    expect(wrapper.text()).toContain('部分素材仍在制作，已上线项可正常预览和应用');
    expect(wrapper.text()).toContain('选择一种外观');
    expect(wrapper.vm.journeyStatus).toContain('只替换当前部件');
    expect(wrapper.text()).toContain('最新上架');

    wrapper.vm.openDetail(live);
    await wrapper.vm.$nextTick();
    expect(wrapper.text()).toContain('H5网页版：完整生效');
    expect(wrapper.text()).toContain('实时预览');
    expect(wrapper.text()).toContain('预览仅为模拟效果，不会修改你的界面');
    expect(wrapper.text()).toContain('修改顶部导航栏底色和图标颜色');
    expect(wrapper.vm.canLivePreviewItem(live)).toBe(true);
    expect(wrapper.vm.canLivePreviewItem(upcoming)).toBe(false);

    wrapper.vm.openLivePreview(live);
    await wrapper.vm.$nextTick();
    expect(wrapper.text()).toContain('示例录音占位');
    expect(wrapper.text()).not.toContain('短视频');
    expect(wrapper.text()).not.toContain('作品');
    wrapper.vm.closePreview();

    wrapper.vm.openDetail(live);
    await wrapper.vm.$nextTick();
    wrapper.vm.openZoom();
    await wrapper.vm.$nextTick();
    expect(wrapper.vm.zoomOpen).toBe(true);
    expect(wrapper.text()).toContain('双指缩放查看细节，点空白关闭');
    const closeZoom = wrapper.findAllComponents(BaseButton)
      .find((button) => button.props('ariaLabel') === '关闭装扮大图');
    expect(closeZoom?.props()).toMatchObject({
      size: 'small',
      variant: 'ghost',
    });
    closeZoom.vm.$emit('click');
    await wrapper.vm.$nextTick();
    expect(wrapper.vm.zoomOpen).toBe(false);
    wrapper.vm.zoomOpen = true;
    wrapper.vm.closeDetail();
    expect(wrapper.vm.zoomOpen).toBe(false);

    await wrapper.vm.onApply(live);
    expect(notifySuccess).toHaveBeenCalledWith('装扮已生效');
    expect(uni.getStorageSync('ui_local_dress')).toEqual({
      cards: 'cards-plain',
      navbar: 'navbar-plain',
    });
    expect(wrapper.vm.appliedId).toBe('navbar-plain');
    expect(wrapper.vm.applyLabel(live)).toBe('已应用');
  });

  it('clears one applied group so it follows the global theme', async () => {
    uni.setStorageSync(THEME_OVERLAY_STORAGE_KEY, '0');
    const wrapper = mountPage();
    wrapper.vm.groupId = 'cards';
    wrapper.vm.refresh();
    const live = wrapper.vm.items.find((item) => item.id === 'cards-plain');
    await wrapper.vm.onApply(live);
    expect(wrapper.vm.appliedId).toBe('cards-plain');
    wrapper.vm.onClear();
    expect(notifySuccess).toHaveBeenCalledWith('已恢复跟随全局主题');
    expect(wrapper.vm.appliedId).toBe('');
    expect(uni.getStorageSync('ui_local_dress')).toEqual({});
  });

  it('keeps applied dress when overlay suppresses it', async () => {
    uni.setStorageSync(THEME_OVERLAY_STORAGE_KEY, '1');
    const wrapper = mountPage();
    wrapper.vm.groupId = 'actions';
    wrapper.vm.refresh();
    const live = wrapper.vm.items.find((item) => item.id === 'actions-plain');
    await wrapper.vm.onApply(live);
    expect(notifySuccess).toHaveBeenCalledWith('装扮已生效');
    expect(wrapper.text()).toContain('暂时失效');
    expect(wrapper.vm.journeyTone).toBe('warning');
  });

  it('does not apply upcoming placeholders', async () => {
    const wrapper = mountPage();
    wrapper.vm.groupId = 'navbar';
    wrapper.vm.refresh();
    const upcoming = wrapper.vm.items.find((item) => !item.available);
    await wrapper.vm.onApply(upcoming);
    expect(notify).toHaveBeenCalledWith({ title: '装扮素材即将上线' });
    expect(wrapper.vm.appliedId).toBe('');
  });

  it('opens the member gate for member-only dress', async () => {
    const wrapper = mountPage();
    wrapper.vm.groupId = 'navbar';
    wrapper.vm.refresh();
    const memberItem = wrapper.vm.items.find((item) => item.id === 'navbar-member');
    await wrapper.vm.onApply(memberItem);
    expect(confirmDialog).toHaveBeenCalledWith(expect.objectContaining({
      confirmText: '开通会员',
    }));
    expect(uni.navigateTo).toHaveBeenCalledWith({
      url: '/pages/users/theme-member',
    });
  });

  it('keeps the access tag and overlays a mini-program limit', async () => {
    isWechatMiniProgram.mockReturnValue(true);
    uni.setStorageSync('ui_theme_member', '1');
    const wrapper = mountPage();
    wrapper.vm.groupId = 'navbar';
    wrapper.vm.isMiniProgram = true;
    wrapper.vm.refresh();
    await wrapper.vm.$nextTick();
    const memberItem = wrapper.vm.items.find((item) => item.id === 'navbar-member');
    expect(wrapper.text()).toContain('会员专属');
    expect(wrapper.vm.mpHintFor(memberItem)).toBe('拥有权限，但小程序环境暂不支持该装扮');
    await wrapper.vm.onApply(memberItem);
    expect(notify).toHaveBeenCalledWith({
      title: '拥有权限，但小程序环境暂不支持该装扮',
    });
  });

  it('favorites and shares live dress items', async () => {
    const wrapper = mountPage();
    wrapper.vm.groupId = 'navbar';
    wrapper.vm.refresh();
    await wrapper.vm.$nextTick();
    const live = wrapper.vm.items.find((item) => item.id === 'navbar-plain');
    const upcoming = wrapper.vm.items.find((item) => !item.available);
    const actionButtons = wrapper.findAllComponents(BaseButton)
      .filter((button) => button.props('ariaLabel'));
    const liveFavorite = actionButtons.find((button) => (
      button.props('ariaLabel') === `收藏装扮：${live.name}`
    ));
    const liveShare = actionButtons.find((button) => (
      button.props('ariaLabel') === `分享装扮：${live.name}`
    ));
    const upcomingFavorite = actionButtons.find((button) => (
      button.props('ariaLabel') === `收藏装扮：${upcoming.name}`
    ));
    const upcomingShare = actionButtons.find((button) => (
      button.props('ariaLabel') === `分享装扮：${upcoming.name}`
    ));
    expect(liveFavorite?.props()).toMatchObject({
      disabled: false, shape: 'circle', size: 'extra-small', variant: 'light',
    });
    expect(liveShare?.props('disabled')).toBe(false);
    expect(upcomingFavorite?.props('disabled')).toBe(true);
    expect(upcomingShare?.props('disabled')).toBe(true);
    wrapper.vm.openDetail(live);
    await wrapper.vm.$nextTick();
    const detailActions = wrapper.findAllComponents(BaseButton)
      .filter((button) => button.props('ariaLabel') === `收藏装扮：${live.name}`);
    expect(detailActions).toHaveLength(2);
    wrapper.vm.closeDetail();
    await wrapper.vm.onToggleFavorite(live);
    expect(notifySuccess).toHaveBeenCalledWith('已收藏该装扮');
    await wrapper.vm.onShare(live);
    await wrapper.vm.$nextTick();
    expect(wrapper.text()).toContain('分享这个装扮');
    await wrapper.vm.onShare(upcoming);
    expect(notify).toHaveBeenCalledWith({ title: '待上线装扮暂不支持分享' });
  });

  it('records detail browse for upcoming dress and collect events', async () => {
    const wrapper = mountPage();
    wrapper.vm.groupId = 'navbar';
    wrapper.vm.refresh();
    const live = wrapper.vm.items.find((item) => item.id === 'navbar-plain');
    const upcoming = wrapper.vm.items.find((item) => !item.available);
    wrapper.vm.openDetail(upcoming);
    await wrapper.vm.$nextTick();
    expect(getThemeAnalyticsQueue().some((row) => (
      row.event === 'theme_item_enter_detail'
      && row.params.item_id === upcoming.id
      && row.params.catalog_status === 'upcoming'
    ))).toBe(true);
    await wrapper.vm.onToggleFavorite(live);
    expect(getThemeAnalyticsQueue().some((row) => (
      row.event === 'theme_collect_click' && row.params.collect_state === '收藏'
    ))).toBe(true);
    await wrapper.vm.onApply(upcoming);
    expect(getThemeAnalyticsQueue().some((row) => (
      row.event === 'theme_apply_invalid_item'
      && row.params.item_status === '已下架'
    ))).toBe(true);
  });

  it('does not revive a removed decoration from a pending share link', async () => {
    const id = 'remote-removed-card';
    uni.setStorageSync(THEME_CATALOG_VERSION_KEY, 10);
    uni.request = vi.fn(async ({ url }) => {
      if (!url.endsWith(`/decorations/${id}/`)) return { statusCode: 202, data: {} };
      uni.setStorageSync(THEME_CATALOG_VERSION_KEY, 11);
      return {
        statusCode: 200,
        data: {
          decoration_id: id,
          name: '已下架',
          group: 'cards',
          component_type: 'card',
          status: 'available',
          style_json: { borderRadius: '16px' },
        },
      };
    });
    const wrapper = mountPage();
    await wrapper.vm.$options.onLoad.call(wrapper.vm, { group: 'cards', id });
    expect(uni.getStorageSync(THEME_CATALOG_VERSION_KEY)).toBe(11);
    expect(getDressItem(id)).toBeNull();
    expect(wrapper.vm.detailItem).toBeNull();
    expect(uni.getStorageSync('decoration_cache')).toBe('');
  });

  it('fetches an uncached remote decoration on deep-link onLoad and reactively refreshes list', async () => {
    uni.request = vi.fn(async ({ url }) => {
      if (url.endsWith('/decorations/remote-shared-card/')) {
        return {
          statusCode: 200,
          data: {
            decoration_id: 'remote-shared-card',
            name: '分享直达远程录音卡',
            desc: '首次直开分享链接拉取',
            component_type: 'card',
            group: 'cards',
            privilege_type: 'free',
            status: 'available',
            style_json: {
              borderRadius: '22px',
            },
          },
        };
      }
      return { statusCode: 202, data: { ok: true } };
    });
    const removeSharedFixture = () => {
      for (let i = LOCAL_DRESS_ITEMS.length - 1; i >= 0; i -= 1) {
        if (LOCAL_DRESS_ITEMS[i]?.id === 'remote-shared-card') {
          LOCAL_DRESS_ITEMS.splice(i, 1);
        }
      }
    };

    try {
      const wrapper = mountPage();
      // Built-in deep link resolves locally without fetching /decorations/cards-plain/.
      await wrapper.vm.$options.onLoad.call(wrapper.vm, {
        group: 'cards',
        id: 'cards-plain',
      });
      expect(wrapper.vm.detailItem?.id).toBe('cards-plain');
      expect(
        uni.request.mock.calls.some(([req]) => req?.url?.includes('/decorations/cards-plain/')),
      ).toBe(false);
      wrapper.vm.closeDetail();

      // Uncached remote deep link fetches detail, updates items reactively, and opens detail.
      await wrapper.vm.$options.onLoad.call(wrapper.vm, {
        group: 'cards',
        id: 'remote-shared-card',
      });
      await wrapper.vm.$nextTick();
      expect(
        uni.request.mock.calls.some(([req]) => req?.url?.endsWith('/decorations/remote-shared-card/')),
      ).toBe(true);
      expect(wrapper.vm.items.some((item) => item.id === 'remote-shared-card')).toBe(true);
      expect(wrapper.vm.detailItem).toMatchObject({
        id: 'remote-shared-card',
        name: '分享直达远程录音卡',
        needsStyleHydration: false,
      });

      // Stripped metadata (without style_json) is persisted into decoration_cache
      // so applying from the deep link survives a subsequent cold-start reboot.
      const cachedDresses = uni.getStorageSync('decoration_cache');
      const cachedMeta = cachedDresses.find((row) => row.id === 'remote-shared-card');
      expect(cachedMeta).toMatchObject({
        id: 'remote-shared-card',
        name: '分享直达远程录音卡',
        group: 'cards',
      });
      expect(cachedMeta.style_json).toBeUndefined();

      uni.setStorageSync(THEME_OVERLAY_STORAGE_KEY, '0');
      await wrapper.vm.onApply(wrapper.vm.detailItem);
      removeSharedFixture();
      expect(getDressItem('remote-shared-card')).toBeNull();

      hydrateOutfitStyle();
      expect(getDressItem('remote-shared-card')).toMatchObject({
        id: 'remote-shared-card',
        group: 'cards',
      });
      expect(getAppliedOutfitVars()).toMatchObject({
        '--dress-card-border-radius': '22px',
      });
    } finally {
      removeSharedFixture();
    }
  });
});
