<template>
  <view
    class="page-shell"
    :class="[`theme-${resolvedTheme}`, `accent-${accent}`, { 'page-shell--scroll': scroll }]"
    :style="outfitVars"
  >
    <view
      class="shell-grain"
      aria-hidden="true"
    />
    <view class="shell-topbar">
      <BaseButton
        v-if="showBack"
        class="shell-back"
        size="small"
        variant="ghost"
        shape="circle"
        aria-label="返回"
        @click="handleBack"
      >
        <text
          class="shell-back-glyph"
          aria-hidden="true"
        >
          ‹
        </text>
      </BaseButton>
      <view
        v-else
        class="shell-back-placeholder"
      />
      <view class="shell-heading">
        <text class="shell-title">
          {{ title }}
        </text>
        <ProductBrand
          v-if="profile.key !== 'general' && profile.name !== title"
          class="shell-brand"
        />
      </view>
      <BaseButton
        v-if="actionText"
        class="shell-action"
        size="small"
        :text="actionText"
        @click="$emit('action')"
      />
      <BaseButton
        v-else-if="refreshable"
        class="shell-action"
        size="small"
        variant="ghost"
        text="刷新"
        aria-label="刷新当前页面"
        :loading="refreshing"
        :disabled="refreshing"
        @click="requestRefresh"
        @keydown.enter.space.prevent="requestRefresh"
      />
      <view
        v-else
        class="shell-action-placeholder"
      >
        <PublicShareButton
          v-if="pageShare"
          :message="pageShare"
          :label="shareLabel"
        />
        <ProductSwitch class="shell-action" />
      </view>
    </view>
    <view
      v-if="pageShare && (actionText || refreshable)"
      class="shell-secondary-action"
    >
      <PublicShareButton
        :message="pageShare"
        :label="shareLabel"
      />
    </view>
    <slot name="before" />
    <PlatformScroll
      v-if="scroll"
      variant="page-shell"
      :refreshable="refreshable"
      :refreshing="refreshing"
      :scroll-into-view="scrollIntoView"
      :container-class="contentClass"
      @refresh="$emit('refresh')"
      @scroll="onScroll"
      @scrolltolower="$emit('scrolltolower')"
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
</template>

<script>
import { getAccentPreference, resolveTheme } from '@/services/theme';
import { hydrateOutfitStyle } from '@/services/themeCenter';
import { getAppliedOutfitVars } from '@/services/themeSchema';
import { goBack, ROUTES } from '@/services/navigation';
import BaseButton from '@/components/BaseButton.vue';
import FeedbackHost from '@/components/FeedbackHost.vue';
import PlatformScroll from '@/components/PlatformScroll.vue';
import ProductBrand from '@/components/ProductBrand.vue';
import ProductSwitch from '@/components/ProductSwitch.vue';
import { productProfile } from '@/services/productProfile';
import { publicPageShareMessage } from '@/services/contentShare';
import PublicShareButton from '@/components/PublicShareButton.vue';

// Private routes and pages with their own object-specific controls do not
// enter this list. A tool may share its public starting point, never input.
const destinations = new Set([
  ROUTES.concepts, ROUTES.conceptDetail, ROUTES.writtenForm, ROUTES.dialectAtlas,
  ROUTES.entryDetail,
  ROUTES.heritage, ROUTES.heritageArticle, ROUTES.collections,
  ROUTES.circleList, ROUTES.circleDetail, ROUTES.characterReadings, ROUTES.userDetail,
  ROUTES.translate, ROUTES.citySpeech, ROUTES.accents, ROUTES.exams, ROUTES.examReport,
  ROUTES.examCertificate, ROUTES.localTools,
]);

export default {
  name: 'PageShell',
  components: {
    BaseButton, FeedbackHost, PlatformScroll, ProductBrand, ProductSwitch, PublicShareButton,
  },
  props: {
    refreshable: { type: Boolean, default: false },
    refreshing: { type: Boolean, default: false },
    scrollIntoView: { type: String, default: '' },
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
      profile: productProfile,
      shareRoute: '',
      linkId: '',
      resolvedTheme: resolveTheme(),
      accent: getAccentPreference(),
      outfitVars: {},
    };
  },
  computed: {
    pageShare() {
      if (!this.shareRoute) return null;
      const vm = this.$parent;
      const route = this.shareRoute;
      if (!vm || (route === ROUTES.collections && (vm.mine || vm.creating))
        || (route === ROUTES.heritage && !['readings', 'articles', 'expressions'].includes(vm.section))
        || (route === ROUTES.conceptDetail && !vm.concept)
        || (route === ROUTES.localTools && !['sounds', 'pinyin', 'kinship'].includes(vm.tool))
        || (route === ROUTES.examReport && !vm.result)
        || (route === ROUTES.examCertificate && vm.certificate?.status !== 'valid')) {
        return null;
      }
      const message = publicPageShareMessage(route, { id: this.linkId }, vm);
      return message?.path?.split('?')[0] === route ? message : null;
    },
    shareLabel() {
      if (this.shareRoute === ROUTES.entryDetail) {
        return this.$parent?.selectedSense ? '分享此义' : '分享词条';
      }
      if ([ROUTES.concepts, ROUTES.localTools].includes(this.shareRoute)
        && this.$parent?.kinshipResult?.code
        && (this.$parent.showKinshipView || this.$parent.tool === 'kinship')) return '分享称谓';
      if (this.shareRoute === ROUTES.exams
        || (this.shareRoute === ROUTES.accents && this.$parent?.tab === 'quiz')) return '邀人测';
      if (this.shareRoute === ROUTES.examCertificate) return '分享查验';
      const tools = [ROUTES.translate, ROUTES.characterReadings, ROUTES.citySpeech];
      if (tools.includes(this.shareRoute)) {
        return '分享工具';
      }
      return '分享';
    },
  },
  mounted() {
    const pages = typeof getCurrentPages === 'function' ? getCurrentPages() : [];
    const current = pages[pages.length - 1];
    const route = `/${String(current?.route || '').replace(/^\//u, '')}`;
    if (destinations.has(route)) {
      this.shareRoute = route;
      this.linkId = current.options?.id || current.$page?.options?.id || '';
    }
    uni.$on('theme-change', this.handleThemeChange);
    hydrateOutfitStyle();
    this.handleThemeChange();
  },
  beforeUnmount() {
    uni.$off('theme-change', this.handleThemeChange);
  },
  methods: {
    requestRefresh() {
      if (this.refreshable && !this.refreshing) this.$emit('refresh');
    },
    syncOutfitVars() {
      this.outfitVars = getAppliedOutfitVars();
    },
    handleThemeChange(theme) {
      this.resolvedTheme = theme?.resolved || resolveTheme();
      this.accent = theme?.accent || getAccentPreference();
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
  position: relative;
  width: 100%;
  min-height: 100vh;
  box-sizing: border-box;
  background: var(--page-color);
  color: var(--text-color);
  letter-spacing: var(--dress-letter-spacing, 0em);
}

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
  z-index: 1;
  height: calc(104rpx + env(safe-area-inset-top));
  display: grid;
  grid-template-columns: minmax(56rpx, 1fr) auto minmax(56rpx, 1fr);
  align-items: center;
  gap: 16rpx;
  padding: env(safe-area-inset-top) 24rpx 0;
  background: var(
    --dress-nav-bar-background,
    linear-gradient(90deg, var(--surface-color), var(--accent-subtle-color))
  );
  border-bottom: 1rpx solid var(--dress-nav-bar-border-color, var(--border-color));
  color: var(--dress-nav-bar-color, var(--text-color));
  box-sizing: border-box;
}

.shell-back-placeholder {
  width: 56rpx;
}

.shell-back {
  justify-self: start;
  margin: 0;
}

.shell-back-glyph {
  font-size: 40rpx;
  line-height: 1;
}

.shell-heading {
  display: flex;
  flex-direction: column;
  align-items: center;
  min-width: 0;
  justify-self: center;
}
.shell-brand {
  font-size: var(--font-size-xs);
  color: var(--text-secondary-color);
  justify-content: center;
}
.shell-brand :deep(.product-brand__identity) {
  justify-content: center;
}
.shell-title {
  min-width: 0;
  max-width: 420rpx;
  text-align: center;
  font-family: 'Box Rare Han', STSong, SimSun, serif;
  font-size: 32rpx;
  font-weight: 900;
  letter-spacing: 1rpx;
  overflow-wrap: anywhere;
}

.shell-action,
.shell-action-placeholder {
  min-width: 0;
}

.shell-action {
  margin: 0;
  justify-self: end;
}
.shell-action-placeholder, .shell-secondary-action {
  display: flex;
  justify-content: flex-end;
  align-items: center;
  gap: 4px;
}
.shell-secondary-action {
  margin-inline: 24rpx;
}

.shell-content {
  position: relative;
  z-index: 1;
  min-height: calc(100vh - 104rpx - env(safe-area-inset-top));
  padding: 28rpx;
  box-sizing: border-box;
}

.shell-scroll {
  height: calc(100vh - 104rpx - env(safe-area-inset-top));
}

/* #ifdef H5 */
.shell-topbar {
  height: auto;
  min-height: calc(104rpx + env(safe-area-inset-top));
}
.page-shell {
  min-height: 100dvh;
}

.shell-content {
  min-height: calc(100dvh - 104rpx - env(safe-area-inset-top));
}

.page-shell--scroll {
  display: flex;
  flex-direction: column;
  height: 100vh;
  height: 100dvh;
}
.page-shell--scroll > .shell-topbar {
  flex: none;
}
.page-shell--scroll > .shell-scroll {
  flex: 1 1 0;
  min-height: 0;
  height: auto;
}

@media screen and (min-width: 960px) {
  .page-shell {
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
    grid-template-columns: minmax(40px, 1fr) auto minmax(40px, 1fr);
    gap: 12px;
  }

  .shell-back-placeholder {
    width: 40px;
  }

  .shell-title {
    max-width: 420px;
    font-size: 22px;
  }

  .shell-content {
    min-height: calc(100vh - 56px - env(safe-area-inset-top));
    min-height: calc(100dvh - 56px - env(safe-area-inset-top));
    padding: 16px 24px;
  }

}
/* #endif */
</style>
