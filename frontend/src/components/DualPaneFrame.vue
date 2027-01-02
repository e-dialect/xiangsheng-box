<template>
  <view
    class="split"
    :class="{
      'split--wide': split, 'split--focused': focused, 'split--nested': embedded,
      'split--record': frame?.detailTarget?.key === 'record',
    }"
  >
    <NavigationRail
      v-if="split"
      class="split__rail"
      :active="active"
      :scope-in-page="scopeInPage"
      :inert="modalRecord ? true : undefined"
    />
    <HomeTabBar
      v-else-if="!embedded"
      :active="currentAxis"
      :inert="modalRecord ? true : undefined"
    />
    <view
      v-show="!focused"
      class="split__master"
      :inert="modalRecord || (inlineRecord && captureBusy) ? true : undefined"
    >
      <slot />
    </view>
    <view
      v-if="split || focused"
      v-show="!inlineRecord"
      class="split__detail"
      :inert="modalRecord ? true : undefined"
    >
      <template v-if="displayed">
        <!-- #ifdef H5 -->
        <DetailHost
          v-for="pane in readerPanes"
          v-show="pane.token === displayed.token"
          :key="pane.token"
          :target="pane"
          :active="frame.active && pane.token === frame.detailTarget.token"
        />
        <!-- #endif -->
        <!-- #ifndef H5 -->
        <DetailHost
          :key="displayed.token"
          :target="displayed"
          :active="frame.active"
        />
        <!-- #endif -->
      </template>
      <slot
        v-else-if="split && hasCompanion"
        name="companion"
      />
      <scroll-view
        v-else-if="split && !inlineRecord"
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
            :compact="active !== 'me'"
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
      :docked="split"
      :target="inlineRecord"
      :active="frame.active"
      @capture-busy="captureBusy = $event"
    />
    <!-- #endif -->
  </view>
</template>

<script>
import { axisForPage } from '@/services/axisNavigation';
import { inject, onBeforeUnmount } from 'vue';
import {
  keepsToolState, layoutState, registerPaneFrame, removePaneFrame,
} from '@/services/layoutState';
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
  props: {
    active: { type: String, required: true },
    hasCompanion: Boolean,
  },
  setup(props) {
    const embedded = Boolean(inject('detailPane', null));
    const frame = embedded ? null : registerPaneFrame(props.active);
    const caps = useDialectCapabilities();
    onBeforeUnmount(() => { if (frame) removePaneFrame(frame); });
    return {
      frame, embedded, caps, layoutState,
    };
  },
  data: () => ({ popular: [], captureBusy: false }),
  computed: {
    split() { return !this.embedded && this.layoutState.isSplitView; },
    scopeInPage() {
      return !this.focused && (this.active === 'listen'
        || (this.active === 'search' && this.layoutState.width < 1200));
    },
    modalRecord() { return Boolean(this.inlineRecord && !this.split); },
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
    // #ifdef H5
    readerPanes() {
      // Keep the user's working context in its original component while
      // reading a match. Hidden tools receive onHide (stop audio/capture);
      // neither the query nor microphone data goes into history or storage.
      const retained = this.frame.previous.filter((pane) => (
        keepsToolState(pane) && pane.token !== this.displayed.token
      ));
      return [...retained, this.displayed];
    },
    // #endif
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
  grid-template-columns: auto minmax(0, 45fr) 10px minmax(0, 55fr);
  grid-template-rows: minmax(0,1fr);
}
.split--wide .split__master { grid-column: 2; border-right: 1px solid var(--border-color); }
.split--wide .split__detail { grid-column: 4; }
/* The rail owns its own width in both shells. Forced split may have less
   room than the two automatic minimums, especially with safe area insets. */
@media (min-width: 640px) {
  .split--wide {
    grid-template-columns: auto minmax(min(270px, 43%), 45fr) 10px minmax(min(290px, 46%), 55fr);
  }
}
@media (min-width: 900px) {
  .split--wide { grid-template-columns: auto minmax(350px, 44fr) 14px minmax(410px, 56fr); }
}
@media (min-width: 1200px) {
  .split--wide { grid-template-columns: auto minmax(440px, 43fr) 16px minmax(520px, 57fr); }
}
@media (min-width: 1600px) {
  .split--wide { grid-template-columns: auto minmax(480px, 580px) 20px minmax(600px, 1fr); }
}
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
  padding: 38px clamp(18px,3vw,52px);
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
@media (max-width: 899px) {
  .welcome { padding: 22px 10px; gap: 14px; }
  .welcome__title { font-size: var(--font-size-xl); }
}
</style>
