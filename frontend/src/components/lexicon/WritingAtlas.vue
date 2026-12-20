<template>
  <view class="writing-atlas">
    <view class="writing-atlas__intro">
      <view
        class="writing-atlas__title"
        role="heading"
        aria-level="2"
      >
        说法分布
      </view>
      <view class="writing-atlas__actions">
        <BaseButton
          v-if="writingOptions.length > 6"
          :text="filterOpen ? '收起筛选' : '筛选说法'"
          size="small"
          variant="ghost"
          :aria-expanded="String(filterOpen)"
          @click="filterOpen = !filterOpen"
        />
        <BaseButton
          text="完整地图"
          variant="ghost"
          size="small"
          @click="$emit('full')"
        />
      </view>
    </view>
    <BaseLoading
      v-if="busy"
      text="正在读取各地说法…"
    />
    <EmptyState
      v-else-if="failed"
      title="各地说法暂时无法读取"
      action-text="重试"
      @action="load"
    />
    <template v-else-if="atlas">
      <view
        v-if="writingOptions.length > 1 && (filterOpen || writingOptions.length <= 6)"
        class="writing-atlas__chips"
        role="group"
        aria-label="按写法筛选地图"
      >
        <BaseButton
          v-for="writing in writingOptions"
          :key="writing"
          :text="writing"
          size="small"
          :variant="selectedWritings.includes(writing) ? 'primary' : 'ghost'"
          :aria-pressed="selectedWritings.includes(writing) ? 'true' : 'false'"
          @click="toggleWriting(writing)"
        />
      </view>
      <view
        v-if="selectedWritings.length"
        class="writing-atlas__intro"
        role="status"
      >
        <text class="writing-atlas__note">
          {{ selectedWritings.join('、') }} · 显示 {{ visiblePoints.length }} /
          {{ allPoints.length }} 个口音点
        </text>
        <BaseButton
          text="清除筛选"
          size="small"
          variant="ghost"
          @click="selectedWritings = []"
        />
      </view>
      <DialectMap
        v-if="allPoints.length"
        :points="mapPoints"
        :bounds="atlas.bounds"
        :basemap="atlas.basemap"
        :administrative="atlas.administrative"
        :attribution="attribution"
        :attribution-url="atlas.attribution_url"
        layer="dialect"
        preview
        :selected-id="activePointId"
        :highlighted-ids="highlightedPointIds"
        :marker-labels="markerLabels"
        @select="choosePoint"
      />
      <view
        v-else
        class="writing-atlas__note"
        role="status"
      >
        这些说法暂时没有对应的口音点。
      </view>
      <view
        v-if="allPoints.length"
        class="writing-atlas__places"
        aria-label="各地公开写法"
      >
        <view
          v-for="point in places"
          :key="point.key"
          class="writing-atlas__place"
          :class="{ 'writing-atlas__place--active': point.key === activePointId }"
          @click.self="selectPlace(point)"
        >
          <view
            class="writing-atlas__place-label"
            role="button"
            tabindex="0"
            :aria-label="point.words.length === 1
              ? '打开' + point.words[0].writing : '定位' + point.label"
            @click="selectPlace(point)"
            @keydown.enter.space.stop.prevent="selectPlace(point)"
          >
            <text class="writing-atlas__accent">
              {{ point.label }}
            </text>
            <text
              v-if="point.name && point.key === activePointId"
              class="writing-atlas__note"
            >
              地图点 · {{ point.name }}
            </text>
          </view>
          <view class="writing-atlas__forms">
            <view
              v-for="form in point.words"
              :key="form.key"
              class="writing-atlas__form"
              @click.self="openForm(form)"
            >
              <BaseButton
                class="writing-atlas__word"
                :text="form.writing"
                :aria-label="`打开${point.label}的${form.writing}词条`"
                variant="ghost"
                size="small"
                @click="openForm(form)"
              />
              <InlinePhonetic
                v-if="form.recordings.length"
                class="writing-atlas__listen"
                icon-only
                size="sm"
                :label="point.label + ' ' + form.writing"
                :recording-id="form.recordings[0].id"
              />
            </view>
            <text
              v-if="!point.words.length"
              class="writing-atlas__note"
            >
              待补写法
            </text>
          </view>
        </view>
        <view class="writing-atlas__intro">
          <text class="writing-atlas__note">
            按口音代表点标注
          </text>
          <BaseButton
            v-if="activePointId || visiblePoints.length > places.length"
            :text="activePointId ? '显示全部' : '更多地点'"
            size="small"
            variant="ghost"
            @click="activePointId ? focus('') : $emit('full')"
          />
        </view>
      </view>
      <BaseButton
        v-if="more"
        text="继续加载词形"
        variant="ghost"
        :loading="loadingMore"
        @click="$emit('load-more')"
      />
    </template>
  </view>
</template>

<script>
import { writingContext } from '@/services/writingTabs';
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import { getDialectAtlas, openWrittenForm } from '@/services/lexicon';
import { atlasPointId } from '@/utils/dialectAtlas';
import InlinePhonetic from './InlinePhonetic.vue';
import DialectMap from './DialectMap.vue';
import {
  buildWritingAtlas, filterWritingAtlas, writingAtlasOptions, pointWritings, markerWritings,
} from './writingAtlas';

export default {
  name: 'WritingAtlas',
  components: {
    BaseButton, BaseLoading, DialectMap, EmptyState, InlinePhonetic,
  },
  props: {
    conceptId: { type: [Number, String], default: null },
    expressions: { type: Array, default: () => [] },
    more: { type: Boolean, default: false },
    loadingMore: { type: Boolean, default: false },
    initialPlace: { type: String, default: '' },
  },
  emits: ['full', 'load-more', 'focus'],
  data() {
    return {
      atlas: null,
      activePointId: '',
      selectedWritings: [],
      filterOpen: false,
      busy: false,
      failed: false,
      requestId: 0,
    };
  },
  computed: {
    attribution() { return this.atlas?.attribution || this.atlas?.basemap?.attribution || ''; },
    allPoints() {
      return buildWritingAtlas(this.atlas?.points, this.expressions, this.conceptId);
    },
    mapPoints() {
      return this.allPoints.map(({ accentLabels }, index) => ({
        ...this.atlas.points[index], accentLabels,
      }));
    },
    visiblePoints() { return filterWritingAtlas(this.allPoints, this.selectedWritings); },
    writingOptions() { return writingAtlasOptions(this.allPoints); },
    highlightedPointIds() {
      return this.selectedWritings.length ? this.visiblePoints.map(atlasPointId) : [];
    },
    markerLabels() {
      return markerWritings(this.allPoints, this.selectedWritings, atlasPointId);
    },
    places() {
      // Keep neighbouring places available when focusing a pin. Substitute the
      // fourth preview only for a selection beyond the first four rows.
      const points = this.visiblePoints.slice(0, 4);
      const active = this.visiblePoints.find((point) => atlasPointId(point) === this.activePointId);
      if (active && !points.includes(active)) points.splice(3, 1, active);
      return points.map((point) => ({
        key: atlasPointId(point),
        name: point.name,
        label: point.accentLabels.join('、') || point.name || '口音待补',
        words: pointWritings(point, this.selectedWritings),
      }));
    },
  },
  watch: {
    allPoints(updated, previous) {
      if (!this.activePointId) return;
      const active = (points) => points.find((p) => atlasPointId(p) === this.activePointId);
      if (active(updated)?.accentLabels.join('、') !== active(previous)?.accentLabels.join('、')) {
        this.focus(this.activePointId);
      }
    },
    conceptId() {
      this.atlas = null;
      this.activePointId = '';
      this.selectedWritings = [];
      this.filterOpen = false;
      this.load();
    },
  },
  mounted() { this.load(); },
  beforeUnmount() { this.requestId += 1; },
  methods: {
    toggleWriting(writing) {
      this.focus('');
      this.selectedWritings = this.selectedWritings.includes(writing)
        ? this.selectedWritings.filter((item) => item !== writing)
        : [...this.selectedWritings, writing];
    },
    choosePoint(point) {
      const place = atlasPointId(point);
      this.focus(this.activePointId === place ? '' : place);
    },
    focus(place) {
      const pin = this.allPoints.find((point) => atlasPointId(point) === place);
      if (pin && !this.visiblePoints.includes(pin)) this.selectedWritings = [];
      this.activePointId = pin ? place : '';
      const label = pin?.accentLabels?.filter(Boolean).join('、') || pin?.name || '';
      this.$emit('focus', { place: this.activePointId, layer: 'dialect', label });
    },
    selectPlace(point) {
      if (point.words.length === 1) this.openForm(point.words[0]);
      else this.focus(point.key);
    },
    openForm(form) {
      openWrittenForm(form.writing, {
        ...writingContext(this.conceptId, this.writingOptions),
        entry: form.entryId,
        reading: form.readingIds[0],
      });
    },
    async load() {
      if (!this.conceptId) {
        this.failed = true;
        return;
      }
      this.requestId += 1;
      const { requestId } = this;
      this.busy = true;
      this.failed = false;
      try {
        const result = await getDialectAtlas({ layer: 'dialect', concept: this.conceptId });
        if (requestId !== this.requestId) return;
        if (!Array.isArray(result?.points)) throw new Error('invalid atlas response');
        this.atlas = result;
        this.focus(this.initialPlace);
      } catch {
        if (requestId === this.requestId) this.failed = true;
      } finally {
        if (requestId === this.requestId) this.busy = false;
      }
    },
  },
};
</script>

<style scoped>
.writing-atlas,
.writing-atlas__places,
.writing-atlas__place-label {
  display: grid;
  min-width: 0;
  gap: var(--space-2);
}
.writing-atlas {
  grid-template-columns: minmax(0, 1fr);
  padding: 12px;
  background: var(--surface-color);
  border-radius: var(--radius-lg);
  border: 1px solid var(--border-color);
  overflow-wrap: anywhere;
}
.writing-atlas__intro,
.writing-atlas__chips,
.writing-atlas__actions,
.writing-atlas__forms,
.writing-atlas__form {
  display: flex;
  align-items: center;
  gap: 4px;
  flex-wrap: wrap;
}
.writing-atlas__intro {
  justify-content: space-between;
}
.writing-atlas__title {
  color: var(--text-color);
  font-size: 17px;
  font-weight: 700;
}
.writing-atlas__intro :deep(.base-button),
.writing-atlas__form :deep(.base-button) {
  --td-button-border-width: 0px;
  --td-button-primary-outline-border-color: transparent;
  --td-button-primary-outline-active-border-color: transparent;
  --td-button-border-radius: var(--radius-sm);
  padding: 5px 7px;
  margin: 0;
  min-height: 36px;
  max-width: 100%;
  height: auto;
  white-space: normal;
  border: 0;
  background: transparent;
  color: var(--accent-color);
}
.writing-atlas__places { gap: 0; }
.writing-atlas__place {
  cursor: pointer;
  display: grid;
  grid-template-columns: minmax(80px, 34%) minmax(0,1fr);
  gap: 8px;
  align-items: center;
  border-bottom: 1px solid var(--border-color);
  padding: 6px 4px;
}
.writing-atlas__place--active {
  border-radius: var(--radius-md);
  background: var(--accent-subtle-color);
}
.writing-atlas__place-label {
  gap: 2px;
  font-weight: 600;
  font-size: 14px;
}
.writing-atlas__note {
  color: var(--text-secondary-color);
  font-size: 13px;
  font-weight: 400;
}
.writing-atlas__places > .writing-atlas__intro { min-height: 32px; }
.writing-atlas__form { gap: 0; min-width: 0; }
.writing-atlas__form :deep(.base-button.writing-atlas__word) {
  font-size: 16px;
  font-weight: 650;
}
.writing-atlas__form :deep(.base-button.writing-atlas__listen) {
  font-size: 13px;
  padding-left: 0;
}
</style>
