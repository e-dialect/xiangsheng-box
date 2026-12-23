<template>
  <view
    class="pitch"
    role="img"
    :aria-label="description"
  >
    <view
      class="pitch-grid"
      :style="grid"
    >
      <view
        v-for="(track, i) in tracks"
        :key="`pitch-${i}-${columns[i].char}`"
        class="pitch-cell"
      >
        <!-- #ifdef H5 -->
        <svg
          viewBox="0 0 100 60"
          preserveAspectRatio="none"
          aria-hidden="true"
          class="pitch-curve"
        >
          <path
            v-if="track.before"
            :d="track.before"
            class="pitch-before"
            vector-effect="non-scaling-stroke"
          />
          <path
            v-if="track.after"
            :d="track.after"
            class="pitch-after"
            vector-effect="non-scaling-stroke"
          />
        </svg>
        <view
          v-if="track.end"
          class="pitch-dot"
          :style="track.end"
        />
        <view
          v-if="i === active && ball"
          class="pitch-ball"
          :style="ball"
        />
        <!-- #endif -->
        <!-- #ifndef H5 -->
        <text>{{ track.label }}</text>
        <!-- #endif -->
      </view>
    </view>
    <!-- #ifdef H5 -->
    <svg
      v-if="trace.length"
      viewBox="0 0 100 60"
      preserveAspectRatio="none"
      aria-hidden="true"
      class="pitch-curve pitch-live"
    >
      <path
        :d="tracePath"
        vector-effect="non-scaling-stroke"
      />
    </svg>
    <!-- #endif -->
  </view>
</template>

<script>
import {
  pitchAt, pitchPath, pitchWidth, pitchY,
} from '@/utils/rubyTone';

const dot = (x, value) => ({ left: `${x}%`, top: `${pitchY(value)}px` });

export default {
  props: {
    columns: { type: Array, required: true },
    active: { type: Number, required: true },
    ratio: { type: Number, required: true },
    trace: { type: Array, required: true },
    grid: { type: Object, required: true },
  },
  computed: {
    description() {
      return this.tracks.map((item, i) => this.columns[i].char + item.label).join('，');
    },
    tracks() {
      return this.columns.map(({ citationTone, surfaceTone, checked }) => {
        const changed = citationTone.join('') !== surfaceTone.join('');
        const label = [
          changed && citationTone.length ? `本调${citationTone.join('')}` : '',
          surfaceTone.length ? `实读${surfaceTone.join('')}` : '',
        ].filter(Boolean).join(' → ');
        return {
          label,
          before: changed ? pitchPath(citationTone, checked) : '',
          after: pitchPath(surfaceTone, checked),
          end: checked && surfaceTone.length
            ? dot(10 + pitchWidth(checked), surfaceTone[surfaceTone.length - 1]) : null,
        };
      });
    },
    ball() {
      const column = this.columns[this.active];
      if (!column?.surfaceTone.length) return null;
      const t = this.ratio * this.columns.length - this.active;
      return dot(10 + pitchWidth(column.checked) * t, pitchAt(column.surfaceTone, t));
    },
    tracePath() {
      return this.trace.map((value, i) => {
        if (!value) return '';
        const x = (100 * (i + 0.5)) / this.trace.length;
        return `${this.trace[i - 1] ? 'L' : 'M'}${x} ${pitchY(value)}`;
      }).join(' ');
    },
  },
};
</script>

<style scoped>
.pitch, .pitch-cell { position: relative; min-width: 0; }
.pitch-grid { display: grid; }
.pitch-cell {
  text-align: center; color: var(--text-secondary-color); font-size: var(--font-size-xs);
}
/* #ifdef H5 */
.pitch-cell { height: 60px; }
.pitch-grid::before {
  content: '';
  position: absolute;
  inset: 0;
  background: linear-gradient(currentColor, currentColor) 0 10px / 100% 1px no-repeat,
    linear-gradient(currentColor, currentColor) 0 30px / 100% 1px no-repeat,
    linear-gradient(currentColor, currentColor) 0 50px / 100% 1px no-repeat;
  opacity: .08;
}
.pitch-curve { width: 100%; height: 60px; fill: none; display: block; stroke-linecap: round; }
.pitch-before { stroke: var(--muted-color); stroke-dasharray: 4 4; stroke-width: 1.2; }
.pitch-after { stroke: var(--accent-color); stroke-width: 2.5; }
@media (prefers-reduced-motion: no-preference) {
  .pitch-before, .pitch-after { transition: d 220ms ease; }
  .pitch-dot { transition: left 220ms ease, top 220ms ease; }
}
.pitch-live {
  position: absolute;
  inset: 0;
  pointer-events: none;
  stroke: var(--gilt-color, #aa7827);
  stroke-width: 2;
}
.pitch-ball, .pitch-dot {
  position: absolute;
  transform: translate(-50%, -50%);
  width: 7px;
  height: 7px;
  border-radius: 50%;
  background: var(--accent-color);
}
.pitch-ball { width: 10px; height: 10px; box-shadow: 0 0 8px var(--accent-color); }
/* #endif */
</style>
