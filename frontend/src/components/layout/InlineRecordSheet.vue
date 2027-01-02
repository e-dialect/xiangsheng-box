<template>
  <TPopup
    visible
    placement="bottom"
    :class="{ 'inline-dock': docked }"
    :show-overlay="!docked"
    :close-on-overlay-click="false"
    :custom-style="popupStyle"
  >
    <view
      ref="sheet"
      class="inline-record"
      role="dialog"
      :aria-modal="docked ? 'false' : 'true'"
      aria-label="录下我这边的说法"
      tabindex="-1"
      @keydown.esc.stop.prevent="close"
      @keydown.tab="keepFocus"
    >
      <view class="inline-record__header">
        <text class="inline-record__title">
          录下我这边的说法
        </text>
        <BaseButton
          variant="ghost"
          size="small"
          toolbar
          icon="close"
          aria-label="关闭补录"
          @click="close"
        />
      </view>
      <DetailHost
        :target="target"
        :active="active"
      />
      <FeedbackHost />
    </view>
  </TPopup>
</template>

<script>
import TPopup from '@tdesign/uniapp/popup/popup.vue';
import { stopAudio } from '@/utils/audio';
import { closeDetailPane } from '@/services/layoutState';
import BaseButton from '@/components/BaseButton.vue';
import FeedbackHost from '@/components/FeedbackHost.vue';
import DetailHost from './DetailHost.vue';

export default {
  components: {
    BaseButton, DetailHost, FeedbackHost, TPopup,
  },
  provide() {
    return {
      inlineCaptureChanged: (busy) => {
        if (busy) stopAudio();
        this.$emit('capture-busy', busy);
      },
    };
  },
  props: {
    target: { type: Object, required: true },
    active: { type: Boolean, required: true },
    docked: Boolean,
  },
  emits: ['capture-busy'],
  computed: {
    // Change the same popup's positioning, never move the live recorder
    // between two v-if branches when the screen opens or folds.
    popupStyle() {
      return this.docked
        ? {
          backgroundColor: 'transparent', position: 'absolute', inset: '0', transform: 'none',
        }
        : { backgroundColor: 'transparent' };
    },
  },
  mounted() {
    this.$nextTick(() => { this.$refs.sheet?.$el?.focus(); });
  },
  unmounted() {
    const { focusOrigin } = this.target;
    this.$nextTick(() => { if (focusOrigin?.isConnected) focusOrigin.focus(); });
  },
  methods: {
    close() { closeDetailPane(); },
    keepFocus(event) {
      if (this.docked) return;
      const sheet = event.currentTarget;
      const items = [...sheet.querySelectorAll(
        'a[href], button, input, select, textarea, [tabindex]',
      )].filter((el) => el.tabIndex >= 0 && !el.disabled
        && el.getAttribute('aria-disabled') !== 'true' && el.getClientRects().length);
      const first = items[0];
      const last = items[items.length - 1];
      if (!first) {
        event.preventDefault();
        return;
      }
      if ((event.shiftKey && [first, sheet].includes(event.target))
        || (!event.shiftKey && event.target === last)) {
        event.preventDefault();
        (event.shiftKey ? last : first).focus();
      }
    },
  },
};
</script>

<style scoped>
.inline-record {
  display: grid;
  grid-template-rows: auto minmax(0, 1fr);
  width: min(100%, 42rem);
  height: min(100vh, clamp(510px, 64vh, 43rem));
  height: min(100dvh, clamp(510px, 64dvh, 43rem));
  margin-inline: auto;
  background: var(--page-color);
  color: var(--text-color);
  border-radius: var(--radius-lg) var(--radius-lg) 0 0;
  overflow: hidden;
  outline: 0;
}
.inline-dock {
  grid-column: 4;
  grid-row: 1;
  min-width: 0;
  min-height: 0;
  position: relative;
  isolation: isolate;
}
.inline-dock .inline-record {
  width: min(100%, 640px);
  height: 100dvh;
  border-radius: 0;
}
.inline-record__header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-3);
  border-bottom: 1px solid var(--border-color);
}
.inline-record__header :deep(.base-button) { margin: 0; }
.inline-record__title { font-size: var(--font-size-lg); font-weight: 700; }
.inline-record :deep(.split--nested),
.inline-record :deep(.app-shell--pane),
.inline-record :deep(.app-shell__scroll) { height: 100%; }
.inline-record :deep(.app-shell--pane .app-shell__header),
.inline-record :deep(.record-toolbar) { display: none; }
</style>
