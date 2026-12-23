<template>
  <view class="matrix">
    <slot
      name="heading"
      :tour="queue.length ? tourControl : null"
      :toggle-tour="toggleTour"
    />
    <view
      v-if="(!$slots.heading && queue.length) || active || failed"
      class="matrix__controls"
    >
      <BaseButton
        v-if="!$slots.heading && queue.length"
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
    <scroll-view
      v-if="filters.length > 2"
      class="matrix__filter-scroll"
      scroll-x
    >
      <view
        class="matrix__filters"
        role="group"
        aria-label="按地区筛选读音"
      >
        <BaseButton
          v-for="option in filters"
          :key="option.place"
          size="small"
          :variant="selectedPlace === option.place ? 'primary' : 'ghost'"
          :aria-pressed="String(selectedPlace === option.place)"
          :text="option.label"
          @click="selectPlace(option.place)"
        />
      </view>
    </scroll-view>
    <view
      class="matrix__body"
      :class="{ 'matrix__body--map': showAtlas && visibleRows.length }"
    >
      <view
        v-if="visibleRows.length"
        class="matrix__rows"
        role="group"
        aria-label="各地说法和读音"
      >
        <view
          v-for="row in visibleRows"
          :key="row.uid"
          class="matrix__row"
          :class="{
            'matrix__row--playing': activeUid === row.uid,
            'matrix__row--selected': row.pointId && row.pointId === initialFocus.place,
          }"
          @click="open(row)"
        >
          <text class="matrix__location">
            {{ pointLabel(row) }}
          </text>
          <view
            class="matrix__word"
            role="link"
            tabindex="0"
            :aria-label="'查看' + audioLabel(row) + '词条'"
            @keydown.enter.space.stop.prevent="open(row)"
          >
            <view class="matrix__reading">
              <ReadingHeadword
                :stratum="row.stratum"
                :stratum-conflict="row.disputed"
                :writing="row.writing || '写法待补'"
                :entry="{ planView: false }"
                :variant="previewVariant(row)"
                compact
                hide-source
                hide-attribution
              />
              <text
                v-if="ipaLabel(row)"
                class="matrix__ipa"
                @click.stop
              >
                {{ ipaLabel(row) }}
              </text>
            </view>
            <text
              v-if="pronunciationNote(row)"
              class="matrix__note"
            >
              {{ pronunciationNote(row) }}
            </text>
            <text
              v-if="row.disputed"
              class="matrix__note"
            >
              读音有分歧
            </text>
            <text
              v-if="gloss(row)"
              class="matrix__gloss"
            >
              {{ gloss(row) }}
            </text>
          </view>
          <view
            class="matrix__actions"
            @click.stop
            @keydown.stop
          >
            <view
              v-if="activeUid === row.uid && activePhase === 'playing'"
              class="matrix__wave"
              aria-hidden="true"
            >
              <text class="matrix__wave-bar" />
              <text class="matrix__wave-bar" />
              <text class="matrix__wave-bar" />
            </view>
            <InlinePhonetic
              v-if="row.recordingId"
              :uid="row.uid"
              icon-only
              :recording-id="row.recordingId"
              :recording-count="row.recordingIds.length"
              :label="audioLabel(row)"
              size="sm"
              @error="playbackError(row.recordingId)"
            />
            <BaseButton
              v-if="row.recordingIds.length > 1"
              icon="refresh"
              shape="circle"
              :title="nextLabel(row)"
              :aria-label="nextLabel(row)"
              variant="ghost"
              size="extra-small"
              @click="nextRecording(row)"
            />
            <BaseButton
              v-if="!row.recordingId && !row.checking && canRecord"
              :text="row.pinyin || row.ipa ? '缺声 · 补录' : '补录'"
              :title="recordLabel(row)"
              :aria-label="recordLabel(row)"
              variant="ghost"
              size="extra-small"
              class="matrix__record"
              @click="record(row)"
            />
          </view>
        </view>
      </view>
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
import { readingPlace } from '@/utils/readingContext';
import readingLabels from '@/utils/readingLabels';
import { orderByAccent, primaryAccent } from '@/utils/readingPreference';
import { writingContext } from '@/services/writingTabs';
import BaseButton from '@/components/BaseButton.vue';
import audioPlayer from '@/services/audioPlayer';
import { canPlayRecording, forgetUnavailable } from '@/services/playbackAvailability';
import { CAPABILITIES, isCapabilityEnabled } from '@/services/capabilities';
import { openWrittenForm } from '@/services/lexicon';
import { goEntryDetail, goRecord, goRecordingDetail } from '@/services/navigation';
import { requestRecordingPoster } from '@/services/recordingTabs';
// #ifdef MP-WEIXIN
import { canMakeMiniPoster } from '@/utils/miniRecordingPoster';
// #endif
import { comparisonRows } from './conceptExpressionGroups';
import LexiconAtlas from './LexiconAtlas.vue';
import InlinePhonetic from './InlinePhonetic.vue';
import ReadingHeadword from './ReadingHeadword.vue';

let instance = 0;

export default {
  components: {
    BaseButton, LexiconAtlas, InlinePhonetic, ReadingHeadword,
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
      selectedPlace: '',
      activeUid: '',
      activePhase: 'idle',
      tour: false,
      failed: 0,
      clipIndex: {},
      available: {},
      probe: 0,
    };
  },
  computed: {
    candidates() { return comparisonRows(this.points, this.expressions, this.prefix); },
    comparisonLabel() {
      const points = this.matchedRows.map((row) => row.variant.dialect);
      const visible = readingLabels(points);
      if (points.length === this.rows.length) return visible;
      // Only hidden filter options need the full set. A single visible
      // accent keeps its normal place label, independent of hidden rows.
      const shown = new Set(points);
      const all = readingLabels(this.rows.map((row) => row.variant.dialect));
      return (dialect) => (shown.has(dialect) ? visible(dialect) : all(dialect));
    },
    rows() {
      const usable = (id) => this.available[id] === true;
      return orderByAccent(this.candidates, primaryAccent(), (item) => item.variant.dialect)
        .map((row) => {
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
    writings() { return [...new Set(this.rows.map((row) => row.writing).filter(Boolean))]; },
    filters() {
      const places = new Map();
      this.rows.forEach((row) => {
        if (row.place && !places.has(row.place)) places.set(row.place, this.pointLabel(row));
      });
      return [{ place: '', label: '全部地区' }, ...Array.from(places, ([place, label]) => ({
        place, label,
      }))];
    },
    canRecord() { return isCapabilityEnabled(CAPABILITIES.RECORDING); },
    matchedRows() {
      return this.selectedPlace
        ? this.rows.filter((row) => row.place === this.selectedPlace) : this.rows;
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
    highlightedIds() { return this.selectedPlace ? Object.keys(this.previews) : []; },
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
        text: this.tour ? '停止巡音' : '巡音连播',
        title: this.tour ? '停止巡音' : '巡音连播各地说法',
        ariaLabel: this.tour ? '停止巡音' : '巡音连播各地说法',
        icon: this.tour ? 'stop-circle' : 'play-circle',
        'aria-pressed': String(this.tour),
      };
    },
    queue() {
      const clips = new Set();
      return this.visibleRows.filter((row) => {
        const id = String(row.recordingId);
        if (!row.recordingId || clips.has(id)) return false;
        clips.add(id);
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
    showAtlas(enabled) {
      if (!enabled) {
        this.stopPlayback();
        this.points = [];
        this.selectedPlace = '';
      }
    },
  },
  mounted() {
    this.unsubscribe = audioPlayer.subscribe(({ uid, queue, phase }) => {
      this.activeUid = uid.startsWith(this.prefix) ? uid : '';
      this.activePhase = this.activeUid ? phase : 'idle';
      this.tour = !!this.activeUid && queue;
    });
  },
  beforeUnmount() {
    this.probe += 1;
    this.stopPlayback();
    this.unsubscribe?.();
  },
  methods: {
    focusPoint(focus) {
      if (focus.place && focus.layer === 'dialect') {
        if (this.selectedPlace && !this.previews[focus.place]) this.selectPlace('');
        if (this.active && !this.active.pointIds.includes(focus.place)) this.stopPlayback();
      }
      this.$emit('focus', focus);
    },
    ipaLabel(row) {
      const ipa = formatIpa(row.ipa);
      return ipa && ipa !== formatIpa(row.pinyin) ? ipa : '';
    },
    pronunciationNote(row) {
      if (row.soundDifference) {
        const suffix = ` ${row.ipa}`;
        return this.ipaLabel(row) && row.soundDifference.endsWith(suffix)
          ? row.soundDifference.slice(0, -suffix.length) : row.soundDifference;
      }
      if (!row.pinyin && row.planned) return '本调待核';
      return !row.pinyin && !row.ipa && !row.recordingId ? '标音待补' : '';
    },
    gloss(row) {
      const label = this.conceptLabel.trim();
      return row.glosses.filter((gloss) => gloss.trim().replace(/。$/u, '') !== label).join('；');
    },
    audioLabel(row) {
      return [this.pointLabel(row), row.writing, row.pinyin].filter(Boolean).join(' ');
    },
    pointLabel(row) {
      return this.comparisonLabel(row.variant.dialect)
        || readingPlace(row.variant.dialect, row.location, null, true) || row.location
        || row.variant.dialect.name || '未标口音';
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
    stopPlayback() {
      if (this.activeUid) audioPlayer.stop(this.activeUid);
    },
    selectPlace(place) {
      if (this.selectedPlace === place) return;
      this.stopPlayback();
      this.failed = 0;
      this.selectedPlace = place;
    },
    playbackError(recordingId) {
      if (!recordingId) return;
      forgetUnavailable({ recordingId });
      // A failed playback may mean the recording was withdrawn. Recheck on
      // the next data load and avoid offering the stale clip in the meantime.
      this.available[recordingId] = false;
      this.failed += 1;
    },
    toggleTour() {
      if (this.tour) {
        this.stopPlayback();
        return;
      }
      this.failed = 0;
      const recordingIds = new Map(this.queue.map((row) => [row.uid, row.recordingId]));
      audioPlayer.playQueue(this.queue, (_error, uid) => this.playbackError(recordingIds.get(uid)));
    },
    nextRecording(row) {
      this.stopPlayback();
      const previous = row.recordingIds.indexOf(this.clipIndex[row.uid]);
      const index = ((previous < 0 ? 0 : previous) + 1) % row.recordingIds.length;
      const recordingId = row.recordingIds[index];
      this.clipIndex[row.uid] = recordingId;
      this.failed = 0;
      audioPlayer.togglePlay(row.uid, { recordingId }, () => this.playbackError(recordingId));
    },
    open(row) {
      this.stopPlayback();
      if (!row.writing) return goEntryDetail(row.entryId);
      return openWrittenForm(row.writing, {
        ...writingContext(this.conceptId, this.writings),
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
.matrix__controls, .matrix__filters, .matrix__actions, .matrix__reading {
  display: flex;
  align-items: center;
  gap: var(--space-1);
}
.matrix__controls { flex-wrap: wrap; }
.matrix__filter-scroll { width: 100%; }
.matrix__filters { width: max-content; padding: 3px; }
.matrix__tour, .matrix__more, .matrix__actions :deep(.base-button),
.matrix__filters :deep(.base-button) { margin: 0; }
.matrix__tour { min-height: 36px; }
.matrix__rows {
  min-width: 0;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-color);
}
.matrix__row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: var(--space-2);
  align-items: center;
  padding: 10px;
  overflow-wrap: anywhere;
  cursor: pointer;
}
.matrix__row + .matrix__row { border-top: 1px solid var(--border-color); }
.matrix__row:first-child { border-radius: var(--radius-md) var(--radius-md) 0 0; }
.matrix__row:last-child { border-radius: 0 0 var(--radius-md) var(--radius-md); }
.matrix__row:only-child { border-radius: var(--radius-md); }
.matrix__row--selected, .matrix__row--playing, .matrix__row:focus-within {
  background: var(--accent-subtle-color);
}
.matrix__row--playing { box-shadow: inset 3px 0 var(--accent-color); }
.matrix__location, .matrix__ipa, .matrix__note {
  font-size: var(--font-size-xs);
  color: var(--text-secondary-color);
}
.matrix__location { grid-column: 1; }
.matrix__word { grid-area: 2 / 1; }
.matrix__actions { grid-area: 1 / 2 / 3 / 3; }
.matrix__location, .matrix__ipa {
  width: fit-content;
  max-width: 100%;
  box-sizing: border-box;
  border-radius: var(--radius-md);
  padding: 3px 6px;
  background: var(--surface-subtle-color);
}
.matrix__ipa {
  font: 400 13px var(--font-mono, monospace);
  cursor: text;
  user-select: text;
}
.matrix__word {
  min-width: 0;
  color: var(--text-color);
}
.matrix__word:focus-visible, .matrix__filters :deep(.base-button:focus-visible) {
  outline: 2px solid var(--accent-color);
  outline-offset: 1px;
}
.matrix__reading { flex-wrap: wrap; }
.matrix__word :deep(.headword__writing) { font-size: 20px; }
.matrix__word :deep(.headword__syllable) { font-size: 15px; }
.matrix__word :deep(.headword__pairs) { gap: 4px 8px; }
.matrix__note, .matrix__gloss { display: block; line-height: 1.4; }
.matrix__gloss { margin-top: 3px; font-size: var(--font-size-sm); }
.matrix__actions { justify-content: flex-end; position: relative; }
.matrix__actions:empty { display: none; }
.matrix__actions :deep(.phonetic) { --voice-diameter: 36px; }
.matrix__record { border: 1px dashed var(--text-secondary-color); }
.matrix__wave {
  position: absolute;
  inset-inline-start: 0;
  transform: translateX(-100%);
  top: 0;
  height: 100%;
  display: flex;
  gap: 2px;
  align-items: center;
  color: var(--accent-color);
  pointer-events: none;
}
.matrix__wave-bar {
  width: 2px;
  height: 5px;
  background: currentColor;
  border-radius: 2px;
}
.matrix__wave-bar:nth-child(2) { height: 10px; }
.matrix__wave-bar:last-child { height: 7px; }
@media (prefers-reduced-motion: no-preference) {
  .matrix__wave-bar { animation: matrix-wave 0.65s ease-in-out alternate infinite; }
  .matrix__wave-bar:nth-child(2) { animation-delay: -0.4s; }
  .matrix__wave-bar:last-child { animation-delay: -0.2s; }
}
@keyframes matrix-wave {
  from { transform: scaleY(0.55); }
  to { transform: scaleY(1.3); }
}
/* #ifdef H5 */
.matrix { container: concept-matrix / inline-size; }
.matrix__rows { container: concept-rows / inline-size; }
@container concept-rows (min-width: 461px) {
  .matrix__row { grid-template-columns: minmax(0, 6.5rem) minmax(0, 1fr) auto; }
  .matrix__word, .matrix__actions { grid-area: auto; }
}
@container concept-matrix (min-width: 670px) {
  .matrix__body--map { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); align-items: start; }
}
/* #endif */
</style>
