<template>
  <view
    class="stage"
    :class="{ 'stage--compact': compact }"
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
      <BaseButton
        variant="text"
        size="small"
        class="stage__restore"
        :aria-label="'展开读音 ' + title"
        @click="$emit('restore')"
      >
        <view class="stage__word">
          <text class="stage__title">
            {{ title }}
          </text>
          <text
            v-if="sound"
            class="stage__sound"
          >
            {{ sound }}
          </text>
        </view>
      </BaseButton>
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
    title: { type: String, required: true },
    sound: { type: String, default: '' },
    region: { type: String, default: '' },
    playable: Boolean,
  },
  emits: ['play', 'restore', 'regions'],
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
.stage__mini {
  display: flex;
  align-items: center;
  gap: 4px;
  padding-inline: 4px;
  height: 56px;
}
.stage__restore { min-width: 0; flex: 1; }
.stage__word { display: grid; text-align: start; min-width: 0; }
.stage__title,
.stage__sound,
.stage__region {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.stage__title { font-weight: 800; font-size: var(--font-size-lg); }
.stage__sound { font-size: var(--font-size-sm); }
.stage__region { max-width: 38%; }
.stage--compact { border-radius: 0 0 var(--radius-md) var(--radius-md); }
/* #ifdef H5 */
/* The poster sheet lives inside this stacking context, above the phone rail. */
.stage:has(.lexicon-poster__dialog) { z-index: 40; }
/* #endif */
</style>
