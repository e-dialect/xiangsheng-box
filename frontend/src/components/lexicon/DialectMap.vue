<template>
  <view
    v-if="markers.length"
    class="dialect-map"
  >
    <view
      v-if="!preview"
      class="dialect-map__controls"
      role="group"
      aria-label="地图缩放"
    >
      <BaseButton
        text="放大"
        aria-label="放大地图"
        variant="ghost"
        size="small"
        :disabled="level >= levels.length - 1"
        @click="zoomTo(level + 1)"
      />
      <BaseButton
        text="缩小"
        aria-label="缩小地图"
        variant="ghost"
        size="small"
        :disabled="level === 0"
        @click="zoomTo(level - 1)"
      />
      <BaseButton
        text="恢复全图"
        variant="ghost"
        size="small"
        :disabled="level === 0"
        @click="zoomTo(0)"
      />
    </view>
    <view
      v-if="basemapMessage"
      class="dialect-map__basemap-status"
      :class="{ 'dialect-map__basemap-status--failed': imageFailed }"
      role="status"
      aria-live="polite"
    >
      <text>{{ basemapMessage }}</text>
      <BaseButton
        v-if="imageFailed && retryAvailable"
        text="重试底图"
        variant="ghost"
        size="small"
        @click="retryBasemap"
      />
    </view>
    <text
      v-if="hasClusters"
      class="dialect-map__hint"
    >
      数字表示此处有多个地点，点数字展开。
    </text>
    <scroll-view
      class="dialect-map__viewport"
      :style="{ height: height + 'px' }"
      :scroll-x="level > 0"
      :scroll-y="level > 0"
      :scroll-top="panTop"
      :scroll-left="panLeft"
      aria-label="点位地图"
      @scroll="trackScroll"
    >
      <view
        class="dialect-map__canvas"
        :class="{ 'dialect-map__canvas--recording': layer === 'recording' }"
        :style="canvasStyle"
      >
        <image
          v-if="imageSource"
          :key="imageKey"
          :data-image-key="imageKey"
          class="dialect-map__image"
          :src="imageSource"
          mode="scaleToFill"
          aria-hidden="true"
          @load="readAspect"
          @error="failBasemap"
        />
        <view
          v-for="marker in markers"
          :key="markerKey(marker)"
          class="dialect-map__spot"
          :class="{
            'dialect-map__spot--selected': containsSelected(marker),
            'dialect-map__spot--highlighted': containsHighlighted(marker),
          }"
          :style="markerStyle(marker)"
        >
          <BaseButton
            class="dialect-map__marker"
            :aria-label="markerLabel(marker)"
            :aria-pressed="marker.points.length === 1
              ? String(containsSelected(marker)) : undefined"
            :aria-expanded="marker.points.length > 1 ? String(clusterOpen(marker)) : undefined"
            variant="ghost"
            shape="circle"
            size="small"
            @click="selectMarker(marker)"
          >
            <text
              class="dialect-map__pin"
              :class="{ 'dialect-map__pin--cluster': marker.points.length > 1 }"
              aria-hidden="true"
            >
              {{ marker.points.length > 1 ? marker.points.length : '•' }}
            </text>
          </BaseButton>
          <text
            v-if="marker.label"
            class="dialect-map__pin-label"
            :style="labelStyle(marker.label)"
            aria-hidden="true"
          >
            {{ marker.label.text }}
          </text>
        </view>
      </view>
    </scroll-view>
    <view
      v-if="attribution"
      class="dialect-map__attribution"
    >
      <!-- #ifdef H5 -->
      <a
        v-if="safeAttributionUrl"
        :href="safeAttributionUrl"
        target="_blank"
        rel="noopener noreferrer"
      >{{ attribution }}</a>
      <text v-else>
        {{ attribution }}
      </text>
      <!-- #endif -->
      <!-- #ifndef H5 -->
      <text>{{ attribution }}</text>
      <BaseButton
        v-if="safeAttributionUrl"
        text="复制来源网址"
        variant="ghost"
        size="extra-small"
        @click="copyAttribution"
      />
      <!-- #endif -->
    </view>
    <view
      v-if="overlap.length > 1"
      class="dialect-map__overlap"
    >
      <text class="dialect-map__overlap-title">
        此处有 {{ overlap.length }} 个地点
      </text>
      <view class="dialect-map__controls">
        <BaseButton
          v-for="point in overlap"
          :key="pointKey(point)"
          :text="placeLabel(point)"
          :aria-label="placeLabel(point, true)"
          :variant="pointKey(point) === selectedId ? 'primary' : 'ghost'"
          size="small"
          @click="$emit('select', point)"
        />
      </view>
    </view>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import { resolveTheme } from '@/services/theme';
import { setClipboard } from '@/utils/clipboard';
import {
  atlasPlaceLabel, atlasPointId, atlasPointTitle, clusterAtlasPoints, layoutAtlasLabels,
  projectAtlasPoints, safeAtlasAttribution, validAtlasBounds,
} from '@/utils/dialectAtlas';

export default {
  components: { BaseButton },
  props: {
    points: { type: Array, default: () => [] },
    bounds: { type: Object, default: null },
    basemap: { type: Object, default: null },
    attribution: { type: String, default: '' },
    attributionUrl: { type: String, default: '' },
    layer: { type: String, default: 'dialect' },
    selectedId: { type: String, default: '' },
    highlightedIds: { type: Array, default: () => [] },
    markerLabels: { type: Object, default: () => ({}) },
    preview: Boolean,
  },
  emits: ['select'],
  data() {
    return {
      theme: resolveTheme(),
      imageFailed: false,
      imageLoaded: false,
      imageAttempt: 0,
      levels: [1, 1.6, 2.5, 4],
      level: 0,
      width: 320,
      imageAspect: 0,
      panTop: 0,
      panLeft: 0,
      scrollTop: 0,
      scrollLeft: 0,
      overlap: [],
    };
  },
  computed: {
    scale() { return this.levels[this.level]; },
    extent() { return validAtlasBounds(this.bounds); },
    height() {
      const { extent } = this;
      const boundsAspect = extent && (extent.east - extent.west) / (extent.north - extent.south);
      return Math.round(this.width / (this.imageAspect || boundsAspect || 1.2));
    },
    projected() { return projectAtlasPoints(this.points, this.bounds); },
    markers() {
      const width = this.width * this.scale;
      const height = this.height * this.scale;
      const markers = clusterAtlasPoints(this.projected, width, height);
      const labels = layoutAtlasLabels(
        markers,
        width,
        height,
        this.selectedId,
        (point) => this.markerLabels[atlasPointId(point)]
          || atlasPointTitle(point, this.layer, true),
      );
      return markers.map((marker) => ({
        ...marker,
        label: marker.points.length === 1 ? labels.get(atlasPointId(marker.points[0])) : null,
      }));
    },
    hasClusters() { return this.markers.some(({ points }) => points.length > 1); },
    canvasStyle() {
      return { width: `${this.scale * 100}%`, height: `${this.height * this.scale}px` };
    },
    background() {
      return this.theme === 'dark' ? this.basemap?.dark || this.basemap?.light : this.basemap?.light;
    },
    imageKey() { return `${this.background || ''}:${this.imageAttempt}`; },
    retryAvailable() { return Boolean(this.background && this.extent); },
    imageSource() {
      return this.extent && !this.imageFailed ? this.background : '';
    },
    basemapMessage() {
      if (!this.background || !this.extent) return '底图暂不可用，地点点位仍可选择。';
      if (this.imageFailed) return '底图加载失败，地点点位仍可选择；也可使用下方地点列表。';
      return this.imageLoaded ? '' : '底图加载中，地点点位可先选择。';
    },
    safeAttributionUrl() { return safeAtlasAttribution(this.attributionUrl); },
  },
  watch: {
    layer() {
      this.overlap = [];
      this.zoomTo(0);
    },
    selectedId(id) {
      if (!this.overlap.some((point) => atlasPointId(point) === id)) this.overlap = [];
    },
    markers(current) {
      if (this.overlap.length && !current.some(this.clusterOpen)) this.overlap = [];
    },
    background() {
      this.imageFailed = false;
      this.imageLoaded = false;
    },
  },
  mounted() {
    uni.$on?.('theme-change', this.updateTheme);
    this.measure();
    uni.onWindowResize?.(this.measure);
  },
  beforeUnmount() {
    uni.$off?.('theme-change', this.updateTheme);
    uni.offWindowResize?.(this.measure);
  },
  methods: {
    pointKey: atlasPointId,
    placeLabel(point, full = false) { return atlasPlaceLabel(point, this.layer, full); },
    copyAttribution() { setClipboard(this.safeAttributionUrl); },
    currentImageEvent(event) {
      const target = event?.currentTarget || event?.target;
      const eventKey = target?.dataset?.imageKey;
      return !eventKey || eventKey === this.imageKey;
    },
    failBasemap(event) {
      if (this.currentImageEvent(event)) {
        this.imageFailed = true;
        this.imageLoaded = false;
      }
    },
    retryBasemap() {
      this.imageFailed = false;
      this.imageLoaded = false;
      this.imageAttempt += 1;
    },
    updateTheme(change) {
      this.theme = change?.resolved || resolveTheme();
    },
    measure() {
      const width = uni.getWindowInfo?.().windowWidth;
      if (width) this.width = Math.max(240, Math.min(width - 56, 560));
      uni.createSelectorQuery?.().in(this).select('.dialect-map__viewport')
        .boundingClientRect((rect) => { if (rect?.width) this.width = rect.width; })
        .exec();
    },
    readAspect(event) {
      if (!this.currentImageEvent(event)) return;
      const { detail } = event;
      if (detail?.width > 0 && detail?.height > 0) {
        const previousHeight = this.height;
        this.imageAspect = detail.width / detail.height;
        this.imageLoaded = true;
        this.$nextTick(() => {
          if (this.level === 0) return;
          const nextHeight = this.height;
          const heightRange = Math.max(1, previousHeight * (this.scale - 1));
          const nextHeightRange = Math.max(0, nextHeight * (this.scale - 1));
          const widthRange = Math.max(1, this.width * (this.scale - 1));
          const centerY = Math.max(0, Math.min(1, this.scrollTop / heightRange));
          const centerX = Math.max(0, Math.min(1, this.scrollLeft / widthRange));
          this.panTop = centerY * nextHeightRange;
          this.panLeft = centerX * widthRange;
        });
      } else {
        this.imageLoaded = true;
      }
    },
    markerKey(marker) {
      return marker.points.map(atlasPointId).join(',');
    },
    markerLabel(marker) {
      if (marker.points.length === 1) {
        const pin = marker.points[0];
        const writing = this.markerLabels[atlasPointId(pin)];
        return [writing, this.placeLabel(pin, true)].filter(Boolean).join(' · ');
      }
      const names = marker.points.slice(0, 3)
        .map((point) => this.placeLabel(point, true)).filter(Boolean).join('；');
      return `${marker.points.length} 个地点 · ${names}`;
    },
    markerStyle(marker) {
      return { left: `${marker.x * 100}%`, top: `${marker.y * 100}%` };
    },
    labelStyle({ left, top, width }) {
      return { left: `${left}px`, top: `${top}px`, width: `${width}px` };
    },
    containsSelected(marker) {
      return marker.points.some((point) => atlasPointId(point) === this.selectedId);
    },
    containsHighlighted(marker) {
      if (!this.highlightedIds.length) return false;
      const highlighted = new Set(this.highlightedIds.map(String));
      return marker.points.some((point) => highlighted.has(atlasPointId(point)));
    },
    clusterOpen(marker) {
      const openKey = this.markerKey({ points: this.overlap });
      return this.overlap.length > 1 && openKey === this.markerKey(marker);
    },
    selectMarker(marker) {
      const { points } = marker;
      this.overlap = points.length > 1 && !this.clusterOpen(marker) ? points : [];
      if (points.length === 1) this.$emit('select', points[0]);
    },
    trackScroll({ detail }) {
      this.scrollTop = detail.scrollTop || 0;
      this.scrollLeft = detail.scrollLeft || 0;
    },
    zoomTo(level) {
      const nextScale = this.levels[level];
      if (!nextScale || this.level === level) return;
      this.overlap = [];
      const selected = this.projected.find(({ point }) => atlasPointId(point) === this.selectedId);
      const viewportCenter = (position, size) => (position / size + 0.5) / this.scale;
      const centerX = selected?.x ?? viewportCenter(this.scrollLeft, this.width);
      const centerY = selected?.y ?? viewportCenter(this.scrollTop, this.height);
      this.level = level;
      const offset = (center, size) => {
        const limit = (nextScale - 1) * size;
        return Math.max(0, Math.min((center * nextScale - 0.5) * size, limit));
      };
      this.$nextTick(() => {
        this.panLeft = offset(centerX, this.width);
        this.panTop = offset(centerY, this.height);
        this.scrollLeft = this.panLeft;
        this.scrollTop = this.panTop;
      });
    },
  },
};
</script>

<style scoped>
.dialect-map {
  display: grid;
  gap: var(--space-1);
  min-width: 0;
}
.dialect-map__controls {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
}
.dialect-map__controls :deep(.base-button) {
  margin: 0;
  max-width: 100%;
  white-space: normal;
  overflow-wrap: anywhere;
  height: auto;
  min-height: 72rpx;
}
.dialect-map__basemap-status {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-1);
  min-width: 0;
  padding: var(--space-1) var(--space-2);
  border-radius: var(--radius-sm);
  color: var(--text-secondary-color);
  background: var(--surface-subtle-color);
  font-size: var(--font-size-xs);
  line-height: 1.5;
}
.dialect-map__basemap-status--failed {
  color: var(--text-color);
  border-inline-start: 3px solid var(--warning-color);
}
.dialect-map__basemap-status :deep(.base-button) {
  min-height: 56rpx;
  margin: 0;
}
.dialect-map__viewport {
  width: 100%;
  max-width: 560px;
  margin-inline: auto;
  overflow: hidden;
  border: 1rpx solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
  box-sizing: border-box;
}
.dialect-map__canvas,
.dialect-map__overlap {
  position: relative;
}
.dialect-map__image {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
}
.dialect-map__spot,
.dialect-map__marker,
.dialect-map__pin-label {
  position: absolute;
}
.dialect-map__spot--selected {
  z-index: 1;
}
.dialect-map__spot--highlighted {
  z-index: 1;
}
.dialect-map__marker.base-button {
  top: 0;
  left: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  min-width: 44px;
  margin: 0;
  padding: 0;
  border: 0;
  box-shadow: none;
  background: transparent;
  transform: translate(-50%, -50%);
}
.dialect-map__pin {
  display: flex;
  align-items: center;
  justify-content: center;
  width: 25px;
  height: 25px;
  border-radius: 50%;
  box-shadow: 0 0 0 2px var(--surface-color);
  background: var(--accent-color);
  color: var(--on-accent-color);
  font-weight: 750;
  font-size: 18px;
}
.dialect-map__pin--cluster {
  width: 35px;
  height: 35px;
  font-size: 14px;
}
.dialect-map__canvas--recording .dialect-map__pin {
  background: var(--text-secondary-color);
  color: var(--surface-color);
}
.dialect-map__spot--selected .dialect-map__pin {
  box-shadow: 0 0 0 3px var(--surface-color), 0 0 0 5px var(--text-color);
}
.dialect-map__spot--highlighted .dialect-map__pin {
  box-shadow: 0 0 0 3px var(--surface-color), 0 0 0 5px var(--accent-color);
}
.dialect-map__pin-label {
  display: block;
  height: 26px;
  box-sizing: border-box;
  padding: 0 6px;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-sm);
  background: var(--surface-color);
  color: var(--text-color);
  font-size: 13px;
  font-weight: 650;
  line-height: 24px;
  white-space: nowrap;
  text-overflow: ellipsis;
  overflow: hidden;
  text-align: center;
  pointer-events: none;
}
.dialect-map__spot--selected .dialect-map__pin-label {
  border-color: var(--accent-color);
  background: var(--accent-subtle-color);
}
.dialect-map__hint {
  color: var(--text-secondary-color);
  font-size: var(--font-size-xs);
  line-height: 1.45;
}
.dialect-map__attribution {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: var(--space-1);
  color: var(--text-secondary-color);
  font-size: var(--font-size-xs);
}
/* #ifdef H5 */
.dialect-map__attribution a {
  color: var(--accent-color);
}
/* #endif */
.dialect-map__overlap {
  display: grid;
  gap: var(--space-1);
  padding: var(--space-2);
  border: 1rpx solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
}
.dialect-map__overlap-title {
  font-weight: 700;
}
</style>
