<template>
  <DualPaneFrame
    active="listen"
    :style="outfitVars"
    :class="['accent-' + accent, 'theme-' + theme, 'font-' + fontSize]"
  >
    <view
      class="immersive-shell home-page"
      :style="outfitVars"
      :class="[`accent-${accent}`, `theme-${theme}`]"
    >
      <view
        class="home-page__grain"
        aria-hidden="true"
      />

      <HomeTopBar
        class="home-page__top"
        :active-tab="activeTab"
        :tabs="channels"
        :scope-name="selectedScope?.name || defaultScopeName"
        :reset-label="selectedScope ? `回到${defaultScopeName}` : ''"
        :tree-code="treeCode"
        :tree-root="treeRoot"
        :browsing-prefix="!!treeCursor"
        :tree-dialects="treeDialects"
        :local-circles="localCircles"
        @choose-prefix="choosePrefix"
        @choose-scope="openScopePicker"
        @reset-scope="selectScope(null)"
        @change="switchTab"
      />

      <view
        class="home-page__body"
        :class="{ 'home-page__body--wide': layoutState.isSplitView }"
      >
        <!-- 已访问过的 tab 保持挂载（v-if 常驻），v-show 切换可见性：
           切回已加载的 tab 不重请求、不闪烁；首次进入仍走原加载流程 -->
        <HomeFeed
          v-if="listenAvailable && isTabAlive('following')"
          v-show="activeTab === 'following'"
          :key="`following-${feedRevision}`"
          :listen-scope="selectedScope"
          class="home-page__feed"
          tab="following"
          @reset-scope="selectScope(null)"
          @listen-all="switchTab('recommended')"
        />
        <HomeFeed
          v-if="listenAvailable && isTabAlive('recommended')"
          v-show="activeTab === 'recommended'"
          :key="`recommended-${feedRevision}`"
          :listen-scope="selectedScope"
          class="home-page__feed"
          tab="recommended"
          :show-article="caps.hasArticleRead && activeTab === 'recommended'"
          @reset-scope="selectScope(null)"
        />
        <scroll-view
          v-if="!isFeed"
          :key="activeTab + '-' + feedRevision"
          scroll-y
          class="home-page__stream"
        >
          <view class="home-page__paper">
            <PhraseStream v-if="activeTab === 'phrase'" />
            <ArticleStream
              v-else-if="activeTab === 'articles'"
              @open="goArticleDetail"
            />
            <CircleStream
              v-else-if="activeTab === 'circles'"
              :scope="localCircles ? null : selectedScope"
              :scope-name="circleScopeName"
              :local-circles="localCircles"
            />
            <ListenChallenge v-else-if="activeTab === 'challenge'" />
          </view>
        </scroll-view>
        <view
          v-if="!listenAvailable && isFeed"
          class="home-page__unavailable"
          data-feed-state="maintenance"
        >
          <text class="home-page__unavailable-kicker">
            听音暂歇
          </text>
          <text class="home-page__unavailable-title">
            录音流正在维护
          </text>
          <text class="home-page__unavailable-copy">
            查词条和个人资料仍可正常使用，已保存的内容也不会受影响。
          </text>
          <BaseButton
            variant="light"
            text="先去查词条"
            @click="goSearch"
          />
        </view>
      </view>

      <DialectSelector
        v-if="scopePickerVisible"
        v-model:visible="scopePickerVisible"
        title="听哪里的话"
        :dialects="stationDialects"
        :default-dialect="pickerDefault"
        :value="selectedScope?.id || ''"
        :owner-scope="scopeOwner"
        @change="selectScope($event.dialect)"
      />
    </view>
  </DualPaneFrame>
</template>

<script>
import DualPaneFrame from '@/components/DualPaneFrame.vue';
import BaseButton from '@/components/BaseButton.vue';
import ArticleStream from '@/components/home/ArticleStream.vue';
import CircleStream from '@/components/home/CircleStream.vue';
// #ifdef H5
import { defineAsyncComponent } from 'vue';
// #endif
// #ifndef H5
import ListenChallenge from '@/components/home/ListenChallenge.vue';
// #endif
import PhraseStream from '@/components/home/PhraseStream.vue';
import { localChallengeAvailable } from '@/utils/challengeScope';
import { browsingCode, useDialectCapabilities } from '@/services/dialectCapabilities';
import HomeFeed from '@/components/home/RecordingFeed.vue';
import HomeTopBar from '@/components/home/HomeTopBar.vue';
import DialectSelector from '@/components/DialectSelector.vue';
import { membershipSession } from '@/services/circleMembership';
import { listAllDialects } from '@/services/guantou';
import { notify } from '@/services/feedback';
import { layoutState, paneShareMessage } from '@/services/layoutState';
import { defaultContentShareMessage } from '@/services/contentShare';
import {
  LISTEN_FEED_TABS, defaultListenName, listenScopeKey, listenTreeDialects, readListenScope,
  saveListenScope, stationListenDialects,
} from '@/services/listenFeed';
import {
  CAPABILITIES,
  ensureCapability,
  isCapabilityEnabled,
} from '@/services/capabilities';
import { stopAudio } from '@/utils/audio';
import {
  getAccentPreference,
  getFontSizePreference,
  paintNativeChrome,
  resolveTheme,
} from '@/services/theme';
import { hydrateOutfitStyle } from '@/services/themeCenter';
import { getAppliedOutfitVars } from '@/services/themeSchema';
import { PRODUCT_EVENTS, trackProductEvent } from '@/services/productAnalytics';
import { goArticleDetail, goSearch } from '@/services/navigation';
import { hasStationDialect, productProfile } from '@/services/productProfile';

/* 常驻 feed 数量上限：只保留最近访问的 2 个 tab，超出者从头部卸载，
 * 回访时按首次进入的懒加载流程重建，限制内存与并发请求 */
const MAX_ALIVE_TABS = 2;

export default {
  components: {
    DualPaneFrame,
    BaseButton,
    ArticleStream,
    CircleStream,
    // #ifdef H5
    ...{
      ListenChallenge: defineAsyncComponent(() => import('@/components/home/ListenChallenge.vue')),
    },
    // #endif
    // #ifndef H5
    ListenChallenge,
    // #endif
    PhraseStream,
    DialectSelector,
    HomeFeed,
    HomeTopBar,
  },
  setup() { return { caps: useDialectCapabilities(), layoutState }; },
  data() {
    return {
      theme: resolveTheme(),
      fontSize: getFontSizePreference(),
      activeTab: 'recommended',
      selectedScope: readListenScope(),
      scopeOwner: listenScopeKey(),
      scopeGeneration: 0,
      treeCursor: '',
      scopePickerVisible: false,
      dialects: [],
      /* 已挂载的 feed tab：访问过即常驻，切回不重建不重请求 */
      visitedTabs: [],
      feedRevision: 0,
      accent: getAccentPreference(),
      outfitVars: {},
      listenAvailable: isCapabilityEnabled(CAPABILITIES.LISTEN_FEED),
    };
  },
  computed: {
    channels() {
      const { caps } = this;
      const available = {
        recommended: true,
        following: true,
        circles: true,
        phrase: caps.hasHeritage,
        articles: caps.hasArticleRead,
        challenge: caps.hasAccents || caps.hasSelfTest || caps.hasHeritage
          || localChallengeAvailable(caps, browsingCode.value, productProfile.default_dialect),
      };
      return LISTEN_FEED_TABS.filter((tab) => available[tab.key]);
    },
    isFeed() { return ['recommended', 'following'].includes(this.activeTab); },
    // Regional directories stay at the station root when the feed narrows.
    localCircles: hasStationDialect,
    circleScopeName() {
      return this.localCircles ? this.defaultScopeName
        : this.selectedScope?.name || this.defaultScopeName;
    },
    defaultScopeName: defaultListenName,
    currentScopeOwner: listenScopeKey,
    stationDialects() { return stationListenDialects(this.dialects); },
    treeDialects() { return listenTreeDialects(this.stationDialects); },
    treeRoot() { return this.localCircles ? productProfile.default_dialect : ''; },
    treeCode() {
      if (this.treeCursor) return this.treeCursor;
      if (this.selectedScope) {
        const selected = this.treeDialects.find((row) => row.id === this.selectedScope.id);
        return selected?.qualified_code || '';
      }
      return '';
    },
    pickerDefault() {
      // An empty object also suppresses the selector's personal accent shortcut.
      const code = productProfile.default_dialect;
      return this.stationDialects.find((node) => node.qualified_code === code) || {};
    },
  },
  watch: {
    currentScopeOwner() { this.syncListenScope(); },
    channels(rows) {
      if (!this.isFeed && !rows.some((row) => row.key === this.activeTab)) {
        this.switchTab('recommended');
      }
    },
  },
  created() {
    /* 默认 tab 直接标记已访问，保持首次加载行为不变 */
    this.ensureTabVisited(this.activeTab);
    /* 记录首次可见时的登录态指纹（非响应式），供 onShow 比对 */
    this.feedSession = membershipSession();
    this.loadScopeCatalog();
    this.listenAvailable = ensureCapability(CAPABILITIES.LISTEN_FEED, 'listen');
    if (this.listenAvailable) this.trackListenView(this.activeTab);
  },
  mounted() {
    uni.$on('theme-change', this.handleThemeChange);
    this.syncChrome();
  },
  beforeUnmount() {
    this.scopeGeneration += 1;
    uni.$off('theme-change', this.handleThemeChange);
  },
  onShow() {
    this.syncChrome();
    this.syncListenScope();
  },
  onHide() {
    stopAudio();
  },
  onUnload() {
    uni.$off('theme-change', this.handleThemeChange);
    stopAudio();
  },
  // #ifdef MP-WEIXIN || MP-XHS || MP-QQ
  onShareAppMessage() {
    const card = paneShareMessage();
    if (card) return card;
    const { title, path } = defaultContentShareMessage();
    return { title, path };
  },
  // #endif
  // #ifdef MP-WEIXIN
  onShareTimeline() {
    const card = paneShareMessage();
    if (card) return card;
    const { title } = defaultContentShareMessage();
    return { title, query: '' };
  },
  // #endif
  methods: {
    goSearch,
    goArticleDetail,
    syncListenScope() {
      const account = membershipSession();
      const scope = readListenScope();
      if (account !== this.feedSession || listenScopeKey() !== this.scopeOwner) {
        this.feedSession = account;
        this.scopePickerVisible = false;
        this.scopeOwner = listenScopeKey();
        this.dialects = [];
        this.loadScopeCatalog();
        this.activeTab = 'recommended';
        this.refreshScope(scope);
      } else if (scope?.id !== this.selectedScope?.id) {
        this.refreshScope(scope);
      }
    },
    handleThemeChange(theme) {
      this.accent = theme?.accent || getAccentPreference();
      this.fontSize = theme?.fontSize || getFontSizePreference();
      this.syncOutfitVars();
      this.theme = theme?.resolved || resolveTheme();
    },
    syncChrome() {
      hydrateOutfitStyle();
      this.accent = getAccentPreference();
      this.fontSize = getFontSizePreference();
      this.syncOutfitVars();
      this.theme = resolveTheme();
      paintNativeChrome({ resolved: this.theme, accent: this.accent });
    },
    syncOutfitVars() {
      this.outfitVars = getAppliedOutfitVars(true);
    },
    loadScopeCatalog() {
      this.scopeGeneration += 1;
      const generation = this.scopeGeneration;
      const account = membershipSession();
      const owner = listenScopeKey();
      const current = () => generation === this.scopeGeneration
        && account === membershipSession() && owner === listenScopeKey();
      // This speculative load must not toast over another page. The explicit
      // scope picker reports its own failure and the user can retry there.
      this.scopeRequest = listAllDialects(current, { silent: true }).then((rows) => {
        if (current()) this.dialects = rows;
        return current();
      }).catch(() => {
        if (current()) this.scopeRequest = null;
        return false;
      });
      return this.scopeRequest;
    },
    async openScopePicker() {
      const account = membershipSession();
      const owner = listenScopeKey();
      if (!this.dialects.length) {
        const request = this.scopeRequest || this.loadScopeCatalog();
        const generation = this.scopeGeneration;
        const ok = await request;
        if (generation !== this.scopeGeneration) return;
        if (account !== membershipSession() || owner !== listenScopeKey()) return;
        if (!ok) {
          notify({ title: '地区列表加载失败，请重试' });
          return;
        }
      }
      this.scopePickerVisible = true;
    },
    choosePrefix(code) {
      if (!code || (this.localCircles && code === productProfile.default_dialect)) {
        this.selectScope(null);
        return;
      }
      const row = this.treeDialects.find((item) => item.qualified_code === code);
      if (row) this.selectScope(row);
      else if (this.treeDialects.some((item) => item.qualified_code.startsWith(`${code}.`))) {
        // An intermediate breadcrumb may have no backend ID. Browse its
        // children, keeping the actual feed on the last selectable scope.
        this.treeCursor = code;
      }
    },
    selectScope(dialect) {
      if (this.feedSession !== membershipSession() || this.scopeOwner !== listenScopeKey()) return;
      if (dialect && !this.stationDialects.some((item) => item.id === dialect.id)) return;
      saveListenScope(dialect);
      this.scopePickerVisible = false;
      this.refreshScope(readListenScope());
    },
    refreshScope(scope) {
      this.treeCursor = '';
      stopAudio();
      this.selectedScope = scope;
      this.visitedTabs = [this.activeTab];
      this.feedRevision += 1;
    },
    isTabAlive(tab) {
      return this.visitedTabs.includes(tab);
    },
    /* 访问过的 tab 移入队尾（最近访问），超出上限时从队头卸载最旧者 */
    ensureTabVisited(tab) {
      const index = this.visitedTabs.indexOf(tab);
      if (index >= 0) {
        this.visitedTabs.splice(index, 1);
      }
      this.visitedTabs.push(tab);
      if (this.visitedTabs.length > MAX_ALIVE_TABS) {
        this.visitedTabs.splice(0, this.visitedTabs.length - MAX_ALIVE_TABS);
      }
    },
    switchTab(tab) {
      if (tab === this.activeTab) return;
      stopAudio();
      if (['recommended', 'following'].includes(tab)) this.ensureTabVisited(tab);
      this.activeTab = tab;
      if (this.isFeed) this.trackListenView(tab);
    },
    trackListenView(tab) {
      trackProductEvent(PRODUCT_EVENTS.LISTEN_FEED_VIEW, {
        surface: 'listen',
        result: 'view',
        metadata: { tab },
      });
    },
  },
};
</script>

<style scoped>
.home-page {
  position: relative;
  width: 100%;
  height: 100vh;
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  overflow: hidden;
  letter-spacing: var(--dress-letter-spacing, 0em);
  background: var(--page-color);
  color: var(--text-color);
}

/* 细颗粒肌理 */
.home-page__grain {
  position: absolute;
  inset: 0;
  pointer-events: none;
  opacity: var(--dress-grain-opacity, 0);
  background-image: var(--dress-grain-image, var(--grain-dot));
  background-size: var(--dress-grain-size, 46rpx 46rpx);
}

.home-page__top {
  position: relative;
  background: var(--dress-nav-bar-background, var(--page-color));
  color: var(--dress-nav-bar-color, var(--text-color));
  border-bottom: 1px solid var(--dress-nav-bar-border-color, var(--border-color));
  z-index: 10;
}

.home-page__body {
  position: relative;
  z-index: 5;
  flex: 1;
  min-height: 0;
  display: flex;
  flex-direction: column;
  padding-bottom: calc(clamp(56px, 112rpx, 64px) + 1px + env(safe-area-inset-bottom));
}

.home-page__stream { height: 100%; min-height: 0; }
.home-page__paper {
  color: var(--text-color);
  background: var(--page-color);
  padding: var(--space-3);
  margin: 0 var(--space-3) var(--space-4);
  border-radius: var(--radius-lg);
}
.home-page__unavailable {
  width: calc(100% - 80rpx);
  margin: auto 40rpx;
  padding: 48rpx 40rpx;
  border: 1rpx solid var(--immersive-border-color);
  border-radius: var(--radius-lg);
  box-sizing: border-box;
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 18rpx;
  background: var(--immersive-surface-color);
  color: var(--on-immersive-color);
}

.home-page__unavailable-kicker {
  color: var(--immersive-accent-color);
  font-size: 20rpx;
  font-weight: 800;
  letter-spacing: 3rpx;
}

.home-page__unavailable-title {
  font-family: STSong, SimSun, serif;
  font-size: 36rpx;
  font-weight: 900;
}

.home-page__unavailable-copy {
  margin-bottom: 6rpx;
  color: var(--on-immersive-muted-color);
  font-size: 25rpx;
  line-height: 1.7;
}

/* feed 首次挂载淡入；已访问的 tab 经 v-show 切换不再重播，避免闪烁 */
.home-page__feed {
  animation: home-feed-enter 0.2s ease-out;
}

.home-page__feed :deep(.recording-card) {
  border-color: var(--immersive-border-color);
  background: var(--immersive-surface-color);
  box-shadow: none;
}

@keyframes home-feed-enter {
  from {
    opacity: 0;
  }

  to {
    opacity: 1;
  }
}

@media (prefers-reduced-motion: reduce) {
  .home-page__feed {
    animation: none;
  }
}

/* #ifdef H5 */
.home-page {
  height: 100dvh;
}

@media screen and (min-width: 960px) {
  .home-page__body {
    box-sizing: border-box;
    width: 100%;
    max-width: 920px;
    margin-inline: auto;
  }
}

@media screen and (min-width: 600px) and (max-height: 500px) and (orientation: landscape) {
  .home-page__body {
    padding-bottom: calc(64px + env(safe-area-inset-bottom));
  }

  .home-page__unavailable {
    width: calc(100% - 48px);
    margin: auto 24px;
    padding: 20px 28px;
    gap: 8px;
  }

  .home-page__unavailable-kicker {
    font-size: 12px;
    letter-spacing: 2px;
  }

  .home-page__unavailable-title {
    font-size: 22px;
  }

  .home-page__unavailable-copy {
    margin-bottom: 0;
    font-size: 14px;
    line-height: 1.4;
  }
}
/* #endif */
.home-page__body--wide { width: 100%; max-width: none; padding-bottom: 0; }

/* #ifdef H5 */
/* 横屏分栏时，列表仍是窄栏。让操作按钮单独占行，避免说明被挤成竖排。 */
@media screen and (max-height: 500px) and (orientation: landscape) {
  .home-page__body--wide :deep(.recording-feed__state:not(.recording-feed__state--loading)) {
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: auto;
    gap: 6px;
    margin: 0 12px;
    padding: 10px 12px;
  }

  .home-page__body--wide :deep(.recording-feed__state[data-feed-state] .base-button) {
    grid-area: auto;
  }
}
/* #endif */
</style>
