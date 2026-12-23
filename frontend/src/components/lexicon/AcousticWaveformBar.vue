<template>
  <view
    class="acoustic"
    :role="duration ? 'slider' : 'button'"
    tabindex="0"
    :aria-label="duration ? '实录播放进度' : '播放实录'"
    :aria-valuemin="duration ? 0 : undefined"
    :aria-valuemax="duration ? 100 : undefined"
    :aria-valuenow="duration ? Math.round(ratio * 100) : undefined"
    @pointerdown="begin"
    @pointermove="move"
    @pointerup="release"
    @pointercancel="dragging = false"
    @click="activate"
    @keydown.enter.space.stop.prevent="$emit('play')"
    @keydown.left.stop.prevent="seek(ratio - 0.05)"
    @keydown.right.stop.prevent="seek(ratio + 0.05)"
    @keydown.home.stop.prevent="seek(0)"
    @keydown.end.stop.prevent="seek(1)"
  >
    <template v-if="peaks.length">
      <view
        v-for="(peak, i) in peaks"
        :key="i"
        class="acoustic-bar"
        :class="{ 'acoustic-played': i < ratio * peaks.length }"
        :style="{ height: Math.max(2, peak * 0.34) + 'px' }"
      />
    </template>
    <view
      v-else
      class="acoustic-line"
    >
      <view
        class="acoustic-progress"
        :style="{ width: ratio * 100 + '%' }"
      />
    </view>
  </view>
</template>

<script>
export default {
  props: {
    peaks: { type: Array, required: true },
    duration: { type: Number, default: 0 },
    ratio: { type: Number, required: true },
  },
  emits: ['play', 'seek'],
  data: () => ({ dragging: false }),
  methods: {
    seek(fraction) {
      if (!this.duration || !Number.isFinite(fraction)) return;
      this.$emit('seek', Math.max(0, Math.min(1, fraction)) * this.duration);
    },
    begin(event) {
      if (!this.duration || event.button !== 0 || !event.isPrimary) return;
      this.dragging = true;
      event.currentTarget.setPointerCapture?.(event.pointerId);
      this.move(event);
    },
    move(event) {
      if (!this.dragging) return;
      const { left, width } = event.currentTarget.getBoundingClientRect();
      this.seek((event.clientX - left) / width);
    },
    release() { this.dragging = false; },
    activate(event) {
      if (!this.duration) this.$emit('play');
      // #ifndef H5
      else if (event.detail?.x != null && uni.createSelectorQuery) {
        const { x } = event.detail;
        uni.createSelectorQuery().in(this).select('.acoustic').boundingClientRect((rect) => {
          if (rect) this.seek((x - rect.left) / rect.width);
        })
          .exec();
      }
      // #endif
    },
  },
};
</script>

<style scoped>
.acoustic {
  display: flex;
  align-items: center;
  height: 44px;
  gap: 2px;
  min-width: 0;
  touch-action: pan-y;
  cursor: pointer;
}
.acoustic-bar, .acoustic-line {
  flex: 1;
  height: 4px;
  background: var(--muted-color);
  border-radius: 20px;
}
.acoustic-bar { opacity: .52; }
.acoustic-played, .acoustic-progress {
  background: var(--accent-color);
  height: 100%;
  opacity: 1;
  border-radius: 20px;
}
</style>
