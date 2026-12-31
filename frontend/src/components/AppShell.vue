<template>
  <DualPaneFrame
    :active="active"
    :has-companion="!!$slots.companion"
    :class="['app-frame', 'accent-' + accent, 'theme-' + resolvedTheme, 'font-' + fontSize]"
    :style="outfitVars"
  >
    <template #companion>
      <slot name="companion" />
    </template>
    <view
      class="app-shell immersive-shell"
      :class="{ 'app-shell--pane': !!pane, 'app-shell--wide': layoutState.isSplitView }"
    >
      <view class="app-shell__header">
        <BaseButton
          v-if="pane"
          variant="ghost"
          size="small"
          toolbar
          icon="arrow-left"
          title="返回上一层"
          aria-label="返回上一层"
          @click="back"
        />
        <view
          class="app-shell__title"
          :title="title"
          role="heading"
          aria-level="1"
        >
          {{ title }}
        </view>
        <view class="app-shell__header-actions">
          <DialectScopeChip
            v-if="scopeInHeader"
            :label="scopeLabel"
            @open="$emit('scope')"
          />
          <BaseButton
            v-if="actionText"
            size="small"
            variant="ghost"
            :text="actionText"
            @click="$emit('action')"
          />
          <ProductSwitch
            v-if="!pane"
            :params="productSwitchParams"
          />
        </view>
      </view>
      <PlatformScroll
        v-if="scroll"
        variant="app-shell"
        :scroll-into-view="scrollIntoView"
        :restore-scroll-top="restoreScrollTop"
        :restore-scroll-nonce="restoreScrollNonce"
        @scroll="scrolled"
        @scrolltolower="$emit('scrolltolower')"
      >
        <view class="app-shell__content">
          <slot />
        </view>
      </PlatformScroll>
      <view
        v-else
        class="app-shell__content app-shell__content--fixed"
      >
        <slot />
      </view>
      <FeedbackHost v-if="!pane" />
    </view>
  </DualPaneFrame>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import FeedbackHost from '@/components/FeedbackHost.vue';
import PlatformScroll from '@/components/PlatformScroll.vue';
import DialectScopeChip from '@/components/DialectScopeChip.vue';
import DualPaneFrame from '@/components/DualPaneFrame.vue';
import ProductSwitch from '@/components/ProductSwitch.vue';
import { closeDetailPane, layoutState } from '@/services/layoutState';
import { getAccentPreference, getFontSizePreference, resolveTheme } from '@/services/theme';
import { hydrateOutfitStyle } from '@/services/themeCenter';
import { getAppliedOutfitVars } from '@/services/themeSchema';

export default {
  name: 'AppShell',
  components: {
    BaseButton,
    DualPaneFrame,
    DialectScopeChip,
    FeedbackHost,
    PlatformScroll,
    ProductSwitch,
  },
  inject: { pane: { from: 'detailPane', default: null } },
  props: {
    restoreScrollTop: { type: Number, default: 0 },
    restoreScrollNonce: { type: Number, default: 0 },
    scrollIntoView: { type: String, default: '' },
    title: { type: String, required: true },
    active: { type: String, required: true },
    scopeLabel: { type: String, default: '' },
    actionText: { type: String, default: '' },
    scroll: { type: Boolean, default: true },
    productSwitchParams: { type: Object, default: null },
  },
  emits: ['action', 'scroll', 'scrolltolower', 'scope'],
  data() {
    return {
      layoutState,
      resolvedTheme: resolveTheme(),
      accent: getAccentPreference(),
      fontSize: getFontSizePreference(),
      outfitVars: {},
    };
  },
  computed: {
    scopeInHeader() {
      return !this.pane && (!this.layoutState.isSplitView
        || (this.active === 'search' && this.layoutState.width < 1200));
    },
  },
  mounted() {
    uni.$on('theme-change', this.handleThemeChange);
    hydrateOutfitStyle();
    this.handleThemeChange();
  },
  beforeUnmount() { uni.$off('theme-change', this.handleThemeChange); },
  methods: {
    back() { closeDetailPane(); },
    scrolled(event) {
      if (!this.pane) layoutState.masterState.scrollTop = event.scrollTop;
      this.$emit('scroll', event);
    },
    handleThemeChange(theme) {
      this.resolvedTheme = theme?.resolved || resolveTheme();
      this.accent = theme?.accent || getAccentPreference();
      this.fontSize = theme?.fontSize || getFontSizePreference();
      this.outfitVars = getAppliedOutfitVars(true);
    },
  },
};
</script>
<style scoped>
.app-shell {
  width: 100%; height: 100vh; height: 100dvh; overflow: hidden;
  min-width: 0; box-sizing: border-box; background: var(--page-color); color: var(--text-color);
}
.app-shell__header {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  height: var(--app-header-height); padding: var(--header-inset) 16px 0;
  box-sizing: border-box;
  background: var(--dress-nav-bar-background, var(--page-color));
  border-bottom: 1px solid var(--dress-nav-bar-border-color, transparent);
  color: var(--dress-nav-bar-color, var(--text-color));
}
.app-shell--pane .app-shell__title { flex: 1; text-align: center; }
.app-shell--pane .app-shell__header-actions { min-width: 40px; }
.app-shell__header-actions {
  display: flex;
  align-items: center;
  justify-content: flex-end;
  gap: 6px;
  min-width: 0;
}
.app-shell__title {
  font-size: var(--font-size-xl);
  font-weight: 730;
  line-height: 1.35;
  letter-spacing: .04em;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.app-shell__scroll {
  height: calc(100vh - var(--app-header-height));
  height: calc(100dvh - var(--app-header-height));
}
.app-shell__content {
  min-width: 0;
  padding: 8px 14px calc(88px + env(safe-area-inset-bottom));
  box-sizing: border-box;
}
.app-shell__content--fixed { height: calc(100vh - var(--app-header-height)); }
.app-shell--wide .app-shell__content { padding: 8px 12px 22px; }
.app-shell--wide .app-shell__header { padding-inline: 14px; }
.app-shell--wide.app-shell--pane .app-shell__title { text-align: start; }
@media (max-width: 899px) {
  .app-shell--wide .app-shell__content { padding-inline: 8px; }
  .app-shell--wide .app-shell__header { padding-inline: 10px; gap: 4px; }
}
/* #ifdef MP-WEIXIN || MP-XHS */
.app-shell__header { padding-right: 100px; }
/* #endif */
</style>
