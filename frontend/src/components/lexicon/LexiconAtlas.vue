<template>
  <view class="lexicon-atlas">
    <view class="atlas-panel">
      <view
        class="atlas-actions"
        role="group"
        aria-label="地图资料"
      >
        <BaseButton
          v-for="item in layers"
          :key="item.value"
          :text="item.label"
          :variant="item.value === layer ? 'primary' : 'ghost'"
          :aria-pressed="item.value === layer ? 'true' : 'false'"
          size="small"
          @click="chooseLayer(item.value)"
        />
      </view>
      <text
        v-if="layerExplanation"
        class="atlas-note"
      >
        {{ layerExplanation }}
      </text>
      <slot
        v-if="!hasMap"
        name="tour"
      />
      <BaseLoading
        v-if="busy"
        text="正在读取地点…"
      />
      <EmptyState
        v-else-if="failed"
        title="地图资料暂时无法读取"
        action-text="重试"
        @action="load"
      />
      <template v-else-if="atlas">
        <DialectMap
          v-if="hasMap"
          :key="layer"
          v-model:administrative-visible="administrativeOn"
          :points="points"
          :bounds="atlas.bounds"
          :basemap="atlas.basemap"
          :administrative="atlas.administrative"
          :attribution="attribution"
          :attribution-url="atlas.attribution_url"
          :layer="layer"
          :selected-id="pointKey(point)"
          :previews="layer === 'dialect' ? previews : null"
          :active-id="layer === 'dialect' ? activeId : ''"
          :highlighted-ids="layer === 'dialect' ? highlightedIds : []"
          @select="activate"
        >
          <template #tour>
            <slot name="tour" />
          </template>
        </DialectMap>
        <template v-else-if="directory.length">
          <text class="atlas-note">
            本站方言目录 · 选择口音查词
          </text>
          <DialectMap
            :points="directory"
            @select="openDialect($event.id)"
          />
        </template>
        <text
          v-else
          class="atlas-note"
        >
          {{ layer === 'recording' ? '暂无公开的乡镇采录地点' : '暂无可定位的公开口音，可从查词页浏览各地说法' }}
        </text>
        <view
          v-if="point && !(conceptId && pointExpressions.length)"
          class="atlas-point-summary"
          role="status"
        >
          <text class="atlas-point-summary__name">
            {{ placeLabel(point, true) }}
          </text>
        </view>
        <view class="atlas-actions">
          <BaseButton
            v-if="points.length && !inlinePlaces"
            text="地点列表"
            variant="ghost"
            size="small"
            :aria-expanded="placesOpen ? 'true' : 'false'"
            @click="placesOpen = !placesOpen"
          />
          <BaseButton
            v-if="unplacedIds.length"
            :text="`未定位词条（${unplacedCount}）`"
            :variant="unplaced ? 'primary' : 'ghost'"
            size="small"
            @click="chooseUnplaced"
          />
        </view>
        <view
          v-if="inlinePlaces || placesOpen"
          class="atlas-actions atlas-places"
          role="group"
          aria-label="切换地点"
        >
          <BaseButton
            v-for="item in points"
            :key="pointKey(item)"
            :text="placeLabel(item)"
            :aria-label="placeLabel(item, true)"
            :aria-pressed="String(pointKey(item) === pointKey(point))"
            :variant="pointKey(item) === pointKey(point) ? 'primary' : 'ghost'"
            size="small"
            @click="activate(item)"
          />
        </view>
      </template>
    </view>
    <view
      v-if="point || unplaced"
      class="atlas-panel atlas-selection"
      aria-live="polite"
    >
      <view
        v-if="unplaced"
        class="atlas-title"
        role="heading"
        aria-level="2"
      >
        未定位词条
      </view>
      <text
        v-if="unplaced && unplacedCount > unplacedIds.length"
        class="atlas-note"
      >
        共 {{ unplacedCount }} 个，以下显示其中 {{ unplacedIds.length }} 个。
      </text>
      <text
        v-if="point && layer === 'recording' && pointAccents"
        class="atlas-note"
      >
        录音标注口音：{{ pointAccents }}
      </text>
      <view
        v-if="point?.dialects?.length && !conceptId && layer === 'dialect'"
        class="atlas-section"
      >
        <text class="atlas-label">
          此地区的方言点
        </text>
        <view class="atlas-actions">
          <BaseButton
            v-for="dialect in point.dialects"
            :key="dialect.id"
            variant="ghost"
            size="small"
            :text="dialectLabel(dialect)"
            :aria-label="`查询${dialectLabel(dialect)}词条`"
            @click="openDialect(dialect.id)"
          />
        </view>
      </view>
      <view
        v-if="recordings.length"
        class="atlas-section"
      >
        <text class="atlas-label">
          {{ layer === 'recording' ? '在此采录的录音' : '此口音的录音' }}
        </text>
        <view class="atlas-actions">
          <BaseButton
            v-for="(recording, index) in recordings"
            :key="recording.id"
            :text="recording.label || `录音 ${index + 1}`"
            size="small"
            variant="ghost"
            @click="openRecording(recording.id)"
          />
        </view>
      </view>
      <ConceptExpressions
        v-if="pointExpressions.length"
        :key="selectionKey"
        :expressions="pointExpressions"
        :concept-id="conceptId"
        id-prefix="atlas-expression"
        :show-recordings="unplaced"
      />
      <view
        v-if="summaryEntries.length"
        class="atlas-section"
      >
        <text class="atlas-label">
          公开词条
        </text>
        <view
          v-for="(entry, index) in summaryEntries"
          :key="entry.id"
          class="atlas-entry"
          @click.self="openSummaryEntry(entry)"
        >
          <BaseButton
            :text="entry.writing || `查看词条 ${index + 1}`"
            variant="ghost"
            size="small"
            @click="openSummaryEntry(entry)"
          />
          <text
            v-if="entry.gloss"
            class="atlas-note"
            @click="openSummaryEntry(entry)"
          >
            {{ entry.gloss }}
          </text>
        </view>
      </view>
      <BaseButton
        v-if="needsMoreExpressions"
        :text="expressionsError ? '重试读取词条义项' : '加载此处更多义项'"
        :loading="expressionsBusy"
        variant="ghost"
        size="small"
        @click="$emit('load-entries', selectionIds)"
      />
      <text
        v-if="!selectionIds.length && !recordings.length"
        class="atlas-note"
      >
        暂无公开词条或录音。
      </text>
    </view>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import { listAllDialects } from '@/services/guantou';
import { getDialectAtlas, openWrittenForm } from '@/services/lexicon';
import {
  goEntryDetail, goRecordingDetail, openPage, ROUTES,
} from '@/services/navigation';
import { recordingAccent } from '@/utils/recordingPresentation';
import { readingLocation } from '@/utils/dialectTree';
import {
  atlasChoiceLabel, atlasPointId, atlasPointTitle,
  needsAtlasExpressions, projectAtlasPoints, withReadingLabels,
} from '@/utils/dialectAtlas';
import ConceptExpressions from './ConceptExpressions.vue';
import DialectMap from './DialectMap.vue';

const layers = [
  { value: 'dialect', label: '词条口音' },
  { value: 'recording', label: '录音地点' },
];

export default {
  components: {
    BaseButton, BaseLoading, ConceptExpressions, DialectMap, EmptyState,
  },
  props: {
    previews: { type: Object, default: null },
    activeId: { type: String, default: '' },
    highlightedIds: { type: Array, default: () => [] },
    conceptId: { type: [Number, String], default: null },
    expressions: { type: Array, default: () => [] },
    expressionsBusy: { type: Boolean, default: false },
    expressionsMore: { type: Boolean, default: false },
    expressionsError: { type: Boolean, default: false },
    initialFocus: {
      type: Object,
      default: () => ({ place: '', layer: 'dialect' }),
    },
  },
  emits: ['load-entries', 'selection', 'focus', 'points', 'activate'],
  data() {
    const requestedLayer = this.initialFocus?.layer === 'recording' ? 'recording' : 'dialect';
    return {
      administrativeOn: true,
      layers,
      layer: requestedLayer,
      initialPlace: typeof this.initialFocus?.place === 'string'
        ? this.initialFocus.place.slice(0, 160) : '',
      cache: {},
      catalog: [],
      requestId: 0,
      busy: false,
      failed: false,
      placesOpen: false,
      point: null,
      unplaced: false,
    };
  },
  computed: {
    atlas() { return this.cache[this.layer]; },
    attribution() { return this.atlas?.attribution || this.atlas?.basemap?.attribution || ''; },
    directory() {
      return this.layer === 'dialect' && !this.conceptId && !this.points.length ? this.catalog : [];
    },
    hasMap() {
      if (this.busy || this.failed) return false;
      if (this.layer === 'dialect') return this.points.some((point) => atlasPointId(point));
      return projectAtlasPoints(this.points, this.atlas?.bounds).length > 0;
    },
    inlinePlaces() { return this.points.length > 1 && this.points.length <= 6; },
    points() {
      const points = this.atlas?.points || [];
      return this.conceptId && this.layer === 'dialect'
        ? withReadingLabels(points, this.expressions) : points;
    },
    unplacedIds() { return this.atlas?.unplaced_entry_ids || []; },
    unplacedCount() { return this.atlas?.unplaced_entry_count ?? this.unplacedIds.length; },
    pointAccents() {
      const labels = (this.point?.dialects || []).map(recordingAccent).filter(Boolean);
      return [...new Set(labels)].join('、');
    },
    layerExplanation() {
      if (this.conceptId && this.layer === 'dialect') {
        return '';
      }
      return this.layer === 'dialect'
        ? '' : '录音地点仅显示到乡镇';
    },
    selectionIds() {
      return this.unplaced ? this.unplacedIds : this.point?.entry_ids || [];
    },
    selectionKey() {
      return this.unplaced ? `${this.layer}-unplaced` : `${this.layer}-${atlasPointId(this.point)}`;
    },
    pointExpressions() {
      const ids = new Set(this.selectionIds.map(String));
      if (this.unplaced) {
        return this.expressions.filter(({ entry_id: id }) => ids.has(String(id)));
      }
      if (!this.point || this.layer !== 'dialect') return [];
      const dialectIds = new Set((this.point.dialects || []).map(({ id }) => String(id)));
      return this.expressions.reduce((matches, expression) => {
        if (!ids.has(String(expression.entry_id))) return matches;
        const readings = (expression.pronunciations || []).filter((reading) => (
          dialectIds.has(String(reading.region?.id))
        ));
        if (readings.length) {
          matches.push({ ...expression, pronunciations: readings });
        } else if (!expression.pronunciations?.length
          && dialectIds.has(String(expression.region?.id))) {
          matches.push(expression);
        }
        return matches;
      }, []);
    },
    needsMoreExpressions() {
      return Boolean(this.conceptId && (this.expressionsMore || this.expressionsError)
        && needsAtlasExpressions(this.selectionIds, this.expressions));
    },
    summaryEntries() {
      const present = new Set(this.pointExpressions.map(({ entry_id: id }) => String(id)));
      const summaries = this.point?.entries || [];
      const missing = (id) => !present.has(String(id));
      const byId = new Map(summaries.map((entry) => [String(entry.id), entry]));
      const results = this.expressionsMore && this.needsMoreExpressions
        ? summaries.filter(({ id }) => missing(id))
        : this.selectionIds.filter(missing).map((id) => byId.get(String(id)) || { id });
      // These are writing links, not evidence of a particular pronunciation.
      // A single link covers all books even while sense pages are loading.
      const shown = new Set(this.pointExpressions.map((item) => item.writing?.trim()));
      return results.filter(({ writing }) => {
        const label = writing?.trim();
        if (!label) return true;
        if (shown.has(label)) return false;
        shown.add(label);
        return true;
      });
    },
    recordings() {
      const items = this.point?.recordings || [];
      const summaries = new Map(items.map((item) => [String(item.id), item]));
      return [...new Set(this.point?.recording_ids || [])]
        .map((id) => summaries.get(String(id)) || { id });
    },
  },
  watch: {
    points(points) {
      if (!this.point || this.layer !== 'dialect') return;
      const current = points.find((item) => atlasPointId(item) === atlasPointId(this.point));
      if (!current || current === this.point) return;
      const before = atlasPointTitle(this.point, this.layer);
      this.point = current;
      if (atlasPointTitle(current, this.layer) !== before) this.emitFocus(current);
    },
    initialFocus(value) {
      const layer = value?.layer === 'recording' ? 'recording' : 'dialect';
      const place = typeof value?.place === 'string' ? value.place.slice(0, 160) : '';
      if (layer !== this.layer) {
        this.layer = layer;
        this.point = null;
        this.unplaced = false;
        this.cache[layer] = null;
        this.initialPlace = place;
        this.$emit('selection', []);
        this.load();
      } else if (place && place !== atlasPointId(this.point)) {
        this.initialPlace = place;
        if (this.atlas) {
          const requestedPoint = this.points.find((item) => atlasPointId(item) === place);
          this.initialPlace = '';
          if (requestedPoint) this.choosePoint(requestedPoint);
          else {
            this.point = null;
            this.unplaced = false;
            this.$emit('selection', []);
            this.emitFocus(null);
          }
        }
      } else if (!place && this.point) {
        this.initialPlace = '';
        this.point = null;
        this.unplaced = false;
        this.$emit('selection', []);
        this.emitFocus(null);
      }
    },
  },
  mounted() { this.load(); },
  beforeUnmount() { this.requestId += 1; },
  methods: {
    pointKey: atlasPointId,
    placeLabel(point, full = false) {
      return atlasChoiceLabel(point, this.layer, full, this.previews?.[atlasPointId(point)]);
    },
    dialectLabel(dialect) { return `口音：${readingLocation(dialect, true) || '待补'}`; },
    openEntry: goEntryDetail,
    openRecording: goRecordingDetail,
    openDialect(id) { openPage(ROUTES.search, { dialect_id: id }); },
    activate(point) {
      const key = atlasPointId(point);
      this.choosePoint(point);
      if (key && this.layer === 'dialect' && atlasPointId(this.point) === key) {
        this.$emit('activate', key);
      }
    },
    choosePoint(point) {
      const key = atlasPointId(point);
      const verifiedPoint = this.points.find((candidate) => atlasPointId(candidate) === key);
      if (!verifiedPoint) return;
      this.point = verifiedPoint;
      this.unplaced = false;
      if (this.points.length === 1) this.placesOpen = false;
      this.$emit('selection', this.selectionIds);
      this.emitFocus(this.point);
    },
    chooseUnplaced() {
      this.point = null;
      this.unplaced = true;
      this.$emit('selection', this.selectionIds);
      this.emitFocus(null);
    },
    chooseLayer(layer) {
      if (this.layer === layer) return;
      this.layer = layer;
      this.point = null;
      this.unplaced = false;
      this.placesOpen = false;
      this.initialPlace = '';
      this.$emit('selection', []);
      this.emitFocus(null);
      this.load();
    },
    emitFocus(point) {
      const verified = point && this.points.find((candidate) => (
        atlasPointId(candidate) === atlasPointId(point)
      ));
      this.$emit('focus', {
        layer: this.layer,
        place: verified ? atlasPointId(verified) : '',
        label: verified ? atlasPointTitle(verified, this.layer) : '',
      });
    },
    openSummaryEntry(entry) {
      const writing = String(entry?.writing || '').trim();
      if (!writing) return goEntryDetail(entry?.id);
      const pointDialects = this.point?.dialects || [];
      const dialectId = this.layer === 'dialect' && pointDialects.length === 1
        ? pointDialects[0].id : null;
      return openWrittenForm(writing, {
        entry: entry.id,
        ...(dialectId ? { point: dialectId } : {}),
      });
    },
    async load() {
      this.requestId += 1;
      const { requestId, layer } = this;
      this.busy = !this.atlas;
      this.failed = false;
      if (!this.busy) return;
      try {
        const result = await getDialectAtlas({ layer, concept: this.conceptId });
        if (requestId !== this.requestId) return;
        if (!Array.isArray(result?.points)) throw new Error('invalid atlas response');
        if (layer === 'dialect' && !result.points.length && !this.conceptId) {
          const dialects = await listAllDialects();
          if (requestId !== this.requestId) return;
          this.catalog = dialects.filter((item) => item.id && item.qualified_code).map((item) => ({
            id: item.id, name: readingLocation(item, true), dialects: [item],
          }));
        }
        this.cache[layer] = result;
        if (layer === 'dialect') this.$emit('points', result.points);
        if (this.initialPlace) {
          const requestedPoint = result.points.find((item) => (
            atlasPointId(item) === this.initialPlace
          ));
          this.initialPlace = '';
          if (requestedPoint) this.choosePoint(requestedPoint);
          else this.emitFocus(null);
        } else if (!this.point) {
          this.emitFocus(null);
        }
      } catch {
        if (requestId === this.requestId) {
          this.failed = true;
          this.initialPlace = '';
          this.emitFocus(null);
        }
      } finally {
        if (requestId === this.requestId) this.busy = false;
      }
    },
  },
};
</script>

<style scoped>
.lexicon-atlas,
.atlas-panel,
.atlas-section {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-2);
  min-width: 0;
}
.atlas-panel {
  padding: 12px;
  border: 1rpx solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
}
.atlas-actions,
.atlas-entry {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-1);
}
.atlas-actions :deep(.base-button),
.atlas-entry :deep(.base-button) {
  height: auto;
  min-height: 36px;
  max-width: 100%;
  margin: 0;
  white-space: normal;
  overflow-wrap: anywhere;
}
.atlas-places,
.atlas-entry {
  padding-top: var(--space-2);
  border-top: 1rpx solid var(--border-color);
}
.atlas-point-summary {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-1) var(--space-2);
  min-width: 0;
  padding: var(--space-2);
  border: 1rpx solid var(--border-color);
  border-inline-start: 3px solid var(--accent-color);
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
}
.atlas-point-summary__name {
  color: var(--text-color);
  font-weight: 750;
  overflow-wrap: anywhere;
}
.atlas-note {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
  line-height: 1.55;
  overflow-wrap: anywhere;
}
.atlas-title {
  font-size: var(--font-size-xl);
  line-height: 1.35;
  font-weight: 750;
  overflow-wrap: anywhere;
}
.atlas-label {
  font-weight: 700;
}
</style>
