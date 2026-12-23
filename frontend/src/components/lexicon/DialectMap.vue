<template>
  <view
    v-if="markers.length"
    class="dialect-map"
  >
    <view
      v-if="basemapMessage"
      class="dialect-map__basemap-status"
      :class="{ 'dialect-map__basemap-status--failed': imageFailed }"
      role="status"
      aria-live="polite"
    >
      <text>{{ basemapMessage }}</text>
      <BaseButton
        v-if="imageFailed && imageAvailable"
        text="重试底图"
        variant="ghost"
        size="small"
        @click="retryBasemap"
      />
    </view>
    <BaseButton
      v-if="mixed"
      variant="ghost"
      size="small"
      :text="radial ? '返回有坐标的地点' : '查看全部口音（含未定位）'"
      @click="showAll = !showAll"
    />
    <view class="dialect-map__frame">
      <view
        ref="viewport"
        class="dialect-map__viewport"
        :style="{ aspectRatio: aspect }"
        :class="{
          'dialect-map__viewport--dragging': camera.isDragging,
          'dialect-map__viewport--animated': animated,
        }"
        tabindex="0"
        role="group"
        aria-label="点位地图，方向键平移，加减键缩放，Home 恢复全图"
        @touchstart="startTouch"
        @touchmove.stop.prevent="moveTouch"
        @touchend="finishTouch"
        @touchcancel="cancelGesture"
      >
        <view
          class="dialect-map__stage"
          :style="stageStyle"
        >
          <DialectTopologyCanvas
            v-if="!imageAvailable || imageFailed"
            :nodes="backgroundNodes"
            :radial="radial"
          />
          <image
            v-if="imageAvailable && !imageFailed"
            :key="imageKey"
            :data-image-key="imageKey"
            class="dialect-map__image"
            :src="background"
            mode="aspectFit"
            aria-hidden="true"
            @load="readAspect"
            @error="failBasemap"
          />
          <image
            v-if="administrativeImage"
            :key="administrativeImage"
            class="dialect-map__image dialect-map__administrative"
            :src="administrativeImage"
            mode="aspectFit"
            aria-hidden="true"
            @error="boundaryFailed = true"
          />
          <text
            v-for="label in administrativeLabels"
            :key="label.id"
            class="dialect-map__administrative-label"
            :class="'dialect-map__administrative-label--' + label.tier"
            :style="position(label, true)"
            aria-hidden="true"
          >
            {{ label.name }}
          </text>
          <view
            v-for="marker in markers"
            :key="marker.key"
            class="dialect-map__spot"
            :class="{
              'dialect-map__spot--silent': marker.preview?.silent && marker.points.length === 1,
              'dialect-map__spot--square': marker.preview?.shape === 'square',
              'dialect-map__spot--ring': marker.preview?.shape === 'ring',
              'dialect-map__spot--selected': contains(marker, selectedId),
              'dialect-map__spot--playing': contains(marker, activeId),
              'dialect-map__spot--highlighted': highlighted(marker),
              'dialect-map__spot--community': marker.communityHint && marker.points.length === 1,
            }"
            :style="position(marker)"
          >
            <view
              class="dialect-map__anchor"
              :style="{ backgroundColor: marker.preview?.color }"
              aria-hidden="true"
            />
            <view
              class="dialect-map__bubble"
              :style="bubbleStyle(marker)"
            >
              <view
                class="dialect-map__reading"
                role="button"
                tabindex="0"
                :aria-label="markerLabel(marker)"
                :title="communityTitle(marker)"
                :aria-pressed="String(contains(marker, selectedId))"
                @click.stop="selectMarker(marker)"
              >
                <view class="dialect-map__word">
                  <view
                    class="dialect-map__dot"
                    :style="{ backgroundColor: marker.preview?.color }"
                  />
                  <text class="dialect-map__short">
                    {{ readingNumbers[marker.preview?.pointId] || marker.title }}
                  </text>
                  <text
                    v-if="marker.points.length > 1 && !marker.packed"
                    class="dialect-map__count"
                    :class="{ 'dialect-map__count--community': marker.communityHint }"
                  >
                    +{{ marker.points.length - 1 }}点
                  </text>
                </view>
                <text
                  v-if="marker.packed"
                  class="dialect-map__count"
                  :class="{ 'dialect-map__count--community': marker.communityHint }"
                >
                  +{{ marker.points.length - 1 }}点
                </text>
                <text
                  v-else-if="marker.caption || marker.preview?.reading"
                  class="dialect-map__short dialect-map__town"
                >
                  {{ marker.caption || marker.preview.location }}
                </text>
              </view>
              <InlinePhonetic
                v-if="marker.preview?.recordingId"
                :key="marker.preview.uid"
                icon-only
                :uid="marker.preview.uid"
                :label="audioLabel(marker)"
                :recording-id="marker.preview.recordingId"
                size="sm"
              />
            </view>
          </view>
        </view>
      </view>
      <view
        class="dialect-map__toolbar"
        :class="{ 'dialect-map__toolbar--narrow': width < 345 }"
      >
        <view class="dialect-map__tour">
          <slot name="tour" />
        </view>
        <view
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
            :disabled="camera.scale >= maxScale"
            @click="zoomBy(1.35)"
          />
          <BaseButton
            toolbar
            icon="zoom-out"
            title="缩小地图"
            aria-label="缩小地图"
            variant="ghost"
            size="small"
            :disabled="camera.scale <= 1"
            @click="zoomBy(1 / 1.35)"
          />
          <text class="dialect-map__scale">
            {{ camera.scale.toFixed(1) }}×
          </text>
          <BaseButton
            toolbar
            icon="fullscreen"
            title="恢复全图"
            aria-label="恢复全图"
            variant="ghost"
            size="small"
            @click="resetCamera"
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
      </view>
    </view>
    <view
      v-if="readingLegend.length"
      class="dialect-map__readings"
      role="group"
      aria-label="点位与完整读音"
    >
      <view
        v-for="item in readingLegend"
        :key="item.id"
        class="dialect-map__legend-row"
        role="button"
        tabindex="0"
        :aria-pressed="String(item.id === selectedId)"
        @tap="$emit('select', item.point)"
        @keydown.enter.space.prevent="$emit('select', item.point)"
      >
        <text class="dialect-map__number">
          {{ readingNumbers[item.id] }}
        </text>
        <view>
          <text class="dialect-map__location">
            {{ item.preview.location }}
          </text>
          <text class="dialect-map__transcription">
            {{ item.preview.reading }}
          </text>
        </view>
      </view>
    </view>
    <view
      v-if="communityLegend"
      class="dialect-map__legend"
      role="note"
    >
      <view
        class="dialect-map__dot"
        aria-hidden="true"
      />
      <text>{{ communityLegend }}</text>
    </view>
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
      v-if="overlap.length > 1"
      class="dialect-map__overlap"
      role="group"
      aria-label="相邻地点"
    >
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
</template>

<script>
import DialectTopologyCanvas from '@/components/atlas/DialectTopologyCanvas.vue';
import BaseButton from '@/components/BaseButton.vue';
import { resolveTheme } from '@/services/theme';
import { setClipboard } from '@/utils/clipboard';
import {
  atlasChoiceLabel, atlasPlaceLabel, atlasPointId, projectAtlasPoints, safeAtlasAttribution,
  radialAtlasPoints, validAtlasBounds,
} from '@/utils/dialectAtlas';
import {
  atlasFrame, DRAG_DISTANCE, focusCamera, MAX_SCALE, panCamera, resizeCamera,
  touchAnchor, zoomCamera,
} from '@/utils/atlasCamera';
import { atlasMarkers, intersects } from '@/utils/atlasMarkers';
import InlinePhonetic from './InlinePhonetic.vue';

function administrativeText(labels, extent, markers, width, height, scale) {
  const occupied = markers.map((marker) => marker.box);
  const priorities = {
    city: 0, district: 1, neighbor: 2, town: 3,
  };
  return projectAtlasPoints(labels, extent)
    .filter(({ point }) => point.name && (point.level < 8 || scale >= 2))
    .sort((a, b) => priorities[a.point.tier] - priorities[b.point.tier])
    .flatMap(({ point, x, y }) => {
      const half = (Array.from(point.name).length * 13 + 8) / 2;
      const cx = x * width;
      const cy = y * height;
      const box = {
        left: cx - half, right: cx + half, top: cy - 9, bottom: cy + 9,
      };
      if (box.left < 0 || box.top < 0 || box.right > width || box.bottom > height
        || occupied.some((other) => intersects(box, other))) return [];
      occupied.push(box);
      return [{ ...point, x, y }];
    });
}

function layerAspect(layer) {
  return layer?.width > 0 && layer?.height > 0 ? layer.width / layer.height : 0;
}

export default {
  components: { BaseButton, DialectTopologyCanvas, InlinePhonetic },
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
  emits: ['select', 'update:administrativeVisible'],
  data() {
    return {
      showAll: false,
      theme: resolveTheme(),
      imageFailed: false,
      imageLoaded: false,
      imageAttempt: 0,
      administrativeOn: true,
      boundaryFailed: false,
      width: 320,
      height: 340,
      imageAspect: 0,
      camera: {
        scale: 1, tx: 0, ty: 0, isDragging: false,
      },
      animated: false,
      maxScale: MAX_SCALE,
      overlap: [],
    };
  },
  computed: {
    extent() { return this.radial ? null : validAtlasBounds(this.bounds); },
    aspect() {
      if (this.radial) return 1;
      const { extent } = this;
      const boundsAspect = extent && (extent.east - extent.west) / (extent.north - extent.south);
      return this.imageAspect || layerAspect(this.basemap)
        || layerAspect(this.administrative) || boundsAspect || 1.2;
    },
    frame() { return atlasFrame(this.width, this.height, this.aspect); },
    geographic() { return projectAtlasPoints(this.points, this.bounds); },
    mixed() {
      return this.layer === 'dialect' && this.geographic.length > 0
        && this.geographic.length < this.points.length;
    },
    radial() {
      return this.layer === 'dialect' && (!this.geographic.length || (this.showAll && this.mixed));
    },
    projected() { return this.radial ? radialAtlasPoints(this.points) : this.geographic; },
    backgroundNodes() {
      return this.projected.filter(({ point }) => (
        !this.highlightedIds.length || !this.previews || this.previews[atlasPointId(point)]
      )).map(({ x, y, ring }) => ({ x, y, ring }));
    },
    markers() {
      return atlasMarkers(this.projected, {
        previews: this.previews,
        activeId: this.activeId,
        selectedId: this.selectedId,
        viewportHeight: this.height,
        markerLabels: this.markerLabels,
        highlightedIds: this.highlightedIds,
        layer: this.layer,
        width: this.frame.stageWidth * this.camera.scale,
        height: this.frame.stageHeight * this.camera.scale,
        scale: this.camera.scale,
      });
    },
    readingLegend() {
      if (!this.previews) return [];
      const visible = new Set(this.markers.flatMap((marker) => marker.points.map(atlasPointId)));
      return this.points.flatMap((point) => {
        const id = atlasPointId(point);
        const preview = this.previews[id];
        return visible.has(id) && preview?.reading && preview.pointId === id
          ? [{ id, point, preview }] : [];
      });
    },
    readingNumbers() {
      return Object.fromEntries(this.readingLegend.map((item, i) => [item.id, i + 1]));
    },
    visible() { return this.markers.length > 0; },
    communityLegend() { return this.markers.find((item) => item.communityHint)?.communityHint; },
    stageStyle() {
      const { tx, ty, scale } = this.camera;
      return {
        width: `${this.frame.stageWidth}px`,
        height: `${this.frame.stageHeight}px`,
        aspectRatio: this.aspect,
        transform: `translate3d(${tx}px, ${ty}px, 0) scale(${scale})`,
      };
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
        this.frame.stageWidth * this.camera.scale,
        this.frame.stageHeight * this.camera.scale,
        this.camera.scale,
      );
    },
    imageKey() { return `${this.background || ''}:${this.imageAttempt}`; },
    imageAvailable() { return Boolean(this.background && this.extent); },
    basemapMessage() {
      if (this.radial) return '口音关系示意 · 按方言分组，位置不代表地理方位';
      if (!this.imageAvailable) return '底图暂不可用 · 按经纬度显示地点';
      if (this.imageFailed) return '底图加载失败，地点点位仍可选择。';
      return this.imageLoaded ? '' : '底图加载中，地点点位可先选择。';
    },
    safeAttributionUrl() { return safeAtlasAttribution(this.attributionUrl); },
  },
  watch: {
    layer() { this.showAll = false; this.resetCamera(); },
    radial() { this.resetCamera(); },
    frame(next, previous) {
      this.move(resizeCamera(this.camera, previous, next));
      this.cancelGesture();
    },
    visible(value) {
      if (value) this.$nextTick(this.connect);
      else this.disconnect?.();
    },
    activeId(id) { this.reveal(id); },
    selectedId(id) {
      if (!this.overlap.some((point) => atlasPointId(point) === id)) this.overlap = [];
      this.reveal(id);
    },
    points(points) {
      const ids = new Set(points.map(atlasPointId));
      this.overlap = this.overlap.filter((point) => ids.has(atlasPointId(point)));
    },
    background() {
      this.imageFailed = false;
      this.imageLoaded = false;
      this.imageAspect = 0;
    },
    boundarySource() { this.boundaryFailed = false; },
  },
  mounted() {
    this.move(focusCamera(this.frame));
    this.rect = { left: 0, top: 0 };
    if (typeof uni !== 'undefined') {
      uni.$on?.('theme-change', this.updateTheme);
      uni.onWindowResize?.(this.measure);
    }
    if (this.visible) this.connect();
  },
  beforeUnmount() {
    this.disconnect?.();
    if (typeof uni !== 'undefined') {
      uni.$off?.('theme-change', this.updateTheme);
      uni.offWindowResize?.(this.measure);
    }
  },
  methods: {
    pointKey: atlasPointId,
    placeLabel(point, full = false) {
      return atlasChoiceLabel(point, this.layer, full, this.previews?.[atlasPointId(point)]);
    },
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
      if (!this.currentImageEvent(event)) return;
      this.imageFailed = true;
      this.imageLoaded = false;
    },
    retryBasemap() {
      this.imageFailed = false;
      this.imageLoaded = false;
      this.imageAttempt += 1;
    },
    updateTheme(change) { this.theme = change?.resolved || resolveTheme(); },
    readAspect(event) {
      if (!this.currentImageEvent(event)) return;
      this.imageAspect = layerAspect(event.detail);
      this.imageLoaded = true;
    },
    communityTitle(marker) {
      if (!marker.communityHint) return '';
      return marker.points.length > 1 ? `含“${marker.communityHint}”的地点` : marker.communityHint;
    },
    markerLabel(marker) {
      const names = marker.points.slice(0, 3)
        .map((point) => atlasPlaceLabel(point, this.layer, true));
      const action = marker.packed ? '选择相邻地点，共' : '放大查看';
      const hint = marker.points.length > 1 ? `${action}${marker.points.length}个地点` : '';
      const reading = marker.preview?.reading;
      const state = marker.preview?.silent ? '暂无录音' : '';
      return [reading || marker.title, state, this.communityTitle(marker), hint, ...names]
        .filter(Boolean).join(' · ');
    },
    audioLabel({ preview, title }) {
      return [preview.accentTitle || preview.location, title, preview.pinyin || preview.ipa]
        .filter(Boolean).join(' ');
    },
    position({ x, y }, label = false) {
      const offset = label ? ' translate(-50%, -50%)' : '';
      return {
        left: `${x * 100}%`,
        top: `${y * 100}%`,
        transform: `translate3d(0, 0, 0) scale(${1 / this.camera.scale})${offset}`,
      };
    },
    bubbleStyle(marker) {
      return {
        left: `${marker.dx}px`,
        top: `${marker.dy}px`,
        width: `${marker.size}px`,
      };
    },
    contains(marker, id) {
      return !!id && marker.points.some((point) => atlasPointId(point) === id);
    },
    highlighted(marker) {
      return marker.points.some((point) => this.highlightedIds.includes(atlasPointId(point)));
    },
    selectMarker(marker) {
      if (this.ignoreClickUntil > Date.now()) return;
      const { points } = marker;
      this.overlap = marker.packed ? points.slice() : [];
      if (points.length > 1) {
        const scale = Math.min(MAX_SCALE, Math.max(2.2, this.camera.scale * 1.6));
        this.move(focusCamera(this.frame, marker, scale), true);
      } else this.$emit('select', points[0]);
    },
    reveal(id) {
      if (!id || this.camera.isDragging) return;
      if (this.mixed && !this.showAll
        && !this.geographic.some(({ point }) => atlasPointId(point) === id)
        && this.points.some((point) => atlasPointId(point) === id)) {
        this.showAll = true;
        this.$nextTick(() => this.reveal(id));
        return;
      }
      const marker = this.markers.find((item) => this.contains(item, id));
      if (!marker) return;
      const { scale, tx, ty } = this.camera;
      const { box } = marker;
      if (scale > 1 || box.left + tx < 0 || box.right + tx > this.width
        || box.top + ty < 48 || box.bottom + ty > this.height) {
        this.move(focusCamera(this.frame, marker, scale), true);
      }
    },
    move(next, animate = false) {
      this.animated = animate;
      Object.assign(this.camera, next);
    },
    resetCamera() {
      this.overlap = [];
      this.move(focusCamera(this.frame), true);
    },
    zoomBy(factor) {
      const center = { x: this.width / 2, y: this.height / 2 };
      this.move(zoomCamera(this.camera, this.frame, this.camera.scale * factor, center), true);
    },
    keyboard(event) {
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      if (event.target !== this.viewport) {
        if (event.target.classList?.contains('dialect-map__reading')
          && (event.key === 'Enter' || event.key === ' ')) {
          event.preventDefault();
          event.stopPropagation();
          this.ignoreClickUntil = 0;
          if (!event.repeat) event.target.click();
        }
        return;
      }
      const arrows = {
        ArrowUp: [0, 40], ArrowDown: [0, -40], ArrowLeft: [40, 0], ArrowRight: [-40, 0],
      };
      const { scale, tx, ty } = this.camera;
      if (arrows[event.key]) {
        const [dx, dy] = arrows[event.key];
        this.move(panCamera(this.frame, scale, tx + dx, ty + dy), true);
      } else if (event.key === '+' || event.key === '=') this.zoomBy(1.35);
      else if (event.key === '-') this.zoomBy(1 / 1.35);
      else if (event.key === 'Home' || event.key === '0') this.resetCamera();
      else return;
      event.preventDefault();
    },
    measure(callback) {
      const apply = (rect) => {
        if (!rect?.width || !rect?.height) return;
        this.rect = rect;
        this.width = rect.width;
        this.height = rect.height;
        if (typeof callback === 'function') callback(rect);
      };
      // #ifdef H5
      if (this.viewport) {
        apply(this.viewport.getBoundingClientRect());
        return;
      }
      // #endif
      if (typeof uni === 'undefined') return;
      uni.createSelectorQuery?.().in(this).select('.dialect-map__viewport')
        .boundingClientRect(apply)
        .exec();
    },
    connect() {
      // #ifdef H5
      const element = this.$refs.viewport?.$el || this.$refs.viewport;
      if (element?.addEventListener) {
        this.disconnect?.();
        this.viewport = element;
        const resize = window.ResizeObserver && new window.ResizeObserver(this.measure);
        resize?.observe(element);
        // Native registration is needed for a cancellable wheel listener
        // and to suppress synthetic clicks before they reach audio controls.
        element.addEventListener('wheel', this.wheel, { passive: false });
        element.addEventListener('pointerdown', this.pointerDown);
        element.addEventListener('keydown', this.keyboard);
        element.addEventListener('click', this.captureClick, true);
        this.disconnect = () => {
          resize?.disconnect();
          this.cancelGesture();
          element.removeEventListener('wheel', this.wheel);
          element.removeEventListener('pointerdown', this.pointerDown);
          element.removeEventListener('keydown', this.keyboard);
          element.removeEventListener('click', this.captureClick, true);
          this.viewport = null;
        };
      }
      // #endif
      this.measure();
    },
    wheel(event) {
      event.preventDefault();
      const rect = this.viewport.getBoundingClientRect();
      const anchor = { x: event.clientX - rect.left, y: event.clientY - rect.top };
      const unit = [1, 16, this.height][event.deltaMode] || 1;
      const scale = this.camera.scale * Math.exp(-event.deltaY * unit * 0.0018);
      this.move(zoomCamera(this.camera, this.frame, scale, anchor));
    },
    captureClick(event) {
      if (this.ignoreClickUntil > Date.now()) {
        event.preventDefault();
        event.stopImmediatePropagation();
      }
    },
    pointerDown(event) {
      if (event.pointerType === 'touch' || event.button !== 0 || this.gesture) return;
      this.ignoreClickUntil = 0;
      this.pointer = event.pointerId;
      this.beginGesture({ x: event.clientX, y: event.clientY });
      // #ifdef H5
      window.addEventListener('pointermove', this.pointerMove);
      window.addEventListener('pointerup', this.pointerUp);
      window.addEventListener('pointercancel', this.pointerUp);
      window.addEventListener('blur', this.cancelGesture);
      // #endif
    },
    pointerMove(event) {
      if (event.pointerId !== this.pointer) return;
      this.drag({ x: event.clientX, y: event.clientY });
    },
    pointerUp(event) {
      if (event.pointerId === this.pointer) this.cancelGesture();
    },
    startTouch(event) {
      const { touches } = event;
      if (!touches.length) return;
      if (touches.length === 1) this.ignoreClickUntil = 0;
      this.beginGesture(touchAnchor(touches, this.rect));
      if (touches.length > 1) {
        // Re-read the offset after the surrounding page or detail pane scrolled.
        const { gesture } = this;
        this.measure((rect) => {
          if (this.gesture === gesture) this.gesture.anchor = touchAnchor(touches, rect);
        });
      }
    },
    moveTouch(event) {
      if (event.touches.length) this.drag(touchAnchor(event.touches, this.rect));
    },
    finishTouch(event) {
      if (event.touches.length) this.beginGesture(touchAnchor(event.touches, this.rect));
      else this.cancelGesture();
    },
    beginGesture(anchor) {
      this.gesture = { camera: { ...this.camera }, anchor };
      if (anchor.distance) this.camera.isDragging = true;
    },
    drag(target) {
      if (!this.gesture) return;
      const { camera, anchor } = this.gesture;
      if (!this.camera.isDragging
        && Math.hypot(target.x - anchor.x, target.y - anchor.y) < DRAG_DISTANCE) return;
      this.camera.isDragging = true;
      const ratio = anchor.distance ? target.distance / anchor.distance : 1;
      const scale = camera.scale * ratio;
      this.move(zoomCamera(camera, this.frame, scale, anchor, target));
    },
    cancelGesture() {
      if (this.camera.isDragging) this.ignoreClickUntil = Date.now() + 350;
      this.camera.isDragging = false;
      this.gesture = null;
      this.pointer = null;
      // #ifdef H5
      window.removeEventListener('pointermove', this.pointerMove);
      window.removeEventListener('pointerup', this.pointerUp);
      window.removeEventListener('pointercancel', this.pointerUp);
      window.removeEventListener('blur', this.cancelGesture);
      // #endif
    },
  },
};
</script>

<style scoped>
.dialect-map {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-1);
  min-width: 0;
}
.dialect-map__basemap-status, .dialect-map__attribution, .dialect-map__overlap {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-1);
  color: var(--text-secondary-color);
  font-size: var(--font-size-xs);
  line-height: 1.5;
}
.dialect-map__basemap-status--failed {
  color: var(--text-color);
  padding-inline-start: var(--space-2);
  border-inline-start: 3px solid var(--warning-color);
}
.dialect-map__basemap-status :deep(.base-button),
.dialect-map__overlap :deep(.base-button) { min-height: 34px; margin: 0; }
.dialect-map__frame {
  position: relative;
  isolation: isolate;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
  overflow: hidden;
}
.dialect-map__viewport {
  position: relative;
  width: 100%;
  height: var(--atlas-map-height, clamp(340px, 46vh, 520px));
  overflow: hidden;
  user-select: none;
  touch-action: none;
  overscroll-behavior: contain;
  cursor: grab;
}
@supports (aspect-ratio: 1) {
  .dialect-map__viewport {
    height: auto;
    min-height: 304px;
    max-height: var(--atlas-map-height, clamp(340px, 46vh, 520px));
  }
}
.dialect-map__viewport--dragging,
.dialect-map__viewport--dragging .dialect-map__reading {
  cursor: grabbing;
}
.dialect-map__viewport:focus-visible {
  outline: 2px solid var(--accent-color);
  outline-offset: -2px;
}
.dialect-map__stage {
  position: absolute;
  left: 0;
  top: 0;
  transform-origin: 0 0;
}
.dialect-map__viewport--animated .dialect-map__stage,
.dialect-map__viewport--animated .dialect-map__spot,
.dialect-map__viewport--animated .dialect-map__administrative-label {
  transition: transform 220ms cubic-bezier(0.22, 1, 0.36, 1);
}
.dialect-map__viewport--dragging .dialect-map__stage { transition: none; }
.dialect-map__image {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
}
.dialect-map__administrative-label {
  position: absolute;
  transform-origin: 0 0;
  pointer-events: none;
  white-space: nowrap;
  padding: 1px 4px;
  border-radius: 3px;
  background: var(--surface-color);
  color: var(--text-color);
  font-size: 12px;
  line-height: 16px;
  opacity: 0.9;
}
.dialect-map__administrative-label--city { font-weight: 700; }
.dialect-map__administrative-label--town,
.dialect-map__administrative-label--neighbor { font-size: 11px; }
.dialect-map__spot {
  position: absolute;
  transform-origin: 0 0;
  backface-visibility: hidden;
  width: 0;
  height: 0;
}
.dialect-map__spot--highlighted { z-index: 1; }
.dialect-map__spot--selected { z-index: 2; }
.dialect-map__spot--playing, .dialect-map__spot:focus-within { z-index: 3; }
.dialect-map__anchor, .dialect-map__dot {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  flex: none;
  background: var(--accent-color);
}
.dialect-map__anchor {
  position: absolute;
  left: -3px;
  top: -3px;
  box-shadow: 0 0 0 1px var(--surface-color);
  pointer-events: none;
}
.dialect-map__legend {
  display: flex;
  align-items: center;
  padding: var(--space-1) var(--space-2);
  gap: var(--space-2);
  font-size: var(--font-size-xs);
  color: var(--text-color);
}
.dialect-map__legend .dialect-map__dot,
.dialect-map__spot--community .dialect-map__dot,
.dialect-map__count--community {
  outline: 1px solid var(--accent-color);
  outline-offset: 2px;
}
.dialect-map__spot--community .dialect-map__dot {
  margin-inline: 3px;
}
.dialect-map__spot--community .dialect-map__anchor::after {
  content: '';
  position: absolute;
  inset: -4px;
  border: 1px solid var(--accent-color);
  border-radius: 50%;
  opacity: 0.65;
  pointer-events: none;
}
@keyframes atlas-community-pulse {
  from { transform: scale(1); opacity: 0.65; }
  to { transform: scale(2); opacity: 0; }
}
@media (prefers-reduced-motion: no-preference) {
  .dialect-map__spot--community .dialect-map__anchor::after {
    animation: atlas-community-pulse 2.2s ease-out 2;
  }
}
.dialect-map__bubble {
  position: absolute;
  display: flex;
  align-items: center;
  height: 46px;
  padding-inline: 4px;
  box-sizing: border-box;
  border: 1px solid var(--border-color);
  border-radius: 12px;
  box-shadow: 0 2px 5px var(--veil-color);
  background: var(--surface-color);
  color: var(--text-color);
  line-height: 1.2;
}
.dialect-map__spot--selected .dialect-map__bubble,
.dialect-map__spot--highlighted .dialect-map__bubble {
  background: var(--accent-subtle-color);
  border-color: var(--accent-color);
}
.dialect-map__spot--playing .dialect-map__bubble,
.dialect-map__bubble:focus-within { outline: 2px solid var(--accent-color); }
.dialect-map__reading {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  flex: 1;
  gap: 2px;
  min-width: 0;
  height: 100%;
  cursor: pointer;
}
.dialect-map__word {
  display: flex;
  align-items: center;
  gap: 3px;
  max-width: 100%;
  font-size: 14px;
  font-weight: 700;
}
.dialect-map__short {
  max-width: 100%;
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.dialect-map__readings { display: grid; gap: 2px; }
.dialect-map__legend-row {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  align-items: center;
  gap: var(--space-2);
  min-height: 44px;
  padding-inline: var(--space-2);
  border-bottom: 1px solid var(--border-color);
  cursor: pointer;
}
.dialect-map__legend-row:focus-visible { outline: 2px solid var(--accent-color); }
.dialect-map__number { font-variant-numeric: tabular-nums; font-weight: 700; }
.dialect-map__location, .dialect-map__transcription { display: block; overflow-wrap: anywhere; }
.dialect-map__location { color: var(--text-secondary-color); font-size: var(--font-size-sm); }
.dialect-map__town {
  color: var(--text-secondary-color);
  font-size: 11px;
}
.dialect-map__count {
  flex: none;
  padding: 2px 4px;
  border-radius: 8px;
  background: var(--accent-subtle-color);
  color: var(--text-color);
  font-size: 11px;
}
.dialect-map__toolbar {
  position: absolute;
  inset: 7px 7px auto;
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 4px;
  pointer-events: none;
}
.dialect-map__tour, .dialect-map__controls { pointer-events: auto; }
.dialect-map__controls {
  display: flex;
  align-items: center;
  padding: 2px;
  border: 1px solid var(--border-color);
  border-radius: 20px;
  background: var(--surface-color);
  background: color-mix(in srgb, var(--surface-color) 88%, transparent);
  backdrop-filter: blur(10px);
}
.dialect-map__controls :deep(.base-button) {
  flex: none;
  width: 36px;
  min-width: 36px;
  min-height: 36px;
  height: 36px;
  margin: 0;
  padding: 0;
}
.dialect-map__toolbar--narrow .dialect-map__controls :deep(.base-button) {
  width: 32px;
  min-width: 32px;
  min-height: 32px;
  height: 32px;
}
.dialect-map__scale {
  min-width: 34px;
  text-align: center;
  font-size: 12px;
  font-weight: 600;
  font-variant-numeric: tabular-nums;
}
.dialect-map__overlap {
  padding: var(--space-2);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
}
/* #ifdef H5 */
.dialect-map__attribution a { color: var(--accent-color); }
@media (prefers-reduced-motion: reduce) {
  .dialect-map__viewport--animated .dialect-map__stage,
  .dialect-map__viewport--animated .dialect-map__spot,
  .dialect-map__viewport--animated .dialect-map__administrative-label { transition: none; }
}
/* #endif */
.dialect-map__spot--silent .dialect-map__dot {
  width: 9px;
  height: 9px;
  background: transparent !important;
  border: 1px dashed var(--accent-color);
}
.dialect-map__spot--square .dialect-map__dot { border-radius: 1px; }
.dialect-map__spot--ring .dialect-map__dot {
  outline: 1px solid var(--gilt-color);
  outline-offset: 2px;
}
@media (prefers-reduced-motion: no-preference) {
  .dialect-map__spot--playing .dialect-map__anchor,
  .dialect-map__spot--selected .dialect-map__anchor {
    animation: atlas-pulse 760ms ease-out 2;
  }
}
@keyframes atlas-pulse {
  from { box-shadow: 0 0 0 2px var(--accent-color); }
  to { box-shadow: 0 0 0 20px transparent; }
}
</style>
