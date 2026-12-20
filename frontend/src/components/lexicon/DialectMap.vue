<template>
  <view
    v-if="markers.length"
    class="dialect-map"
  >
    <view
      v-if="!preview || administrativeAvailable"
      class="dialect-map__controls"
      role="group"
      aria-label="地图缩放与图层"
    >
      <BaseButton
        toolbar
        icon="zoom-in"
        title="放大地图"
        aria-label="放大地图"
        variant="ghost"
        size="small"
        :disabled="level >= levels.length - 1"
        @click="zoomTo(level + 1)"
      />
      <BaseButton
        toolbar
        icon="zoom-out"
        title="缩小地图"
        aria-label="缩小地图"
        variant="ghost"
        size="small"
        :disabled="level === 0"
        @click="zoomTo(level - 1)"
      />
      <BaseButton
        toolbar
        icon="fullscreen"
        title="恢复全图"
        aria-label="恢复全图"
        variant="ghost"
        size="small"
        :disabled="level === 0"
        @click="zoomTo(0)"
      />
      <BaseButton
        v-if="administrativeAvailable"
        toolbar
        icon="location"
        data-testid="atlas-administrative-toggle"
        title="显示或隐藏行政区界线和地名"
        aria-label="行政区界线和地名"
        :aria-pressed="String(showAdministrative)"
        :variant="showAdministrative ? 'primary' : 'ghost'"
        size="small"
        @click="toggleAdministrative"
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
        <image
          v-if="administrativeImage"
          :key="administrativeImage"
          class="dialect-map__image dialect-map__administrative"
          :src="administrativeImage"
          mode="scaleToFill"
          aria-hidden="true"
          @error="boundaryFailed = true"
        />
        <text
          v-for="label in administrativeLabels"
          :key="label.id"
          class="dialect-map__administrative-label"
          :class="'dialect-map__administrative-label--' + label.tier"
          :style="markerStyle(label)"
          aria-hidden="true"
        >
          {{ label.name }}
        </text>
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
          <template v-if="marker.number">
            <view
              v-if="marker.line"
              class="dialect-map__leader"
              :style="marker.line"
              aria-hidden="true"
            />
            <view
              class="dialect-map__number dialect-map__callout"
              :class="{ 'dialect-map__number--active': containsSelected(marker)
                || marker.preview?.pointId === activeId }"
              :style="marker.offset"
              role="button"
              tabindex="0"
              :aria-label="markerLabel(marker)"
              :aria-pressed="String(containsSelected(marker))"
              @click="selectMarker(marker)"
              @keydown.enter.space.prevent="selectMarker(marker)"
            >
              {{ marker.number }}
            </view>
          </template>
          <view
            v-else-if="marker.preview"
            class="dialect-map__bubble"
            :class="{ 'dialect-map__bubble--playing': marker.preview.pointId === activeId }"
            @click="selectMarker(marker)"
          >
            <view
              class="dialect-map__town"
              role="button"
              tabindex="0"
              :aria-label="markerLabel(marker)"
              @keydown.enter.space.stop.prevent="selectMarker(marker)"
            >
              <view
                class="dialect-map__dot"
                :style="{ backgroundColor: marker.preview.color }"
              />
              <text class="dialect-map__short">
                {{ marker.preview.location }}
              </text>
            </view>
            <view class="dialect-map__pronunciation">
              <text class="dialect-map__short">
                {{ marker.preview.writing }}
              </text>
              <InlinePhonetic
                v-if="marker.preview.recordingId"
                :key="marker.preview.uid"
                compact
                :uid="marker.preview.uid"
                :label="marker.preview.location + ' ' + marker.preview.writing"
                :recording-id="marker.preview.recordingId"
                :romanization="marker.preview.pinyin || (marker.preview.planned
                  ? '本调待核' : marker.preview.ipa)"
                size="sm"
              />
              <text
                v-else-if="marker.preview.pinyin || marker.preview.ipa"
                class="dialect-map__short"
              >
                {{ marker.preview.pinyin || (marker.preview.planned
                  ? '本调待核' : marker.preview.ipa) }}
              </text>
            </view>
          </view>
          <BaseButton
            v-else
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
            v-if="marker.label && !marker.preview"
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
        toolbar
        icon="copy"
        title="复制来源网址"
        aria-label="复制来源网址"
        variant="ghost"
        size="extra-small"
        @click="copyAttribution"
      />
      <!-- #endif -->
    </view>
    <view
      v-if="numbered"
      class="dialect-map__legend"
      aria-label="地点与当地写法"
    >
      <view
        v-for="marker in markers"
        :key="markerKey(marker)"
        class="dialect-map__legend-row"
        :class="{ 'dialect-map__legend-row--active': containsSelected(marker)
          || marker.preview?.pointId === activeId }"
        role="button"
        tabindex="0"
        :aria-label="markerLabel(marker)"
        :aria-pressed="String(containsSelected(marker))"
        @click="selectMarker(marker)"
        @keydown.enter.space.prevent="selectMarker(marker)"
      >
        <text
          class="dialect-map__number"
          :style="{ borderColor: marker.preview?.color }"
        >
          {{ marker.number }}
        </text>
        <view class="dialect-map__legend-label">
          <text>{{ marker.place }}</text>
          <text
            v-if="!oneSharedForm"
            class="dialect-map__forms"
          >
            {{ marker.forms }}
          </text>
        </view>
      </view>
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
import InlinePhonetic from './InlinePhonetic.vue';

// Keep the map anchor at the projection. Only the numbered label moves, with
// a leader back to its anchor if a neighbour would cover the label.
function callouts(projected, previews, width, height) {
  const occupied = [];
  return projected.map(({ point, x, y }, index) => {
    const preview = previews[atlasPointId(point)];
    const px = width * x;
    const py = height * y;
    let best;
    const consider = (left, top) => {
      if (left < 16 || top < 16 || left > width - 16 || top > height - 16) return;
      const distance = Math.hypot(left - px, top - py);
      if (best && distance >= best.distance) return;
      if (occupied.some((pos) => Math.hypot(pos.left - left, pos.top - top) < 33)) return;
      best = { left, top, distance };
    };
    consider(px, py);
    if (!best) {
      for (let top = 18; top <= height - 16; top += 35) {
        for (let left = 18; left <= width - 16; left += 35) consider(left, top);
      }
    }
    const pos = best || { left: px, top: py, distance: 0 };
    occupied.push(pos);
    const dx = pos.left - px;
    const dy = pos.top - py;
    const forms = preview?.writings || [preview?.writing];
    return {
      x,
      y,
      points: [point],
      preview,
      number: index + 1,
      place: preview?.accentTitle || point.name || preview?.location
        || atlasPointTitle(point, 'dialect', true),
      forms: [...new Set(forms.filter(Boolean))].join('、') || '写法待补',
      offset: { left: `${dx}px`, top: `${dy}px`, borderColor: preview?.color },
      line: pos.distance ? {
        width: `${pos.distance}px`, transform: `rotate(${Math.atan2(dy, dx)}rad)`,
      } : null,
    };
  });
}

function boxAt(x, y, width, height) {
  return {
    left: x - width / 2, right: x + width / 2, top: y - height / 2, bottom: y + height / 2,
  };
}

function administrativeText(labels, extent, markers, width, height, level) {
  const occupied = markers.flatMap((marker) => {
    const x = marker.x * width;
    const y = marker.y * height;
    if (marker.number) {
      return [
        boxAt(x, y, 14, 14),
        boxAt(x + parseFloat(marker.offset.left), y + parseFloat(marker.offset.top), 38, 38),
      ];
    }
    if (marker.preview) return [boxAt(x, y, 146, 78)];
    const pin = boxAt(x, y, 40, 40);
    if (!marker.label) return [pin];
    const { left, top, width: size } = marker.label;
    return [pin, {
      left: x + left, right: x + left + size, top: y + top, bottom: y + top + 24,
    }];
  });
  const priorities = {
    city: 0, district: 1, neighbor: 2, town: 3,
  };
  const offsets = [
    [0, 0], [0, -18], [0, 18], [-22, 0], [22, 0],
    [-22, -18], [22, -18], [-22, 18], [22, 18], [0, -32], [0, 32],
  ];
  const fits = (box) => box.left >= 1 && box.top >= 1
    && box.right <= width - 1 && box.bottom <= height - 1;
  const intersects = (a, b) => a.left < b.right && a.right > b.left
    && a.top < b.bottom && a.bottom > b.top;
  return projectAtlasPoints(labels, extent)
    .filter(({ point }) => point.name && (point.level < 8 || level >= 2))
    .sort((a, b) => priorities[a.point.tier] - priorities[b.point.tier])
    .flatMap(({ point, x, y }) => {
      const size = Array.from(point.name).length * 13 + 8;
      const cx = Math.max(size / 2 + 1, Math.min(width - size / 2 - 1, x * width));
      const cy = Math.max(10, Math.min(height - 10, y * height));
      const candidates = offsets.map(([dx, dy]) => boxAt(cx + dx, cy + dy, size, 18));
      const available = candidates.find((box) => (
        fits(box) && !occupied.some((other) => intersects(box, other))
      ));
      if (!available) return [];
      occupied.push(available);
      return [{
        ...point,
        x: (available.left + size / 2) / width,
        y: (available.top + 9) / height,
      }];
    });
}

export default {
  components: { BaseButton, InlinePhonetic },
  props: {
    points: { type: Array, default: () => [] },
    bounds: { type: Object, default: null },
    basemap: { type: Object, default: null },
    administrative: { type: Object, default: null },
    administrativeVisible: { type: Boolean, default: undefined },
    attribution: { type: String, default: '' },
    attributionUrl: { type: String, default: '' },
    layer: { type: String, default: 'dialect' },
    selectedId: { type: String, default: '' },
    highlightedIds: { type: Array, default: () => [] },
    activeId: { type: String, default: '' },
    previews: { type: Object, default: null },
    markerLabels: { type: Object, default: () => ({}) },
    preview: Boolean,
  },
  emits: ['select', 'legend-visible', 'update:administrativeVisible'],
  data() {
    return {
      theme: resolveTheme(),
      imageFailed: false,
      imageLoaded: false,
      imageAttempt: 0,
      administrativeOn: true,
      boundaryFailed: false,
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
      const dimensions = this.administrative;
      const layerAspect = dimensions?.height ? dimensions.width / dimensions.height : 0;
      return Math.round(this.width / (this.imageAspect || layerAspect || boundsAspect || 1.2));
    },
    projected() { return projectAtlasPoints(this.points, this.bounds); },
    withWords() { return !!this.previews && Object.keys(this.previews).length > 0; },
    wordPoints() {
      if (!this.withWords) return [];
      const places = new Map();
      this.projected.forEach((position) => {
        const id = atlasPointId(position.point);
        if (this.highlightedIds.length && !this.previews[id]) return;
        if (!places.has(id)) places.set(id, position);
      });
      return [...places.values()];
    },
    oneSharedForm() {
      return this.numbered && this.markers.length > 1
        && this.markers.every((marker) => marker.forms === this.markers[0].forms)
        && (this.markers[0].preview?.writings || []).length === 1;
    },
    numbered() {
      if (!this.withWords) return false;
      const width = this.width * this.scale;
      const height = this.height * this.scale;
      return this.wordPoints.some(({ x, y }, index, all) => (
        Math.min(x, 1 - x) * width < 71 || Math.min(y, 1 - y) * height < 37
        || all.some((other, i) => i < index && Math.abs(other.x - x) * width < 144
          && Math.abs(other.y - y) * height < 76)
      ));
    },
    markers() {
      const width = this.width * this.scale;
      const height = this.height * this.scale;
      if (this.numbered) return callouts(this.wordPoints, this.previews, width, height);
      if (this.withWords) {
        return this.wordPoints.map(({ point, x, y }) => ({
          x, y, points: [point], preview: this.previews[atlasPointId(point)],
        }));
      }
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
    boundarySource() {
      const { dark, light } = this.administrative || {};
      return this.theme === 'dark' ? dark || light : light;
    },
    administrativeAvailable() { return Boolean(this.extent && this.boundarySource); },
    showAdministrative() { return this.administrativeVisible ?? this.administrativeOn; },
    administrativeImage() {
      return this.administrativeAvailable && this.showAdministrative && !this.boundaryFailed
        ? this.boundarySource : '';
    },
    administrativeLabels() {
      if (!this.administrativeAvailable || !this.showAdministrative) return [];
      const labels = Array.isArray(this.administrative.labels) ? this.administrative.labels : [];
      return administrativeText(
        labels,
        this.extent,
        this.markers,
        this.width * this.scale,
        this.height * this.scale,
        this.level,
      );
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
    numbered: {
      immediate: true,
      handler(value) { this.$emit('legend-visible', value); },
    },
    layer() {
      this.overlap = [];
      this.zoomTo(0);
    },
    activeId(id) {
      if (!id || !this.level) return;
      const marker = this.markers.find((item) => item.preview?.pointId === id);
      if (marker) {
        this.panLeft = Math.max(0, this.width * (marker.x * this.scale - 0.5));
        this.panTop = Math.max(0, this.height * (marker.y * this.scale - 0.5));
      }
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
    boundarySource() { this.boundaryFailed = false; },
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
    toggleAdministrative() {
      this.administrativeOn = !this.showAdministrative;
      this.boundaryFailed = false;
      this.$emit('update:administrativeVisible', this.administrativeOn);
    },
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
        const writing = marker.forms || this.markerLabels[atlasPointId(pin)];
        return [marker.number, writing, this.placeLabel(pin, true)].filter(Boolean).join(' · ');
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
  padding-inline: 10px;
  margin: 0;
  max-width: 100%;
  white-space: normal;
  overflow-wrap: anywhere;
  height: auto;
  min-height: 36px;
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
.dialect-map__administrative-label {
  position: absolute;
  transform: translate(-50%, -50%);
  pointer-events: none;
  white-space: nowrap;
  padding: 1px 4px;
  border-radius: 3px;
  background: var(--surface-color);
  color: var(--text-color);
  font-size: 12px;
  line-height: 16px;
  opacity: 0.92;
}
.dialect-map__administrative-label--city { font-weight: 700; }
.dialect-map__administrative-label--town,
.dialect-map__administrative-label--neighbor { font-size: 11px; }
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
.dialect-map__bubble {
  cursor: pointer;
  position: absolute;
  display: grid;
  justify-items: center;
  width: 140px;
  max-height: 72px;
  padding: 2px 4px;
  box-sizing: border-box;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-color);
  color: var(--text-color);
  transform: translate(-50%, -50%);
  font-size: var(--font-size-sm);
  line-height: 1.2;
}
.dialect-map__spot--selected .dialect-map__bubble,
.dialect-map__spot--highlighted .dialect-map__bubble {
  background: var(--accent-subtle-color);
  border-color: var(--accent-color);
}
.dialect-map__bubble--playing {
  transform: translate(-50%, -50%) scale(1.04);
  box-shadow: 0 0 0 2px var(--accent-color), 0 0 12px var(--accent-subtle-color);
}
.dialect-map__pronunciation, .dialect-map__town {
  display: flex;
  min-width: 0;
  max-width: 100%;
  align-items: center;
  gap: 4px;
  font-weight: 700;
}
.dialect-map__town { min-height: 24px; color: var(--text-secondary-color); cursor: pointer; }
.dialect-map__town:focus-visible { outline: 2px solid var(--accent-color); }
.dialect-map__dot { width: 7px; height: 7px; border-radius: 50%; flex: none; }
.dialect-map__short {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.dialect-map__pronunciation :deep(.phonetic) { min-width: 0; max-width: 94px; font-weight: 400; }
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
.dialect-map__leader {
  position: absolute;
  transform-origin: left center;
  height: 2px;
  background: var(--text-color);
  box-shadow: 0 0 0 1px var(--surface-color);
  pointer-events: none;
}
.dialect-map__leader::before {
  content: '';
  position: absolute;
  inset: -2px auto auto -3px;
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--text-color);
}
.dialect-map__number {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 26px;
  height: 26px;
  flex: none;
  box-sizing: border-box;
  border: 3px solid var(--accent-color);
  border-radius: 50%;
  background: var(--surface-color);
  color: var(--text-color);
  font-size: 13px;
  font-weight: 800;
}
.dialect-map__callout {
  position: absolute;
  z-index: 2;
  transform: translate(-50%, -50%);
  width: 29px;
  height: 29px;
  box-shadow: 0 0 0 2px var(--surface-color), 0 2px 6px var(--veil-color);
  cursor: pointer;
}
.dialect-map__legend {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(132px, 100%), 1fr));
  gap: 4px;
}
.dialect-map__legend-row {
  display: flex;
  align-items: center;
  gap: 7px;
  padding: 5px;
  border-radius: var(--radius-sm);
  background: var(--surface-subtle-color);
  cursor: pointer;
}
.dialect-map__legend-label {
  display: grid;
  min-width: 0;
  color: var(--text-secondary-color);
  font-size: var(--font-size-xs);
  overflow-wrap: anywhere;
}
.dialect-map__forms {
  color: var(--text-color);
  font-size: var(--font-size-base);
  font-weight: 700;
}
.dialect-map__legend-row--active { background: var(--accent-subtle-color); }
.dialect-map__number--active,
.dialect-map__legend-row--active,
.dialect-map__callout:focus-visible,
.dialect-map__legend-row:focus-visible { outline: 2px solid var(--text-color); }
</style>
