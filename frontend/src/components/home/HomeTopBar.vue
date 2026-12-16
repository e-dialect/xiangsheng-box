<template>
  <view
    class="home-top-bar"
    :class="{ 'home-top-bar--search-first': searchFirst }"
  >
    <view class="home-top-bar__row">
      <view class="home-top-bar__scope">
        <BaseButton
          size="small"
          variant="light"
          :text="`听哪里 · ${scopeName}`"
          :loading="scopeLoading"
          @click="$emit('choose-scope')"
        />
        <BaseButton
          v-if="resetLabel"
          size="extra-small"
          variant="light"
          :text="resetLabel"
          @click="$emit('reset-scope')"
        />
      </view>
      <!-- 中间内容 tab -->
      <view
        class="home-top-bar__tabs"
        role="tablist"
      >
        <view
          v-for="tab in LISTEN_FEED_TABS"
          :key="tab.key"
          class="home-top-bar__tab"
          :class="{ 'home-top-bar__tab--active': tab.key === activeTab }"
          role="tab"
          tabindex="0"
          :aria-selected="tab.key === activeTab ? 'true' : 'false'"
          @tap="switchTab(tab.key)"
          @keydown.enter.space.prevent="switchTab(tab.key)"
        >
          {{ tab.label }}
        </view>
        <!-- 单一滑动指示器：均分槽位下按激活索引滑动 -->
        <view
          class="home-top-bar__indicator"
          aria-hidden="true"
          :style="indicatorStyle"
        />
      </view>

      <BaseButton
        class="home-top-bar__circle"
        size="small"
        variant="light"
        text="方言圈"
        @click="toCircles"
      />
      <!-- 右侧搜索 -->
      <view
        v-if="!searchFirst"
        class="home-top-bar__search home-search-entry"
        role="button"
        aria-label="查找词条"
        @tap="toSearch"
      >
        <view
          class="home-top-bar__search-icon"
          aria-hidden="true"
        />
      </view>
    </view>

    <view class="home-top-bar__masthead">
      <ProductBrand
        class="home-top-bar__brand"
        immersive
        switchable
      />
      <view
        v-if="searchFirst"
        class="home-top-bar__links"
      >
        <BaseButton
          size="small"
          variant="light"
          text="各地说法"
          @click="openPage(ROUTES.concepts)"
        />
        <BaseButton
          size="small"
          variant="light"
          text="更多工具"
          @click="openPage(ROUTES.heritage, { section: 'tools' })"
        />
        <PublicShareButton :message="homeShareMessage" />
      </view>
    </view>
    <ProductHighlights class="home-top-bar__highlights" />
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import { LISTEN_FEED_TABS } from '@/services/listenFeed';
import ProductBrand from '@/components/ProductBrand.vue';
import ProductHighlights from '@/components/home/ProductHighlights.vue';
import PublicShareButton from '@/components/PublicShareButton.vue';
import { defaultContentShareMessage } from '@/services/contentShare';
import {
  goCircleList, goSearch, openPage, ROUTES,
} from '@/services/navigation';

export default {
  name: 'HomeTopBar',
  components: {
    BaseButton, ProductBrand, ProductHighlights, PublicShareButton,
  },
  props: {
    searchFirst: Boolean,
    scopeName: { type: String, default: '全部地区' },
    resetLabel: { type: String, default: '' },
    scopeLoading: Boolean,
    activeTab: {
      type: String,
      default: 'recommended',
    },
  },
  emits: ['change', 'choose-scope', 'reset-scope'],
  data() {
    return {
      LISTEN_FEED_TABS,
      ROUTES,
    };
  },
  computed: {
    homeShareMessage: defaultContentShareMessage,
    activeTabIndex() {
      const index = LISTEN_FEED_TABS.findIndex((tab) => tab.key === this.activeTab);
      return index < 0 ? 0 : index;
    },
    /* 指示器槽位宽为容器的一份，translateX 百分比相对自身宽度，
     * 故 index * 100% 恰好落在第 index 个槽位 */
    indicatorStyle() {
      return { width: `${100 / LISTEN_FEED_TABS.length}%`, transform: `translateX(${this.activeTabIndex * 100}%)` };
    },
  },
  methods: {
    openPage,
    switchTab(key) {
      if (key !== this.activeTab) {
        this.$emit('change', key);
      }
    },
    toCircles() {
      goCircleList();
    },
    toSearch() {
      goSearch();
    },
  },
};
</script>

<style scoped>
.home-top-bar {
  padding: 12rpx 24rpx 0;
}

.home-top-bar__row {
  display: flex;
  align-items: center;
  gap: 12rpx;
}

.home-top-bar--search-first {
  display: flex;
  flex-direction: column;
  gap: var(--space-1);
}

.home-top-bar--search-first .home-top-bar__masthead {
  order: -2;
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 0 8rpx;
}

.home-top-bar__links {
  display: flex;
  align-items: center;
  margin-inline-start: auto;
  gap: 8rpx;
}

.home-top-bar__links :deep(.base-button) {
  margin: 0;
  padding-inline: 8rpx;
  border: 0;
  background: transparent;
  color: var(--on-immersive-color);
  box-shadow: none;
}

.home-top-bar__links :deep(.t-button) {
  background: transparent;
  color: inherit;
}

.home-top-bar__links :deep(.t-button::after) {
  border: 0;
}

.home-top-bar--search-first .home-top-bar__highlights {
  order: -1;
}

.home-top-bar__scope {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4rpx;
  max-width: 45%;
}

.home-top-bar__scope :deep(.base-button),
.home-top-bar__circle {
  margin: 0;
  max-width: 100%;
}

/* ---------- tab ---------- */
.home-top-bar__tabs {
  flex: 1;
  min-width: 0;
  position: relative;
  display: flex;
  align-items: center;
}

.home-top-bar__tab {
  flex: 1;
  min-width: 0;
  text-align: center;
  padding: 12rpx 4rpx;
  color: var(--on-immersive-muted-color);
  font-size: var(--font-size-base);
  font-weight: 500;
  letter-spacing: 2rpx;
  /* 字号平滑过渡；字重插值在多数字体上不可靠，保持瞬切保双端一致 */
  transition: color 0.25s ease, font-size 0.25s ease;
}

.home-top-bar__tab--active {
  color: var(--on-immersive-color);
  font-size: var(--font-size-lg);
  font-weight: 900;
}

/* 单一滑动下划线指示器：宽度为一个均分槽位，
 * 实际短线由 ::after 渲染并槽内居中，视觉与原下划线一致 */
.home-top-bar__indicator {
  position: absolute;
  left: 0;
  bottom: 0;

  height: 6rpx;
  transition: transform 0.25s ease;
}

.home-top-bar__indicator::after {
  content: '';
  display: block;
  width: 36rpx;
  height: 6rpx;
  margin: 0 auto;
  border-radius: 999rpx;
  background: var(--immersive-accent-color);
  box-shadow: 0 0 12rpx var(--immersive-glow-color);
}

@media (prefers-reduced-motion: reduce) {
  .home-top-bar__tab,
  .home-top-bar__indicator {
    transition: none;
  }
}

/* ---------- 搜索 ---------- */
.home-top-bar__search {
  flex: 0 0 auto;
  width: 64rpx;
  height: 64rpx;
  display: flex;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  transition: background-color 0.2s ease;
}

.home-top-bar__search:active {
  background: var(--immersive-surface-color);
}

/* 纯 CSS 放大镜 */
.home-top-bar__search-icon {
  position: relative;
  width: 34rpx;
  height: 34rpx;
}

.home-top-bar__search-icon::before {
  content: '';
  position: absolute;
  left: 0;
  top: 0;
  width: 24rpx;
  height: 24rpx;
  border: 4rpx solid var(--on-immersive-color);
  border-radius: 50%;
  box-sizing: border-box;
}

.home-top-bar__search-icon::after {
  content: '';
  position: absolute;
  right: 0;
  bottom: 2rpx;
  width: 12rpx;
  height: 4rpx;
  border-radius: 2rpx;
  background: var(--on-immersive-color);
  transform: rotate(45deg);
}

/* ---------- 品牌小标 ----------
 * faint（0.36）对比度过弱，顶栏文本改用次级令牌保证可读 */
.home-top-bar__brand {
  margin-top: 6rpx;
  text-align: center;
  color: var(--on-immersive-muted-color);
  font-size: 18rpx;
  letter-spacing: 6rpx;
}

.home-top-bar__brand[data-profile='pxm'] {
  color: var(--on-immersive-color);
  margin-top: 0;
  font-size: 32rpx;
  font-weight: 900;
  letter-spacing: 5rpx;
}

/* #ifdef H5 */
@media screen and (min-width: 600px) and (max-height: 500px) and (orientation: landscape) {
  .home-top-bar {
    position: relative;
    display: grid;
    grid-template-columns: minmax(0, 3fr) minmax(0, 2fr) auto;
    align-items: center;
    gap: 10px;
    padding: 4px 20px 0;
  }

  .home-top-bar__row {
    min-width: 0;
    gap: 6px;
  }

  .home-top-bar__entry,
  .home-top-bar__search {
    width: 44px;
    height: 44px;
  }

  .home-top-bar__tab {
    padding: 5px 4px;
    font-size: 15px;
  }

  .home-top-bar__tab--active {
    font-size: 17px;
  }

  .home-top-bar__brand {
    display: grid;
    justify-content: stretch;
    justify-items: end;
    min-width: 0;
    row-gap: 2px;
    margin-top: 0;
    font-size: 10px;
    line-height: 1;
    letter-spacing: 0;
  }

  .home-top-bar__brand[data-profile='pxm'] {
    font-size: 16px;
  }

  .home-top-bar__brand :deep(.product-brand__identity),
  .home-top-bar__brand :deep(.product-brand__switch) {
    flex-wrap: nowrap;
    max-width: 100%;
    overflow-x: auto;
    white-space: nowrap;
  }

  .home-top-bar__brand :deep(.product-brand__switch-action) {
    flex: 0 0 auto;
  }

  .home-top-bar--search-first {
    grid-template-columns: minmax(200px, 0.85fr) minmax(0, 1fr) minmax(330px, 1.5fr);
    gap: 8px;
    padding: 4px 12px;
  }

  .home-top-bar--search-first .home-top-bar__masthead {
    justify-content: center;
    gap: 2px;
  }

  .home-top-bar--search-first .home-top-bar__brand {
    display: flex;
    flex-wrap: nowrap;
    align-items: center;
    justify-content: center;
    max-width: 100%;
    gap: 4px;
    font-size: 14px;
  }

  .home-top-bar--search-first .home-top-bar__brand :deep(.product-brand__name) {
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .home-top-bar--search-first .home-top-bar__links {
    gap: 4px;
    margin-inline: auto;
  }

  .home-top-bar--search-first .home-top-bar__links :deep(.base-button) {
    min-height: 30px;
    height: 30px;
    padding-inline: 5px;
    font-size: 13px;
  }

  .home-top-bar--search-first .home-top-bar__tab {
    padding-inline: 0;
    white-space: nowrap;
    letter-spacing: 0;
    font-size: 14px;
  }

  .home-top-bar--search-first .home-top-bar__row :deep(.base-button) {
    padding-inline: 8px;
    font-size: 14px;
  }
}

@media screen and (min-width: 600px) and (max-width: 754px)
  and (max-height: 500px) and (orientation: landscape) {
  .home-top-bar--search-first {
    grid-template-columns: minmax(205px, auto) 1fr;
  }

  .home-top-bar--search-first .home-top-bar__highlights {
    display: none;
  }
}
/* #endif */
</style>
