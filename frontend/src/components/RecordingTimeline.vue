<template>
  <view class="recording-timeline">
    <view
      class="recording-timeline__track"
      :class="{ 'recording-timeline__track--ready': duration > 0 }"
      :role="duration ? 'slider' : undefined"
      :tabindex="duration ? 0 : undefined"
      :aria-label="duration ? (playing ? '录音进度' : '录音起播位置') : undefined"
      :aria-valuemin="duration ? 0 : undefined"
      :aria-valuemax="duration || undefined"
      :aria-valuenow="duration ? position : undefined"
      :aria-valuetext="duration ? timeLabel : undefined"
      @click.stop="seekAt"
      @keydown.left.stop.prevent="step(-1)"
      @keydown.right.stop.prevent="step(1)"
      @keydown.home.stop.prevent="seek(0)"
      @keydown.end.stop.prevent="seek(duration)"
    >
      <view
        v-if="peaks.length"
        class="recording-timeline__wave"
        aria-hidden="true"
      >
        <view
          v-for="(peak, i) in peaks"
          :key="i"
          class="recording-timeline__bar"
          :class="{ 'recording-timeline__bar--played': i * 100 < percent * peaks.length }"
          :style="{ height: Math.max(2, peak * 0.34) + 'px' }"
        />
      </view>
      <view
        v-else
        class="recording-timeline__line"
      >
        <view
          v-if="duration"
          class="recording-timeline__fill"
          :style="{ width: percent + '%' }"
        />
      </view>
    </view>
    <view
      v-if="duration"
      class="recording-timeline__time"
      aria-hidden="true"
    >
      <text v-if="playing || position">
        {{ elapsed }}
      </text>
      <text>{{ total }}</text>
    </view>
  </view>
</template>

<script>
function clock(seconds) {
  const value = Math.floor(seconds);
  return [Math.floor(value / 60), String(value % 60).padStart(2, '0')].join(':');
}

export default {
  name: 'RecordingTimeline',
  props: {
    position: { type: Number, default: 0 },
    duration: { type: Number, default: 0 },
    playing: Boolean,
    peaks: { type: Array, default: () => [] },
  },
  emits: ['seek'],
  computed: {
    percent() { return this.duration ? (this.position / this.duration) * 100 : 0; },
    elapsed() { return clock(this.position); },
    total() { return clock(Math.max(1, Math.round(this.duration))); },
    timeLabel() {
      return this.position || this.playing ? [this.elapsed, this.total].join(' / ') : this.total;
    },
  },
  methods: {
    seek(seconds) {
      if (!this.duration || !Number.isFinite(seconds)) return;
      this.$emit('seek', Math.max(0, Math.min(seconds, this.duration)));
    },
    step(direction) {
      this.seek(this.position + direction * Math.min(1, this.duration / 10));
    },
    seekAt(event) {
      if (!this.duration) return;
      const x = event.clientX ?? event.changedTouches?.[0]?.clientX ?? event.detail?.x;
      const apply = (rect) => {
        if (rect?.width) this.seek(((x - rect.left) / rect.width) * this.duration);
      };
      if (event.currentTarget?.getBoundingClientRect) {
        apply(event.currentTarget.getBoundingClientRect());
      } else {
        uni.createSelectorQuery().in(this).select('.recording-timeline__track')
          .boundingClientRect(apply)
          .exec();
      }
    },
  },
};
</script>

<style scoped>
.recording-timeline {
  display: flex;
  flex: 1;
  min-width: 0;
  align-items: center;
  gap: 10px;
  color: var(--on-immersive-muted-color);
  font-size: var(--font-size-xs);
}
.recording-timeline__track {
  display: flex;
  flex: 1;
  min-width: 0;
  align-items: center;
  height: 44px;
  border-radius: var(--radius-sm);
}
.recording-timeline__track--ready { cursor: pointer; }
.recording-timeline__track:focus-visible { outline: 2px solid var(--immersive-accent-color); }
.recording-timeline__wave {
  width: 100%;
  display: flex;
  align-items: center;
  gap: 1%;
}
.recording-timeline__bar {
  flex: 1;
  border-radius: 2px;
  background: var(--on-immersive-muted-color);
  opacity: 0.6;
}
.recording-timeline__bar--played {
  background: var(--immersive-wave-active-color);
  opacity: 1;
}
.recording-timeline__line {
  width: 100%;
  height: 4px;
  border-radius: var(--radius-pill);
  background: var(--immersive-wave-color);
}
.recording-timeline__fill {
  position: relative;
  height: 100%;
  border-radius: inherit;
  background: var(--immersive-wave-active-color);
}
.recording-timeline__fill::after {
  content: '';
  position: absolute;
  right: -5px;
  top: -3px;
  width: 10px;
  height: 10px;
  border-radius: 50%;
  background: var(--immersive-accent-color);
}
.recording-timeline__time {
  flex: none;
  display: grid;
  justify-items: end;
  line-height: 1.25;
  white-space: nowrap;
  font-variant-numeric: tabular-nums;
}
</style>
