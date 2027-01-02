<template>
  <view
    class="page-shell"
    :class="[`theme-${resolvedTheme}`, `accent-${accent}`, 'font-' + fontSize,
             { 'page-shell--scroll': scroll, 'page-shell--rail': rail,
               'page-shell--pane': !!pane, 'page-shell--wide': wide }]"
    :style="outfitVars"
  >
    <view
      class="shell-grain"
      aria-hidden="true"
    />
    <NavigationRail
      v-if="rail"
      class="shell-rail"
      :active="active"
    />
    <HomeTabBar
      v-else-if="!pane"
      :active="active"
    />
    <view class="shell-main">
      <view
        class="shell-topbar"
        :class="{ 'shell-topbar--root': !showBack,
                  'shell-topbar--context': showScope || actionText || (pageShare && refreshable) }"
      >
        <BaseButton
          v-if="showBack"
          class="shell-back"
          size="small"
          variant="ghost"
          toolbar
          icon="arrow-left"
          :title="backLabel"
          :aria-label="backLabel"
          @click="handleBack"
        />
        <view
          v-else
          class="shell-back-placeholder"
        />
        <view class="shell-heading">
          <text
            class="shell-title"
            role="heading"
            aria-level="1"
            :title="title"
          >
            {{ fromSearch && rail ? '查词条 › ' : '' }}{{ title }}
          </text>
          <DialectScopeChip
            v-if="showScope"
            class="shell-region"
            compact-header
          />
        </view>
        <view class="shell-actions">
          <BaseButton
            v-if="actionText"
            size="small"
            :text="actionIcon ? '' : actionText"
            :toolbar="!!actionIcon"
            :icon="actionIcon"
            :title="actionText"
            :aria-label="actionText"
            @click="$emit('action')"
          />
          <BaseButton
            v-else-if="refreshable"
            size="small"
            variant="ghost"
            toolbar
            icon="refresh"
            title="刷新"
            aria-label="刷新当前页面"
            :loading="refreshing"
            :disabled="refreshing"
            @click="requestRefresh"
          />
          <PublicShareButton
            v-if="pageShare"
            :message="pageShare"
            :label="shareLabel"
          />
        </view>
      </view>
      <slot name="before" />
      <PlatformScroll
        v-if="scroll"
        variant="page-shell"
        :lower-threshold="lowerThreshold ?? (pane ? 80 : 1)"
        :refreshable="refreshable"
        :refreshing="refreshing"
        :scroll-into-view="scrollIntoView"
        :restore-scroll-top="restoreScrollTop"
        :container-class="contentClass"
        @refresh="$emit('refresh')"
        @scroll="onScroll"
        @scrolltolower="reachBottom"
      >
        <slot />
      </PlatformScroll>
      <view
        v-else
        class="shell-content"
        :class="contentClass"
      >
        <slot />
      </view>
      <FeedbackHost />
    </view>
  </view>
</template>

<script>
import DialectScopeChip from '@/components/DialectScopeChip.vue';
import HomeTabBar from '@/components/home/HomeTabBar.vue';
import NavigationRail from '@/components/NavigationRail.vue';
import { axisForPage } from '@/services/axisNavigation';
import { dockStandaloneDetail, layoutState } from '@/services/layoutState';
import { getAccentPreference, getFontSizePreference, resolveTheme } from '@/services/theme';
import { hydrateOutfitStyle } from '@/services/themeCenter';
import { getAppliedOutfitVars } from '@/services/themeSchema';
import { goBack, ROUTES } from '@/services/navigation';
import BaseButton from '@/components/BaseButton.vue';
import FeedbackHost from '@/components/FeedbackHost.vue';
import PlatformScroll from '@/components/PlatformScroll.vue';
import { publicPageShareMessage } from '@/services/contentShare';
import PublicShareButton from '@/components/PublicShareButton.vue';

// Private routes and pages with their own object-specific controls do not
// enter this list. A tool may share its public starting point, never input.
const destinations = new Set([
  ROUTES.concepts, ROUTES.conceptDetail, ROUTES.writtenForm, ROUTES.dialectAtlas,
  ROUTES.entryDetail,
  ROUTES.articles, ROUTES.articleDetail, ROUTES.collections,
  ROUTES.circleList, ROUTES.circleDetail, ROUTES.characterReadings, ROUTES.userDetail,
  ROUTES.voiceLookup, ROUTES.synthesizer, ROUTES.accents, ROUTES.exams, ROUTES.examReport,
  ROUTES.examCertificate, ROUTES.phonologyFilter,
]);

export default {
  name: 'PageShell',
  components: {
    BaseButton,
    FeedbackHost,
    PlatformScroll,
    DialectScopeChip,
    PublicShareButton,
    NavigationRail,
    HomeTabBar,
  },
  inject: {
    pane: { from: 'detailPane', default: null },
    paneEnd: { from: 'detailPaneEnd', default: null },
  },
  props: {
    lowerThreshold: { type: Number, default: null },
    refreshable: { type: Boolean, default: false },
    refreshing: { type: Boolean, default: false },
    scrollIntoView: { type: String, default: '' },
    restoreScrollTop: { type: Number, default: 0 },
    title: {
      type: String,
      required: true,
    },
    showBack: {
      type: Boolean,
      default: true,
    },
    actionText: {
      type: String,
      default: '',
    },
    scroll: {
      type: Boolean,
      default: true,
    },
    contentClass: {
      type: [String, Array, Object],
      default: '',
    },
    backFallback: {
      type: String,
      default: ROUTES.home,
    },
    interceptBack: {
      type: Boolean,
      default: false,
    },
  },
  emits: ['action', 'back', 'scroll', 'scrolltolower', 'refresh'],
  data() {
    return {
      pageRoute: '',
      shareRoute: '',
      fromSearch: false,
      linkId: '',
      resolvedTheme: resolveTheme(),
      accent: getAccentPreference(),
      fontSize: getFontSizePreference(),
      outfitVars: {},
    };
  },
  computed: {
    active() { return axisForPage(this.pageRoute); },
    wide() { return layoutState.isSplitView; },
    backLabel() {
      if (this.pane && !this.wide && !this.interceptBack) return '返回列表';
      return this.fromSearch ? '返回查词条' : '返回';
    },
    rail() { return !this.pane && this.wide; },
    showScope() {
      return [ROUTES.collections, ROUTES.concepts, ROUTES.dialectAtlas, ROUTES.voiceLookup,
        ROUTES.characterReadings, ROUTES.articles].includes(this.shareRoute);
    },
    pageShare() {
      if (!this.shareRoute) return null;
      const vm = this.$parent;
      const route = this.shareRoute;
      if (!vm || (route === ROUTES.collections && (vm.mine || vm.creating))
        || (route === ROUTES.conceptDetail && !vm.concept)
        || (route === ROUTES.phonologyFilter && !['sounds', 'pinyin'].includes(vm.tool))
        || (route === ROUTES.examReport && !vm.result)
        || (route === ROUTES.examCertificate && vm.certificate?.status !== 'valid')) {
        return null;
      }
      const message = publicPageShareMessage(route, { id: this.linkId }, vm);
      return message?.path?.split('?')[0] === route ? message : null;
    },
    actionIcon() {
      return {
        刷新: 'refresh',
        关闭: 'close',
        设置: 'setting',
        搜索: 'search',
        新建: 'add',
        添加: 'add',
        分享: 'share',
        编辑: 'edit',
        更多: 'more',
      }[this.actionText] || '';
    },
    shareLabel() {
      if (this.shareRoute === ROUTES.entryDetail) {
        return this.$parent?.selectedSense ? '分享此义' : '分享词条';
      }
      if ([ROUTES.concepts, ROUTES.collectionDetail].includes(this.shareRoute)
        && this.$parent?.kinshipResult?.code
        && (this.$parent.showKinshipView || this.$parent.tool === 'kinship')) return '分享称谓';
      if (this.shareRoute === ROUTES.exams
        || (this.shareRoute === ROUTES.accents && this.$parent?.tab === 'quiz')) return '邀人测';
      if (this.shareRoute === ROUTES.examCertificate) return '分享查验';
      const tools = [ROUTES.voiceLookup, ROUTES.characterReadings, ROUTES.synthesizer];
      if (tools.includes(this.shareRoute)) {
        return '分享';
      }
      return '分享';
    },
  },
  mounted() {
    const pages = typeof getCurrentPages === 'function' ? getCurrentPages() : [];
    const current = pages[pages.length - 1];
    const currentPath = current?.route || current?.$page?.route || '';
    const route = this.pane?.path || `/${String(currentPath).replace(/^\//u, '')}`;
    this.pageRoute = route;
    const previous = pages[pages.length - 2];
    const tools = [ROUTES.characterReadings, ROUTES.accents, ROUTES.phonologyFilter];
    this.fromSearch = !this.pane && tools.includes(route)
      && (`/${String(previous?.route || '').replace(/^\//u, '')}`) === ROUTES.search;
    if (destinations.has(route)) {
      this.shareRoute = route;
      this.linkId = this.pane?.params?.id || current?.options?.id || current?.$page?.options?.id || '';
    }
    if (!this.pane && current) {
      this.$nextTick(() => {
        const stack = getCurrentPages();
        if (stack[stack.length - 1] === current) dockStandaloneDetail();
      });
    }
    uni.$on('theme-change', this.handleThemeChange);
    hydrateOutfitStyle();
    this.handleThemeChange();
  },
  beforeUnmount() {
    uni.$off('theme-change', this.handleThemeChange);
  },
  methods: {
    reachBottom() {
      if (this.paneEnd) this.paneEnd();
      else this.$emit('scrolltolower');
    },
    requestRefresh() {
      if (this.refreshable && !this.refreshing) this.$emit('refresh');
    },
    syncOutfitVars() {
      this.outfitVars = getAppliedOutfitVars(true);
    },
    handleThemeChange(theme) {
      this.resolvedTheme = theme?.resolved || resolveTheme();
      this.accent = theme?.accent || getAccentPreference();
      this.fontSize = theme?.fontSize || getFontSizePreference();
      this.syncOutfitVars();
    },
    onScroll(event) {
      const top = event?.detail?.scrollTop
        ?? event?.scrollTop
        ?? event?.currentTarget?.scrollTop
        ?? event?.target?.scrollTop
        ?? 0;
      this.$emit('scroll', { scrollTop: Number(top) || 0 });
    },
    handleBack() {
      this.$emit('back');
      if (this.interceptBack) return;
      goBack(this.backFallback);
    },
  },
};
</script>

<style scoped>
/* 颜色 Token 来自全局 styles/tokens.scss；暗色由 .theme-dark 全局规则覆盖子树 */
.page-shell {
  --axis-clearance: calc(clamp(56px, 112rpx, 64px) + 1px + env(safe-area-inset-bottom));
  position: relative;
  width: 100%;
  padding-inline: env(safe-area-inset-left) env(safe-area-inset-right);
  padding-bottom: var(--axis-clearance);
  min-height: 100vh;
  box-sizing: border-box;
  background: var(--page-color);
  color: var(--text-color);
  letter-spacing: var(--dress-letter-spacing, 0em);
}

.page-shell--pane { padding-inline: 0; }
.page-shell--rail {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
}
.page-shell--rail > .shell-rail {
  position: sticky;
  align-self: start;
  top: 0;
  height: 100vh;
  height: 100dvh;
  z-index: 4;
}
.shell-main { min-width: 0; }
.page-shell--wide { --axis-clearance: 0px; }
@media (max-width: 767px) {
  .page-shell--wide .shell-content { padding-inline: 12px; }
}
@media (min-width: 1200px) {
  .page-shell--rail .shell-region { display: none; }
}

@media (min-width: 560px) and (max-width: 767px) {
  .page-shell:not(.page-shell--wide) .shell-content {
    width: 100%;
    max-width: 640px;
    margin-inline: auto;
  }
}
.page-shell--pane .shell-content { padding-inline: clamp(12px, 1.6vw, 24px); }
.shell-grain {
  position: absolute;
  inset: 0;
  pointer-events: none;
  z-index: 0;
  opacity: var(--dress-grain-opacity, 0);
  background-image: var(--dress-grain-image, var(--grain-dot));
  background-size: var(--dress-grain-size, 46rpx 46rpx);
}

.shell-topbar {
  position: relative;
  z-index: 3;
  height: var(--app-header-height);
  display: flex;
  gap: 4px;
  align-items: center;
  padding: var(--header-inset) 10px 0;
  background: var(--dress-nav-bar-background, var(--page-color));
  border-bottom: 1px solid var(--dress-nav-bar-border-color, transparent);
  color: var(--dress-nav-bar-color, var(--text-color));
  box-sizing: border-box;
}
.shell-back-placeholder { display: none; }
.shell-back, .shell-actions { flex: none; min-width: 40px; margin: 0; }
.shell-actions, .shell-heading { display: flex; align-items: center; }
.shell-actions { justify-content: flex-end; gap: 2px; }
.shell-heading { flex: 1; min-width: 0; justify-content: center; gap: 8px; }
.shell-topbar--root .shell-heading, .shell-topbar--context .shell-heading {
  justify-content: flex-start;
}
.shell-topbar--root .shell-heading { padding-inline-start: 7px; }
.shell-region { max-width: 136px; }
.shell-title {
  min-width: 0;
  font-size: var(--font-size-lg);
  font-weight: 650;
  line-height: 1.35;
  letter-spacing: .04em;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.shell-topbar--root .shell-title { font-size: var(--font-size-xl); font-weight: 730; }
@media (max-width: 400px) {
  .shell-region { max-width: min(122px, 38vw); }
}
@media (min-width: 768px) {
  .shell-topbar { padding-inline: max(12px, calc(50% - 433px)); }
  .shell-heading { justify-content: flex-start; }
  .shell-title { font-size: var(--font-size-xl); }
}
.shell-content {
  position: relative;
  min-height: calc(100vh - var(--app-header-height) - var(--axis-clearance));
  padding: 28rpx;
  box-sizing: border-box;
}

.shell-content.mailbox-content {
  height: calc(100vh - var(--app-header-height) - var(--axis-clearance));
  height: calc(100dvh - var(--app-header-height) - var(--axis-clearance));
}

/* #ifdef H5 */
.shell-topbar {
  height: auto;
  min-height: var(--app-header-height);
}
.page-shell {
  min-height: 100dvh;
}

.shell-content {
  min-height: calc(100dvh - var(--app-header-height) - var(--axis-clearance));
}

.page-shell--scroll {
  display: flex;
  flex-direction: column;
  height: 100vh;
  height: 100dvh;
}
.page-shell--scroll.page-shell--rail { display: grid; }
.page-shell--scroll > .shell-main {
  display: flex;
  flex: 1 1 0;
  flex-direction: column;
  min-height: 0;
}
.page-shell--scroll > .shell-main > .shell-topbar {
  flex: none;
}
.page-shell--scroll > .shell-main > .shell-scroll {
  flex: 1 1 0;
  min-height: 0;
  height: auto;
}

@media screen and (min-width: 960px) {
  .page-shell:not(.page-shell--rail) {
    max-width: 960px;
    margin: 0 auto;
    border-inline: 1rpx solid var(--border-color);
  }

  .shell-content {
    width: 100%;
    max-width: 880px;
    margin-inline: auto;
  }
}

@media screen and (min-width: 600px) and (max-height: 500px) and (orientation: landscape) {
  .shell-topbar {
    min-height: calc(56px + env(safe-area-inset-top));
    padding: env(safe-area-inset-top) 20px 0;
    gap: 12px;
  }

  .shell-content.mailbox-content {
    height: calc(100dvh - 56px - env(safe-area-inset-top) - var(--axis-clearance));
  }

  .shell-content {
    min-height: calc(100vh - 56px - env(safe-area-inset-top) - var(--axis-clearance));
    min-height: calc(100dvh - 56px - env(safe-area-inset-top) - var(--axis-clearance));
    padding: 16px 24px;
  }

}
@media print {
  .page-shell--rail > .shell-rail { display: none; }
  .page-shell--rail { grid-template-columns: minmax(0, 1fr); }
  .page-shell {
    --axis-clearance: 0px;
    padding: 0;
  }
}
/* #endif */
/* #ifdef MP-WEIXIN || MP-XHS */
.shell-topbar { padding-right: 98px; }
.shell-heading { justify-content: flex-start; }
@media (max-width: 520px) {
  .shell-region { flex: 0 0 34px; }
}
/* #endif */
</style>
