<template>
  <view
    class="stage"
    :class="{ 'stage--compact': compact, 'stage--expanded': expanded }"
  >
    <view
      v-show="!compact"
      class="stage__full"
    >
      <slot />
    </view>
    <view
      v-if="compact"
      class="stage__mini"
    >
      <view
        class="stage__word"
        :class="{ 'stage__word--sound': sound }"
      >
        <BaseButton
          variant="text"
          size="small"
          class="stage__restore"
          :aria-label="'展开读音 ' + title"
          @click="$emit('restore')"
        >
          <text class="stage__title">
            {{ title }}
          </text>
        </BaseButton>
        <scroll-view
          v-if="sound"
          :key="sound"
          scroll-x
          class="stage__sound"
          role="group"
          tabindex="0"
          :aria-label="'当前读音 ' + sound"
          :scroll-left="scrollTo"
          @scroll="soundOffset = $event.detail.scrollLeft"
          @keydown.left.stop.prevent="moveSound(-1)"
          @keydown.right.stop.prevent="moveSound(1)"
        >
          <text class="stage__transcription">
            {{ sound }}
          </text>
        </scroll-view>
      </view>
      <BaseButton
        v-if="region"
        variant="text"
        size="small"
        class="stage__region"
        :text="region"
        :aria-label="'切换口音 ' + region"
        @click="$emit('regions')"
      />
      <BaseButton
        v-if="playable"
        toolbar
        icon="play"
        aria-label="播放当前读音"
        @click="$emit('play')"
      />
      <BaseButton
        toolbar
        icon="chevron-down"
        aria-label="展开读音"
        @click="$emit('restore')"
      />
    </view>
    <slot name="tabs" />
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';

export default {
  components: { BaseButton },
  props: {
    compact: Boolean,
    expanded: Boolean,
    title: { type: String, required: true },
    sound: { type: String, default: '' },
    region: { type: String, default: '' },
    playable: Boolean,
  },
  emits: ['play', 'restore', 'regions'],
  data: () => ({ soundOffset: 0, scrollTo: 0 }),
  watch: {
    sound() { this.soundOffset = 0; this.scrollTo = 0; },
  },
  methods: {
    moveSound(direction) {
      this.scrollTo = Math.max(0, this.soundOffset + direction * 72);
    },
  },
};
</script>

<style scoped>
.stage {
  position: sticky;
  top: 0;
  align-self: start;
  z-index: 2;
  min-width: 0;
  color: var(--text-color);
  background: var(--surface-color);
  border-bottom: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  overflow-anchor: none;
}
.stage__full {
  max-height: max(180px, 34vh);
  overflow-y: auto;
  padding: var(--space-2) var(--space-3);
  box-sizing: border-box;
}
.stage--expanded .stage__full { max-height: 68vh; }
.stage__mini {
  display: flex;
  align-items: center;
  gap: 4px;
  padding-inline: 4px;
  height: 56px;
}
.stage__word { flex: 1; display: grid; min-width: 0; grid-template-columns: minmax(0, 1fr); }
.stage__restore { min-width: 0; max-width: 100%; justify-self: start; margin: 0; }
.stage__word--sound .stage__restore { min-height: 24px; height: 24px; }
.stage__sound:focus-visible { outline: 2px solid var(--accent-color); outline-offset: -2px; }
.stage__title,
.stage__region {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.stage__title { font-weight: 800; font-size: var(--font-size-lg); }
.stage__sound {
  width: 100%; white-space: nowrap; font-size: var(--font-size-sm); line-height: 20px;
}
.stage__transcription { display: inline-block; white-space: nowrap; }
.stage__region { max-width: 38%; }
.stage--compact { border-radius: 0 0 var(--radius-md) var(--radius-md); }
/* #ifdef H5 */
/* The poster sheet lives inside this stacking context, above the phone rail. */
.stage:has(.lexicon-poster__dialog) { z-index: 40; }
/* #endif */
</style>
