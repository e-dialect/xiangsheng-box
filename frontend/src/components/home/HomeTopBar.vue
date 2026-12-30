<template>
  <view class="home-top-bar">
    <view class="home-top-bar__masthead">
      <scroll-view
        scroll-x
        :show-scrollbar="false"
        :scroll-into-view="'channel-' + activeTab"
        class="home-top-bar__rail"
      >
        <view
          class="home-top-bar__tabs"
          role="tablist"
          aria-label="听音频道"
        >
          <view
            v-for="tab in tabs"
            :id="'channel-' + tab.key"
            :key="tab.key"
            class="home-top-bar__tab"
            :class="{ 'home-top-bar__tab--active': tab.key === activeTab }"
            role="tab"
            :tabindex="tab.key === activeTab ? 0 : -1"
            :title="tab.label"
            :aria-label="tab.label"
            :aria-selected="String(tab.key === activeTab)"
            @keydown.left.prevent="stepTab(tab.key, -1)"
            @keydown.right.prevent="stepTab(tab.key, 1)"
            @tap="switchTab(tab.key)"
            @keydown.enter.space.prevent="switchTab(tab.key)"
          >
            {{ tab.shortLabel || tab.label }}
          </view>
        </view>
      </scroll-view>
      <view class="home-top-bar__links">
        <BaseButton
          v-if="hasScope"
          size="small"
          variant="ghost"
          toolbar
          icon="location"
          :title="`选择听音地区，当前${scopeName}`"
          :aria-label="`选择听音地区，当前${scopeName}`"
          aria-haspopup="dialog"
          @click="$emit('choose-scope')"
        />
        <view
          class="home-top-bar__search home-search-entry"
          role="button"
          tabindex="0"
          aria-label="查找词条"
          title="查找词条"
          @tap="toSearch"
          @keydown.enter.space.prevent="toSearch"
        >
          <view
            class="home-top-bar__search-icon"
            aria-hidden="true"
          />
        </view>
        <view class="home-top-bar__share">
          <PublicShareButton :message="homeShareMessage" />
        </view>
      </view>
    </view>
    <view
      v-if="hasScope"
      class="home-top-bar__row"
    >
      <DialectTreeFilterBar
        v-if="treeDialects.length"
        :model-value="treeCode"
        :root="treeRoot"
        :dialects="treeDialects"
        label="听音地区"
        @update:model-value="$emit('choose-prefix', $event)"
      />
      <text
        v-if="browsingPrefix"
        role="status"
        class="home-top-bar__range"
      >
        当前听音范围：{{ scopeName }}，可继续选择下一级。
      </text>
      <BaseButton
        v-if="resetLabel && !treeCode"
        size="small"
        variant="ghost"
        :text="`${scopeName} · ${resetLabel}`"
        @click="$emit('reset-scope')"
      />
    </view>
  </view>
</template>

<script>
import DialectTreeFilterBar from '@/components/DialectTreeFilterBar.vue';
import BaseButton from '@/components/BaseButton.vue';
import { LISTEN_FEED_TABS } from '@/services/listenFeed';
import PublicShareButton from '@/components/PublicShareButton.vue';
import { publicPageShareMessage } from '@/services/contentShare';
import { goSearch, ROUTES } from '@/services/navigation';

export default {
  name: 'HomeTopBar',
  components: { BaseButton, DialectTreeFilterBar, PublicShareButton },
  props: {
    tabs: { type: Array, default: () => LISTEN_FEED_TABS },
    scopeName: { type: String, default: '全部地区' },
    resetLabel: { type: String, default: '' },
    browsingPrefix: Boolean,
    treeRoot: { type: String, default: '' },
    treeCode: { type: String, default: '' },
    treeDialects: { type: Array, default: () => [] },
    localCircles: Boolean,
    activeTab: { type: String, default: 'recommended' },
  },
  emits: ['change', 'choose-scope', 'reset-scope', 'choose-prefix'],
  computed: {
    homeShareMessage() {
      return publicPageShareMessage(ROUTES.home, {}, { activeTab: this.activeTab });
    },
    hasScope() {
      return ['recommended', 'following'].includes(this.activeTab)
        || (this.activeTab === 'circles' && !this.localCircles);
    },
  },
  methods: {
    switchTab(key) { if (key !== this.activeTab) this.$emit('change', key); },
    stepTab(key, step) {
      const index = this.tabs.findIndex((tab) => tab.key === key);
      if (index < 0) return;
      const next = this.tabs[(index + step + this.tabs.length) % this.tabs.length];
      this.switchTab(next.key);
      // #ifdef H5
      this.$nextTick(() => document.getElementById(`channel-${next.key}`)?.focus());
      // #endif
    },
    toSearch() { goSearch(); },
  },
};
</script>

<style scoped>
.home-top-bar {
  min-width: 0;
  padding: calc(var(--header-inset) + 4px) 16px 6px;
  flex: none;
}
.home-top-bar__masthead, .home-top-bar__links {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-1);
}
.home-top-bar__masthead { min-height: 45px; }
.home-top-bar__row { min-width: 0; }
.home-top-bar__range { font-size: var(--font-size-sm); color: var(--text-secondary-color); }
.home-top-bar__row :deep(.dialect-filter) { width: 100%; }
/* #ifdef MP-WEIXIN || MP-XHS */
.home-top-bar__masthead { padding-right: 88px; }
/* #endif */
.home-top-bar__links { flex: none; }
.home-top-bar__share :deep(.page-share) {
  color: inherit;
  font-weight: 700;
  padding-inline: 8px;
}
.home-top-bar__share :deep(.page-share:focus-visible) {
  outline: 2px solid var(--accent-color);
}
.home-top-bar__row :deep(.base-button) { margin: 0; white-space: nowrap; }
.home-top-bar__rail { min-width: 0; flex: 1 1 0; width: 0; white-space: nowrap; }
.home-top-bar__tabs {
  display: inline-flex;
  align-items: center;
  justify-content: space-between;
  min-width: min(100%, 38rem);
  gap: var(--space-2);
}
.home-top-bar__tab {
  flex: none;
  position: relative;
  padding: 12px 0;
  color: var(--text-secondary-color);
  font-size: var(--font-size-base);
  cursor: pointer;
  font-weight: 600;
}
.home-top-bar__tab--active { color: inherit; font-weight: 800; }
.home-top-bar__tab--active::after {
  content: '';
  position: absolute;
  inset: auto 15% 4px;
  height: 3px;
  background: var(--accent-color);
  border-radius: var(--radius-pill);
}
.home-top-bar__search {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 38px;
  height: 38px;
  cursor: pointer;
}
.home-top-bar__search-icon {
  position: relative;
  width: 13px;
  height: 13px;
  border: 2px solid;
  border-radius: 50%;
}
.home-top-bar__search-icon::after {
  content: '';
  position: absolute;
  width: 8px;
  height: 2px;
  bottom: -3px;
  right: -6px;
  background: currentColor;
  transform: rotate(45deg);
}
.home-top-bar__search:focus-visible, .home-top-bar__tab:focus-visible {
  outline: 2px solid var(--accent-color);
  outline-offset: -2px;
}
@media (min-width: 960px) {
  .home-top-bar__masthead, .home-top-bar__row { max-width: 888px; margin-inline: auto; }
}
@media (max-width: 560px) {
  .home-top-bar__tab { font-size: var(--font-size-sm); }
  .home-top-bar__links { gap: 0; }
  .home-top-bar__tabs { gap: 6px; }
  .home-top-bar__share :deep(.page-share) { padding-inline: 4px; }
}
</style>
