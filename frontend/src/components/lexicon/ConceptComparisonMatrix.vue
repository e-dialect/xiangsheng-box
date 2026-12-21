<template>
  <view class="matrix">
    <view
      v-if="rows.length && (!showWords || rows.length > 1 || queue.length)"
      class="matrix__controls"
    >
      <view
        v-if="hasOverview && rows.length > 1"
        class="matrix__views"
        role="group"
        aria-label="比较方式"
      >
        <BaseButton
          v-for="(label, index) in ['各地说法', '各地读音']"
          :key="label"
          size="small"
          :text="label"
          :variant="(index === 0) === showWords ? 'primary' : 'ghost'"
          :aria-pressed="String((index === 0) === showWords)"
          @click="chooseView(index === 1)"
        />
      </view>
      <view
        v-if="!showWords && options.length > 1"
        class="matrix__filters"
        role="group"
        aria-label="按当地写法筛选"
      >
        <BaseButton
          v-for="option in filters"
          :key="option.writing"
          size="extra-small"
          :variant="selected === option.writing ? 'primary' : 'ghost'"
          :aria-pressed="String(selected === option.writing)"
          :text="option.label"
          @click="selectWriting(option.writing)"
        />
      </view>
      <BaseButton
        v-if="!showAtlas && queue.length"
        v-bind="tourControl"
        size="small"
        @click="toggleTour"
      />
      <text
        v-if="active || failed"
        class="matrix__note"
        role="status"
      >
        {{ active ? activeCaption : '' }}
        {{ failed ? failed + ' 段录音暂不可用' : '' }}
      </text>
    </view>
    <view
      class="matrix__body"
      :class="{ 'matrix__body--map': showAtlas && visibleRows.length }"
    >
      <LexiconAtlas
        v-if="showAtlas"
        :concept-id="conceptId"
        :initial-focus="initialFocus"
        :expressions="expressions"
        :expressions-busy="busy"
        :expressions-more="more"
        :expressions-error="error"
        :previews="previews"
        :active-id="active?.pointId"
        :highlighted-ids="highlightedIds"
        @points="points = $event"
        @selection="$emit('selection', $event)"
        @focus="focusPoint"
        @load-entries="$emit('load-entries', $event)"
      >
        <template #tour>
          <BaseButton
            v-if="queue.length"
            v-bind="tourControl"
            size="small"
            class="matrix__tour"
            @click="toggleTour"
          />
        </template>
      </LexiconAtlas>
      <view
        v-if="showWords"
        class="matrix__rows matrix__overview"
      >
        <ConceptExpressions
          ref="overviewWords"
          :expressions="expressions"
          :concept-id="conceptId"
          :concept-label="conceptLabel"
        />
      </view>
      <scroll-view
        v-else-if="visibleRows.length"
        scroll-y
        class="matrix__rows"
        :style="treeRows.length > 8 ? { height: '60vh' } : {}"
        :scroll-into-view="scrollTarget"
        aria-label="各地词形和读音对照"
      >
        <view
          v-for="node in treeRows"
          :key="node.key"
          class="matrix__node"
          :class="'depth-' + node.depth"
        >
          <BaseButton
            v-if="node.branch"
            class="matrix__branch"
            size="small"
            block
            shape="rectangle"
            :icon="node.open ? 'chevron-down' : 'chevron-right'"
            :variant="node.selected ? 'light' : 'ghost'"
            :aria-expanded="String(node.open)"
            :text="node.label + ' · ' + node.count + '口音'"
            @click="expanded[node.key] = !node.open"
          />
          <view
            v-else
            :id="'comparison-' + node.index"
            class="matrix__row"
            :class="{
              'matrix__row--playing': activeUid === node.item.uid,
              'matrix__row--long': node.item.writing.length >= 3 || node.item.pinyin.length > 14,
              'matrix__row--selected': node.item.pointId
                && node.item.pointId === initialFocus.place,
            }"
            @click="open(node.item)"
          >
            <text
              v-if="node.label"
              class="matrix__location"
            >
              <text
                class="matrix__dot"
                :style="{ backgroundColor: node.item.color }"
              />
              {{ node.label }}
            </text>
            <view
              class="matrix__word"
              role="link"
              tabindex="0"
              :aria-label="'查看' + node.item.writing + '词条'"
              @keydown.enter.space.stop.prevent="open(node.item)"
            >
              <ReadingHeadword
                :stratum="node.item.stratum"
                :stratum-conflict="node.item.disputed"
                :writing="node.item.writing || '写法待补'"
                :entry="{ planView: false }"
                :variant="previewVariant(node.item)"
                compact
                hide-source
                hide-attribution
              />
              <text
                v-if="pronunciationNote(node.item)"
                class="matrix__note matrix__ipa"
                @click.stop
              >
                {{ pronunciationNote(node.item) }}
              </text>
            </view>
            <view
              class="matrix__actions"
              @click.stop
              @keydown.stop
            >
              <InlinePhonetic
                v-if="node.item.recordingId"
                :uid="node.item.uid"
                icon-only
                :recording-id="node.item.recordingId"
                :recording-count="node.item.recordingIds.length"
                :label="audioLabel(node.item)"
                size="sm"
              />
              <BaseButton
                v-if="node.item.recordingIds.length > 1"
                icon="refresh"
                shape="circle"
                :title="nextLabel(node.item)"
                :aria-label="nextLabel(node.item)"
                variant="ghost"
                size="extra-small"
                @click="nextRecording(node.item)"
              />
              <text
                v-if="node.item.disputed"
                class="matrix__note"
              >
                读音有分歧
              </text>
              <BaseButton
                v-if="!node.item.recordingId && !node.item.checking && canRecord"
                icon="microphone"
                shape="circle"
                :title="recordLabel(node.item)"
                :aria-label="recordLabel(node.item)"
                variant="ghost"
                size="extra-small"
                @click="record(node.item)"
              />
            </view>
          </view>
        </view>
      </scroll-view>
    </view>
    <BaseButton
      v-if="more"
      class="matrix__more"
      variant="ghost"
      :loading="busy"
      :disabled="busy"
      :text="error ? '重试加载地区说法' : '加载更多地区说法'"
      @click="$emit('load-more')"
    />
  </view>
</template>

<script>
import { formatIpa } from '@/utils/pronunciationAlignment';
import readingTree from '@/utils/readingTree';
import { readingPlace } from '@/utils/readingContext';
import { writingContext } from '@/services/writingTabs';
import BaseButton from '@/components/BaseButton.vue';
import audioPlayer from '@/services/audioPlayer';
import { canPlayRecording } from '@/services/playbackAvailability';
import { CAPABILITIES, isCapabilityEnabled } from '@/services/capabilities';
import { openWrittenForm } from '@/services/lexicon';
import { goEntryDetail, goRecord, goRecordingDetail } from '@/services/navigation';
import { requestRecordingPoster } from '@/services/recordingTabs';
// #ifdef MP-WEIXIN
import { canMakeMiniPoster } from '@/utils/miniRecordingPoster';
// #endif
import { comparisonRows } from './conceptExpressionGroups';
import ConceptExpressions from './ConceptExpressions.vue';
import LexiconAtlas from './LexiconAtlas.vue';
import InlinePhonetic from './InlinePhonetic.vue';
import ReadingHeadword from './ReadingHeadword.vue';

function treeFor(rows, activeKey, expanded) {
  return readingTree(rows, {
    dialect: (row) => row.variant.dialect,
    key: (row) => row.uid,
    activeKey,
    expanded,
  });
}

let instance = 0;
function placeCount(rows) {
  const count = new Set(rows.map((row) => row.place).filter(Boolean)).size;
  return count ? ` · ${count}口音` : '';
}

export default {
  components: {
    BaseButton, ConceptExpressions, LexiconAtlas, InlinePhonetic, ReadingHeadword,
  },
  provide() {
    // Only the chosen clip can represent a reading. Never select a clip
    // from a different row or put preview intent in the resulting URL.
    // #ifdef MP-WEIXIN
    if (!canMakeMiniPoster()) return {};
    // #endif
    return {
      openReadingPoster: (id) => {
        this.stopPlayback();
        requestRecordingPoster(id);
        goRecordingDetail(id);
      },
    };
  },
  props: {
    conceptId: { type: [String, Number], required: true },
    expressions: { type: Array, required: true },
    initialFocus: { type: Object, default: () => ({}) },
    showAtlas: Boolean,
    overview: Boolean,
    conceptLabel: { type: String, default: '' },
    busy: Boolean,
    more: Boolean,
    error: Boolean,
  },
  emits: ['selection', 'focus', 'load-entries', 'load-more'],
  data() {
    instance += 1;
    return {
      prefix: `matrix-${instance}-`,
      points: [],
      detail: Boolean(this.initialFocus?.place),
      selected: '',
      activeUid: '',
      expanded: {},
      tour: false,
      failed: 0,
      clipIndex: {},
      available: {},
      probe: 0,
    };
  },
  computed: {
    hasOverview() { return this.overview && this.expressions.length > 0; },
    showWords() { return this.hasOverview && !this.detail; },
    candidates() { return comparisonRows(this.points, this.expressions, this.prefix); },
    rows() {
      const usable = (id) => this.available[id] === true;
      return this.candidates.map((row) => {
        const recordingIds = row.recordingIds.filter(usable);
        return {
          ...row,
          checking: row.recordingIds.some((id) => this.available[id] == null),
          recordingId: recordingIds[0] || null,
          recordingIds,
          pointRecordings: Object.fromEntries(row.pointIds.map((id) => [
            id, row.pointRecordings[id]?.find(usable) || null,
          ])),
        };
      });
    },
    options() { return [...new Set(this.rows.map((row) => row.writing).filter(Boolean))]; },
    filters() {
      return [{ writing: '', label: `全部${placeCount(this.rows)}` }, ...this.options.map((writing) => {
        const subset = this.rows.filter((row) => row.writing === writing);
        return { writing, label: `${writing}${placeCount(subset)}` };
      })];
    },
    canRecord() { return isCapabilityEnabled(CAPABILITIES.RECORDING); },
    matchedRows() {
      return this.selected ? this.rows.filter((row) => row.writing === this.selected) : this.rows;
    },
    visibleRows() {
      const focus = this.initialFocus.place;
      return this.matchedRows.map((row) => (
        focus && row.pointIds.includes(focus) ? { ...row, pointId: focus } : row
      ));
    },
    active() { return this.visibleRows.find((row) => row.uid === this.activeUid); },
    activeCaption() {
      if (!this.active) return '';
      return [this.pointLabel(this.active), this.active.writing].filter(Boolean).join(' · ');
    },
    targetUid() {
      return this.active?.uid || this.visibleRows.find((row) => (
        row.pointId && row.pointId === this.initialFocus.place
      ))?.uid || '';
    },
    treeRows() {
      return treeFor(this.visibleRows, this.targetUid, this.expanded);
    },
    scrollTarget() {
      const leaf = this.treeRows.find((node) => !node.branch && node.selected);
      return leaf ? `comparison-${leaf.index}` : '';
    },
    highlightedIds() { return this.selected ? Object.keys(this.previews) : []; },
    previews() {
      const selected = {};
      const forms = new Map();
      const score = (row) => 4 * Number(!!row.recordingId)
        + 2 * Number(Array.from(row.writing).length > 1) + Number(!!(row.ipa || row.pinyin));
      this.matchedRows.forEach((row) => row.pointIds.forEach((id) => {
        const old = selected[id];
        const preview = { ...row, pointId: id, recordingId: row.pointRecordings[id] || null };
        if (!old || score(preview) > score(old)) selected[id] = preview;
        if (!forms.has(id)) forms.set(id, new Set());
        forms.get(id).add(row.writing);
      }));
      if (this.active?.pointId && forms.has(this.active.pointId)) {
        const { pointId, pointRecordings } = this.active;
        selected[pointId] = { ...this.active, recordingId: pointRecordings[pointId] || null };
      }
      return Object.fromEntries(Object.entries(selected).map(([id, row]) => [
        id, {
          ...row,
          accentTitle: this.pointLabel(row),
          writings: [...forms.get(id)].sort((a, b) => b.length - a.length),
        },
      ]));
    },
    tourControl() {
      return {
        text: this.tour ? '停止' : '巡音',
        title: this.tour ? '停止巡音' : '连播各地说法',
        ariaLabel: this.tour ? '停止巡音' : '巡音连播各地说法',
        icon: this.tour ? 'stop-circle' : 'play-circle',
      };
    },
    queue() {
      const places = new Set();
      return this.visibleRows.filter((row) => {
        if (!row.recordingId || !row.place || places.has(row.place)) return false;
        places.add(row.place);
        return true;
      });
    },
  },
  watch: {
    candidates: {
      immediate: true,
      async handler(rows) {
        this.probe += 1;
        const { probe } = this;
        const ids = [...new Set(rows.flatMap((row) => row.recordingIds))];
        const checks = await Promise.all(ids.map(async (id) => [id, await canPlayRecording(id)]));
        if (this.probe === probe) this.available = Object.fromEntries(checks);
      },
    },
    activeUid: 'revealPoint',
    targetUid: 'revealPoint',
    showAtlas(enabled) {
      if (!enabled) {
        this.stopPlayback();
        this.points = [];
        this.selected = '';
      }
    },
  },
  mounted() {
    this.unsubscribe = audioPlayer.subscribe(({ uid, queue }) => {
      this.activeUid = uid.startsWith(this.prefix) ? uid : '';
      this.tour = !!this.activeUid && queue;
    });
  },
  beforeUnmount() {
    this.probe += 1;
    this.stopPlayback();
    this.unsubscribe?.();
  },
  methods: {
    revealPoint(uid) {
      // Reveal a newly playing or focused point without changing unrelated branches.
      if (!uid || !Object.values(this.expanded).includes(false)) return;
      treeFor(this.visibleRows, uid).forEach((node) => {
        if (node.branch && node.selected) delete this.expanded[node.key];
      });
    },
    focusPoint(focus) {
      if (focus.place && focus.layer === 'dialect') {
        this.detail = true;
        if (this.selected && !this.previews[focus.place]) this.selected = '';
        if (this.active && !this.active.pointIds.includes(focus.place)) this.stopPlayback();
      }
      this.$emit('focus', focus);
    },
    pronunciationNote(row) {
      if (row.soundDifference) return row.soundDifference;
      if (!row.pinyin && row.planned) return '本调待核';
      if (row.ipa && row.ipa !== row.pinyin) return formatIpa(row.ipa);
      return !row.pinyin && !row.recordingId ? '标音待补' : '';
    },
    audioLabel(row) {
      return [this.pointLabel(row), row.writing, row.pinyin].filter(Boolean).join(' ');
    },
    pointLabel(row) {
      return readingPlace(row.variant.dialect, row.location, null, true);
    },
    recordLabel(row) {
      const point = this.pointLabel(row);
      return `补录${point ? `${point}的` : ''}${row.writing}`;
    },
    nextLabel(row) {
      const point = this.pointLabel(row);
      return `换一段${point ? `${point}的` : ''}${row.writing}录音，共${row.recordingIds.length}段`;
    },
    previewVariant(row) {
      return {
        ...row.variant,
        base_romanization: '',
        romanization: row.pinyin,
        surface_romanization: row.variant?.shared_contour ? row.variant.surface_romanization : '',
        register_annotation: row.register,
      };
    },
    chooseView(detail) {
      if (this.detail === detail) return;
      this.stopPlayback();
      this.detail = detail;
      this.selected = '';
      this.failed = 0;
    },
    stopPlayback() {
      this.$refs.overviewWords?.stopPlayback();
      if (this.activeUid) audioPlayer.stop(this.activeUid);
    },
    selectWriting(writing) {
      this.stopPlayback();
      this.failed = 0;
      this.selected = writing;
    },
    toggleTour() {
      if (this.tour) {
        this.stopPlayback();
        return;
      }
      this.failed = 0;
      this.detail = true;
      audioPlayer.playQueue(this.queue, () => { this.failed += 1; });
    },
    nextRecording(row) {
      this.stopPlayback();
      const index = ((this.clipIndex[row.uid] || 0) + 1) % row.recordingIds.length;
      this.clipIndex[row.uid] = index;
      this.failed = 0;
      audioPlayer.togglePlay(row.uid, { recordingId: row.recordingIds[index] }, () => {
        this.failed += 1;
      });
    },
    open(row) {
      this.stopPlayback();
      if (!row.writing) return goEntryDetail(row.entryId);
      return openWrittenForm(row.writing, {
        ...writingContext(this.conceptId, this.options),
        entry: row.entryId,
        reading: row.variantId,
        point: row.dialectId,
        dialect: row.dialectId ? undefined : row.dialectCode,
      });
    },
    record(row) {
      this.stopPlayback();
      goRecord({
        entry_id: row.entryId,
        ...(row.dialectId ? { dialect_id: row.dialectId } : {}),
        ...(row.variantId ? { pron_id: row.variantId } : {}),
      });
    },
  },
};
</script>

<style scoped>
.matrix, .matrix__body {
  display: grid;
  min-width: 0;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-2);
}
.matrix__controls, .matrix__filters, .matrix__actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-1);
}
.matrix__controls { justify-content: space-between; }
.matrix__controls:empty { display: none; }
.matrix__tour, .matrix__more { margin: 0; }
.matrix__tour { padding-inline: 10px; min-height: 36px; }
.matrix__ipa {
  display: block;
  font-family: var(--font-mono, monospace);
  font-weight: 400;
  cursor: text;
  user-select: text;
}
.matrix__views { display: inline-flex; align-items: center; gap: var(--space-1); }
.matrix__views :deep(.base-button) { margin: 0; min-height: 34px; }
.matrix__filters { max-width: 100%; order: 2; width: 100%; }
.matrix__filters :deep(.base-button) {
  min-height: 34px;
  font-size: var(--font-size-xs);
  margin: 0;
  padding-inline: 7px;
}
.matrix__rows {
  max-height: 60vh;
  min-width: 0;
  border-radius: var(--radius-md);
  background: var(--surface-color);
}
.matrix__overview {
  padding: 0 var(--space-2);
  max-height: none;
  border: 1px solid var(--border-color);
}
.matrix__node.depth-1 { margin-inline-start: 9px; }
.matrix__node.depth-2 { margin-inline-start: 18px; }
.matrix__node.depth-3 { margin-inline-start: 27px; }
.matrix__node:not(.depth-0) { border-inline-start: 1px solid var(--border-color); }
.matrix__branch { margin: 0; min-height: 38px; justify-content: flex-start; }
.matrix__row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 4px var(--space-1);
  align-items: center;
  padding: 12px;
  border-bottom: 1px solid var(--border-color);
  overflow-wrap: anywhere;
  cursor: pointer;
}
.matrix__row--selected, .matrix__row--playing { background: var(--accent-subtle-color); }
.matrix__row--playing { box-shadow: inset 3px 0 var(--accent-color); }
.matrix__location, .matrix__note {
  font-size: var(--font-size-xs);
  color: var(--text-secondary-color);
}
.matrix__dot {
  display: inline-block;
  width: 0.6em;
  height: 0.6em;
  border-radius: 50%;
  margin-inline-end: var(--space-1);
}
.matrix__word {
  font-size: var(--font-size-lg);
  font-weight: 750;
  cursor: pointer;
  color: var(--text-color);
}
.matrix__word:focus-visible { outline: 2px solid var(--accent-color); }
.matrix__location { grid-column: 2; grid-row: 1; text-align: end; }
.matrix__word { grid-column: 1; grid-row: 1 / span 2; min-width: 0; }
.matrix__word :deep(.headword__writing) { font-size: 23px; }
.matrix__word :deep(.headword__syllable) { font-size: 14px; }
.matrix__word :deep(.headword__pairs) { gap: 5px 9px; }
.matrix__actions { grid-column: 2; grid-row: 2; justify-content: flex-end; max-width: 128px; }
.matrix__actions :deep(.base-button) { margin: 0; padding-inline: 9px; }
.matrix__actions:empty { display: none; }
.matrix__node:last-child .matrix__row { border-bottom: 0; }
.matrix__row:focus-within { background: var(--accent-subtle-color); }
/* Measure the actual detail pane. A tablet can have a full search pane beside it. */
/* #ifdef H5 */
.matrix { container-type: inline-size; }
@container (min-width: 630px) {
  .matrix__body--map { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); align-items: start; }
}
/* #endif */
</style>
