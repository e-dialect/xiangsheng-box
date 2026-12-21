<template>
  <view
    class="split"
    :class="{
      'split--wide': split, 'split--focused': focused, 'split--nested': embedded,
      'split--record': frame?.detailTarget?.key === 'record',
      'split--workspace': fullWorkspace,
      'split--collection': collectionWorkspace,
    }"
  >
    <NavigationRail
      v-if="split"
      class="split__rail"
      :active="active"
      :scope-in-page="scopeInPage"
      :inert="inlineRecord ? true : undefined"
    />
    <HomeTabBar
      v-else-if="!embedded"
      :active="currentAxis"
      :inert="inlineRecord ? true : undefined"
    />
    <view
      v-show="!focused && !collectionWorkspace"
      class="split__master"
      :inert="inlineRecord ? true : undefined"
    >
      <slot />
    </view>
    <view
      v-if="(split && !fullWorkspace) || focused"
      class="split__detail"
      :inert="inlineRecord ? true : undefined"
    >
      <DetailHost
        v-if="displayed"
        :key="displayed.token"
        :target="displayed"
        :active="frame.active"
      />
      <scroll-view
        v-else-if="split"
        scroll-y
        class="split__welcome"
      >
        <view class="welcome">
          <view class="welcome__head">
            <view class="welcome__rule" />
            <text class="welcome__title">
              {{ heading }}
            </text>
          </view>
          <DailyEntry
            v-if="active === 'search'"
            :key="dialectId"
            :dialect-id="dialectId"
            dialect-scope="subtree"
          />
          <OfficialShelf
            v-else
            compact
          />
          <view
            v-if="active === 'search' && popular.length"
            class="welcome__related"
          >
            <text class="welcome__label">
              大家在听
            </text>
            <view class="welcome__shortcuts">
              <BaseButton
                v-for="row in popular"
                :key="row.id"
                variant="ghost"
                size="small"
                :text="row.display_writing"
                @click="openEntry(row.id)"
              />
            </view>
          </view>
        </view>
      </scroll-view>
      <DetailHost
        v-if="frame?.detailTarget?.key === 'record' && !inlineRecord"
        :key="frame.detailTarget.token"
        :target="frame.detailTarget"
        :active="frame.active"
      />
    </view>
    <!-- #ifdef H5 -->
    <InlineRecordSheet
      v-if="inlineRecord"
      :key="inlineRecord.token"
      :target="inlineRecord"
      :active="frame.active"
    />
    <!-- #endif -->
  </view>
</template>

<script>
import { axisForPage } from '@/services/axisNavigation';
import { inject, onBeforeUnmount } from 'vue';
import { layoutState, registerPaneFrame, removePaneFrame } from '@/services/layoutState';
import { useDialectCapabilities } from '@/services/dialectCapabilities';
import { goEntryDetail } from '@/services/navigation';
import { popularEntries } from '@/services/entrySearchAssist';
import { pageResults } from '@/services/entryRecording';
import HomeTabBar from './home/HomeTabBar.vue';
import BaseButton from './BaseButton.vue';
import DailyEntry from './DailyEntry.vue';
import OfficialShelf from './collections/OfficialShelf.vue';
import NavigationRail from './NavigationRail.vue';
import DetailHost from './layout/DetailHost.vue';
// #ifdef H5
import InlineRecordSheet from './layout/InlineRecordSheet.vue';
// #endif

export default {
  name: 'DualPaneFrame',
  components: {
    BaseButton,
    DailyEntry,
    OfficialShelf,
    NavigationRail,
    HomeTabBar,
    DetailHost,
    // #ifdef H5
    InlineRecordSheet,
    // #endif
  },
  props: { active: { type: String, required: true } },
  setup(props) {
    const embedded = Boolean(inject('detailPane', null));
    const frame = embedded ? null : registerPaneFrame(props.active);
    const caps = useDialectCapabilities();
    onBeforeUnmount(() => { if (frame) removePaneFrame(frame); });
    return {
      frame, embedded, caps, layoutState,
    };
  },
  data: () => ({ popular: [] }),
  computed: {
    split() { return !this.embedded && this.layoutState.isSplitView; },
    scopeInPage() {
      return !this.focused && !this.collectionWorkspace && ['search', 'listen'].includes(this.active);
    },
    fullWorkspace() {
      return this.split && !this.frame?.detailTarget && ['me', 'record'].includes(this.active);
    },
    collectionWorkspace() {
      return this.split && this.layoutState.width >= 768 && this.displayed?.key === 'collection';
    },
    inlineRecord() {
      const target = this.frame?.detailTarget;
      return target?.inlineRecord ? target : null;
    },
    focused() { return !this.split && !this.inlineRecord && Boolean(this.frame?.detailTarget); },
    currentAxis() {
      return this.focused ? axisForPage(this.frame.detailTarget.path) : this.active;
    },
    displayed() {
      const target = this.frame?.detailTarget;
      if (target?.key !== 'record') return target;
      return this.frame.previous[this.frame.previous.length - 1];
    },
    heading() {
      return {
        search: '今天读什么', listen: '从一段乡音，找到一个词', me: '翻翻集盒', record: '挑个词来录',
      }[this.active];
    },
    dialectId() { return this.caps.dialect?.id || ''; },
    showPopular() { return this.split && this.active === 'search' && !this.displayed; },
  },
  watch: {
    showPopular: {
      immediate: true,
      async handler(show) {
        if (!show || this.popular.length) return;
        try {
          this.popular = pageResults(await popularEntries())
            .filter((row) => row.display_writing).slice(0, 8);
        } catch { /* Daily entry and the list are independent. */ }
      },
    },
  },
  methods: {
    openEntry(id) { goEntryDetail(id); },
  },
};
</script>

<style scoped>
.split {
  width: 100%;
  box-sizing: border-box;
  min-width: 0;
  padding-inline: env(safe-area-inset-left) env(safe-area-inset-right);
  background: var(--page-color);
  color: var(--text-color);
  height: 100vh;
  height: 100dvh;
}
.split--nested { padding-inline: 0; }
/* #ifndef H5 */
.split--focused .split__detail {
  height: calc(100% - clamp(56px, 112rpx, 64px) - 1px - env(safe-area-inset-bottom));
}
/* #endif */
.split__master, .split__detail { min-width: 0; height: 100%; position: relative; }
.split__detail { overflow: hidden; }
.split__welcome { height: 100%; }
.split--wide {
  display: grid;
  grid-template-columns: 72px minmax(310px, 42fr) 16px minmax(340px, 58fr);
  grid-template-rows: minmax(0,1fr);
}
.split--wide .split__master { grid-column: 2; border-right: 1px solid var(--border-color); }
.split--wide .split__detail { grid-column: 4; }
.split--wide.split--collection .split__detail { grid-column: 2 / -1; }
.split--workspace .split__master { grid-column: 2 / -1; border-right: 0; }
@media (min-width: 560px) and (max-width: 767px) {
  .split:not(.split--wide):not(.split--nested) .split__master {
    max-width: 640px;
    margin-inline: auto;
  }
}
.welcome {
  display: grid;
  gap: 21px;
  max-width: 790px;
  margin-inline: auto;
  padding: 38px clamp(18px,4vw,65px);
  grid-template-columns: minmax(0,1fr);
}
.welcome__head { display: flex; align-items: center; gap: 12px; }
.welcome__title {
  font: 700 calc(var(--font-size-xl) * 1.38)/1.4 'Songti SC', STSong, serif;
  letter-spacing: .04em;
  color: var(--text-color);
}
.welcome__rule { width: 5px; height: 24px; border-radius: 5px; background: var(--accent-color); }
.welcome__shortcuts { display: flex; align-items: center; gap: 9px; flex-wrap: wrap; }
.welcome__label { font-size: var(--font-size-base); font-weight: 700; }
.welcome__related { display: grid; gap: 10px; }
@media (max-width: 767px) {
  .split--wide { grid-template-columns: 58px minmax(0, 47fr) 8px minmax(0, 53fr); }
  .welcome { padding: 22px 10px; gap: 14px; }
  .welcome__title { font-size: var(--font-size-xl); }
}
@media (min-width: 1200px) {
  .split--wide { grid-template-columns: 188px 380px 16px minmax(0,1fr); }
}
</style>
