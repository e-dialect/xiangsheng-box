<template>
  <view
    v-if="hasPitch"
    class="pitch-track"
    role="img"
    :aria-label="ariaLabel"
  >
    <!-- #ifdef H5 -->
    <view
      v-if="!isMini"
      class="pitch-track__cells"
    >
      <view
        v-for="(item, index) in items"
        :key="index"
        class="pitch-track__cell"
      >
        <svg
          class="pitch-track__svg"
          viewBox="0 0 100 60"
          aria-hidden="true"
          focusable="false"
        >
          <line
            v-for="level in gridLevels"
            :key="level"
            class="pitch-track__grid"
            x1="8"
            x2="92"
            :y1="level"
            :y2="level"
          />
          <path
            v-if="item.citationPath"
            class="pitch-track__citation"
            :d="item.citationPath"
          />
          <path
            v-if="item.surfacePath"
            class="pitch-track__surface"
            :d="item.surfacePath"
          />
          <circle
            v-if="item.dot"
            class="pitch-track__dot"
            :cx="item.dot.x"
            :cy="item.dot.y"
            r="3.2"
          />
        </svg>
        <text class="pitch-track__char">
          {{ item.char }}
        </text>
        <text
          v-if="item.caption"
          class="pitch-track__value"
        >
          {{ item.caption }}
        </text>
      </view>
    </view>
    <!-- #endif -->
    <!-- #ifdef MP-WEIXIN || MP-XHS -->
    <view
      v-if="isMini"
      class="pitch-track__mini"
    >
      <canvas
        :id="canvasId"
        class="pitch-track__canvas"
        :style="canvasStyle"
        type="2d"
        aria-hidden="true"
      />
      <view class="pitch-track__cells">
        <view
          v-for="(item, index) in items"
          :key="index"
          class="pitch-track__cell"
        >
          <text class="pitch-track__char">
            {{ item.char }}
          </text>
          <text
            v-if="item.caption"
            class="pitch-track__value"
          >
            {{ item.caption }}
          </text>
        </view>
      </view>
    </view>
    <!-- #endif -->
    <!-- #ifndef H5 || MP-WEIXIN || MP-XHS -->
    <text
      v-if="showFallback"
      class="pitch-track__fallback"
    >
      {{ ariaLabel }}
    </text>
    <!-- #endif -->
  </view>
</template>

<script>
import * as platform from '@/services/platform';
import {
  accentPigment, activeColors, colorPalette, resolveTheme,
} from '@/services/theme';
import {
  pitchPath, pitchSegments, pitchWidth, pitchY,
} from '@/utils/rubyTone';

const CELL_WIDTH = 60;
const CELL_GAP = 10;
const CANVAS_HEIGHT = 36;
const GRID_LEVELS = [pitchY(5), pitchY(3), pitchY(1)];
let nextCanvasId = 0;

function callPlatform(name) {
  return name in platform && typeof platform[name] === 'function'
    ? Boolean(platform[name]())
    : false;
}

function isPitchFallbackPlatform() {
  let enabled = false;
  // #ifndef H5 || MP-WEIXIN || MP-XHS
  enabled = true;
  // #endif
  // #ifdef H5 || MP-WEIXIN || MP-XHS
  enabled = false;
  // #endif
  return enabled;
}

function columnCaption(col) {
  const citation = col.citationTone?.length ? col.citationTone.join('') : '';
  const surface = col.surfaceTone?.length ? col.surfaceTone.join('') : '';
  if (citation && surface) {
    return citation === surface ? citation : `${citation} → ${surface}`;
  }
  return citation || surface || '';
}

function columnDescription(col) {
  const citation = col.citationTone?.length ? col.citationTone.join('') : '';
  const surface = col.surfaceTone?.length ? col.surfaceTone.join('') : '';
  if (citation && surface) {
    return citation === surface
      ? `${col.char}本调实读${citation}`
      : `${col.char}本调${citation} → 实读${surface}`;
  }
  if (citation) return `${col.char}本调${citation}`;
  if (surface) return `${col.char}实读${surface}`;
  return col.char;
}

function stopDot(col) {
  if (!col.checked) return null;
  const active = col.surfaceTone?.length ? col.surfaceTone : col.citationTone;
  if (!active?.length) return null;
  return { x: 10 + pitchWidth(true), y: pitchY(active[active.length - 1]) };
}

function traceShape(ctx, shape, sx, sy) {
  ctx.beginPath();
  ctx.moveTo(sx(shape.start.x), sy(shape.start.y));
  shape.segments.forEach((seg) => {
    ctx.bezierCurveTo(
      sx(seg.cp1x),
      sy(seg.cp1y),
      sx(seg.cp2x),
      sy(seg.cp2y),
      sx(seg.x),
      sy(seg.y),
    );
  });
}

function devicePixelRatio() {
  if (typeof uni === 'undefined') return 1;
  try {
    const info = typeof uni.getWindowInfo === 'function'
      ? uni.getWindowInfo()
      : uni.getSystemInfoSync?.();
    return Math.max(1, Number(info?.pixelRatio) || 1);
  } catch {
    return 1;
  }
}

function canvasPalette(resolved = resolveTheme()) {
  const dark = resolved === 'dark';
  const palette = colorPalette(accentPigment(), resolved, true);
  return {
    grid: dark ? 'rgba(232, 230, 224, 0.2)' : 'rgba(24, 24, 27, 0.14)',
    citation: dark ? 'rgb(163, 160, 152)' : 'rgb(82, 82, 91)',
    accent: activeColors()['--accent-color'] || palette['--accent-color'] || accentPigment(),
  };
}

export default {
  name: 'PitchContourTrack',
  props: {
    columns: { type: Array, default: () => [] },
  },
  data() {
    nextCanvasId += 1;
    return {
      canvasId: `pitch-contour-${nextCanvasId}`,
      drawVersion: 0,
      themeResolved: '',
    };
  },
  computed: {
    isMini() {
      return callPlatform('isMiniProgram')
        || callPlatform('isWechatMiniProgram')
        || callPlatform('isXhsMiniProgram')
        || callPlatform('isQQMiniProgram');
    },
    showFallback() { return isPitchFallbackPlatform(); },
    gridLevels() { return GRID_LEVELS; },
    items() {
      return (Array.isArray(this.columns) ? this.columns : []).map((col) => ({
        char: col.char || '',
        caption: columnCaption(col),
        citationTone: col.citationTone || [],
        surfaceTone: col.surfaceTone || [],
        checked: Boolean(col.checked),
        citationPath: pitchPath(col.citationTone || [], col.checked),
        surfacePath: pitchPath(col.surfaceTone || [], col.checked),
        dot: stopDot(col),
      }));
    },
    hasPitch() {
      return this.items.some((item) => item.citationTone.length || item.surfaceTone.length);
    },
    ariaLabel() {
      return (Array.isArray(this.columns) ? this.columns : []).map(columnDescription).join('，');
    },
    canvasWidth() {
      const count = this.items.length;
      return count ? count * CELL_WIDTH + (count - 1) * CELL_GAP : CELL_WIDTH;
    },
    canvasStyle() {
      return {
        width: `${this.canvasWidth}px`,
        height: `${CANVAS_HEIGHT}px`,
      };
    },
  },
  watch: {
    columns: {
      deep: true,
      handler() { this.scheduleDraw(); },
    },
  },
  mounted() {
    if (this.isMini) {
      if (typeof uni !== 'undefined' && typeof uni.$on === 'function') {
        uni.$on('theme-change', this.onThemeChange);
      }
      this.scheduleDraw();
    }
  },
  beforeUnmount() {
    this.drawVersion += 1;
    if (typeof uni !== 'undefined' && typeof uni.$off === 'function') {
      uni.$off('theme-change', this.onThemeChange);
    }
  },
  methods: {
    onThemeChange(next) {
      this.themeResolved = next?.resolved || '';
      this.scheduleDraw();
    },
    scheduleDraw() {
      if (!this.isMini || !this.hasPitch) return;
      this.drawVersion += 1;
      const version = this.drawVersion;
      this.$nextTick(() => {
        if (version !== this.drawVersion) return;
        this.drawCanvas(version);
      });
    },
    drawCanvas(version) {
      if (typeof uni === 'undefined' || typeof uni.createSelectorQuery !== 'function') return;
      uni.createSelectorQuery().in(this).select(`#${this.canvasId}`)
        .fields({ node: true }, (result) => {
          if (version !== this.drawVersion) return;
          const canvas = result?.node;
          if (!canvas || typeof canvas.getContext !== 'function') return;
          const ctx = canvas.getContext('2d');
          if (!ctx) return;
          const dpr = devicePixelRatio();
          const width = this.canvasWidth;
          Object.assign(canvas, {
            width: Math.round(width * dpr),
            height: Math.round(CANVAS_HEIGHT * dpr),
          });
          if (typeof ctx.scale === 'function') ctx.scale(dpr, dpr);
          ctx.clearRect(0, 0, width, CANVAS_HEIGHT);
          const palette = canvasPalette(this.themeResolved || resolveTheme());
          this.items.forEach((item, index) => {
            const offsetX = index * (CELL_WIDTH + CELL_GAP);
            const sx = (x) => offsetX + (x / 100) * CELL_WIDTH;
            const sy = (y) => (y / 60) * CANVAS_HEIGHT;
            ctx.save();
            ctx.strokeStyle = palette.grid;
            ctx.lineWidth = 1;
            ctx.setLineDash?.([]);
            GRID_LEVELS.forEach((level) => {
              ctx.beginPath();
              ctx.moveTo(sx(8), sy(level));
              ctx.lineTo(sx(92), sy(level));
              ctx.stroke();
            });
            ctx.restore();
            const citationShape = pitchSegments(item.citationTone, item.checked);
            if (citationShape) {
              ctx.save();
              ctx.strokeStyle = palette.citation;
              ctx.lineWidth = 1.6;
              ctx.lineCap = 'round';
              ctx.lineJoin = 'round';
              ctx.setLineDash?.([4, 3]);
              traceShape(ctx, citationShape, sx, sy);
              ctx.stroke();
              ctx.restore();
            }
            const surfaceShape = pitchSegments(item.surfaceTone, item.checked);
            if (surfaceShape) {
              ctx.save();
              ctx.strokeStyle = palette.accent;
              ctx.lineWidth = 2.1;
              ctx.lineCap = 'round';
              ctx.lineJoin = 'round';
              ctx.setLineDash?.([]);
              traceShape(ctx, surfaceShape, sx, sy);
              ctx.stroke();
              ctx.restore();
            }
            if (item.dot) {
              ctx.save();
              ctx.fillStyle = palette.accent;
              ctx.beginPath();
              ctx.arc(sx(item.dot.x), sy(item.dot.y), 2.4, 0, Math.PI * 2);
              ctx.fill();
              ctx.restore();
            }
          });
        })
        .exec();
    },
  },
};
</script>

<style scoped>
.pitch-track {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  min-width: 0;
  padding: var(--space-1) 0;
}
.pitch-track__mini {
  display: grid;
  gap: 2px;
  max-width: 100%;
  overflow-x: auto;
}
.pitch-track__canvas {
  display: block;
}
.pitch-track__cells {
  display: flex;
  flex-wrap: nowrap;
  align-items: flex-start;
  gap: 10px;
  max-width: 100%;
  overflow-x: auto;
}
.pitch-track__cell {
  display: grid;
  flex: none;
  justify-items: center;
  width: 60px;
  gap: 2px;
}
.pitch-track__svg {
  display: block;
  width: 60px;
  height: 36px;
}
.pitch-track__grid {
  stroke: var(--border-color);
  stroke-width: 1;
}
.pitch-track__citation {
  fill: none;
  stroke: var(--text-secondary-color);
  stroke-width: 2;
  stroke-dasharray: 4 3;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.pitch-track__surface {
  fill: none;
  stroke: var(--accent-color);
  stroke-width: 2.6;
  stroke-linecap: round;
  stroke-linejoin: round;
}
.pitch-track__dot {
  fill: var(--accent-color);
}
.pitch-track__char {
  color: var(--text-color);
  font-size: var(--font-size-xs);
  line-height: 1.25;
}
.pitch-track__value,
.pitch-track__fallback {
  color: var(--text-secondary-color);
  font-size: var(--font-size-xs);
  line-height: 1.2;
}
</style>
