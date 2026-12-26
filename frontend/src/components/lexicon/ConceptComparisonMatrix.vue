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
    <view
      v-if="pitchColumns.length"
      class="matrix__contour"
    >
      <text class="matrix__note">
        {{ pointLabel(pitchRow) }} · {{ pitchRow.writing }} {{ pitchRow.pinyin }}
      </text>
      <PitchKaraokeTrack
        :columns="pitchColumns"
        :grid="{ gridTemplateColumns: `repeat(${pitchColumns.length}, minmax(0,1fr))` }"
        :active="-1"
        :ratio="0"
        :trace="[]"
      />
    </view>
    <DialectTreeFilterBar
      v-if="hasBranches || activePrefix"
      :model-value="activePrefix"
      :dialects="dialects"
      label="按地区筛选读音"
      @update:model-value="selectPrefix"
    />
    <view
      class="matrix__body"
      :class="{ 'matrix__body--map': (showAtlas || topology.length) && visibleRows.length }"
    >
      <view
        v-if="visibleRows.length"
        class="matrix__rows"
        role="group"
        aria-label="各地说法和读音"
      >
        <view
          v-for="group in displayGroups"
          :key="group.key || group.members[0].uid"
          class="matrix__group"
        >
          <BaseButton
            v-if="group.kind === 'homophones'"
            class="matrix__summary"
            variant="text"
            shape="rectangle"
            block
            :aria-expanded="String(isExpanded(group))"
            :aria-label="group.spelling + '，' + summaryLabel(group)"
            @click="toggleGroup(group)"
          >
            <UniversalLexiconRow
              class="matrix__summary-row"
              :writing="group.spelling"
              :spelling="group.members[0].pinyin"
              :ipa="group.ipa"
              :stratum="group.members[0].stratum || ''"
              :summary="summaryLabel(group)"
            />
            <text aria-hidden="true">
              {{ isExpanded(group) ? '▴' : '▾' }}
            </text>
          </BaseButton>
          <view
            v-for="row in shownMembers(group)"
            :key="row.uid"
            class="matrix__row"
            :class="{
              'matrix__row--playing': activeUid === row.uid,
              'matrix__row--selected': row.pointId && row.pointId === initialFocus.place,
            }"
            @click="open(row)"
          >
            <UniversalLexiconRow>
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
                  <WritingHint
                    :entry="row"
                    regional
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
              <template #actions>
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
                    icon="microphone"
                    text="补录"
                    :title="recordLabel(row)"
                    :aria-label="recordLabel(row)"
                    variant="ghost"
                    size="extra-small"
                    class="matrix__record"
                    @click="record(row)"
                  />
                </view>
              </template>
            </UniversalLexiconRow>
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
        @activate="activatePoint"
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
      <DialectMap
        v-if="topology.length"
        :points="topology"
        :previews="topologyLabels"
        :active-id="active?.uid"
        :selected-id="selectedUid"
        @select="activateLocal($event.code)"
      />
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
import { formatIpa, formatSpelling } from '@/utils/phoneticFormat';
import { matchesDialect, rollUpHomophonousSubtrees } from '@/utils/dialectTreeAggregation';
import DialectTreeFilterBar from '@/components/DialectTreeFilterBar.vue';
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
// #ifdef MP-WEIXIN || MP-XHS
import { canMakeMiniPoster } from '@/utils/miniRecordingPoster';
// #endif
import { rubyColumns } from '@/utils/rubyTone';
import { writingHint } from '@/utils/orthography';
import WritingHint from './WritingHint.vue';
import UniversalLexiconRow from './UniversalLexiconRow.vue';
import PitchKaraokeTrack from './PitchKaraokeTrack.vue';
import { comparisonRows } from './conceptExpressionGroups';
import DialectMap from './DialectMap.vue';
import LexiconAtlas from './LexiconAtlas.vue';
import InlinePhonetic from './InlinePhonetic.vue';
import ReadingHeadword from './ReadingHeadword.vue';

let instance = 0;

export default {
  components: {
    DialectTreeFilterBar,
    WritingHint,
    UniversalLexiconRow,
    BaseButton,
    DialectMap,
    LexiconAtlas,
    InlinePhonetic,
    ReadingHeadword,
    PitchKaraokeTrack,
  },
  provide() {
    // Only the chosen clip can represent a reading. Never select a clip
    // from a different row or put preview intent in the resulting URL.
    // #ifdef MP-WEIXIN || MP-XHS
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
  emits: ['active-variant-change', 'selection', 'focus', 'load-entries', 'load-more'],
  data() {
    instance += 1;
    return {
      prefix: `matrix-${instance}-`,
      points: [],
      activePrefix: '',
      expanded: {},
      selectedUid: '',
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
    dialects() { return this.rows.map((row) => row.variant.dialect); },
    hasBranches() {
      const codes = this.dialects.map((dialect) => dialect?.qualified_code).filter(Boolean);
      return new Set(codes).size > 1;
    },
    canRecord() { return isCapabilityEnabled(CAPABILITIES.RECORDING); },
    matchedRows() {
      return this.rows.filter((row) => matchesDialect(row.variant.dialect, this.activePrefix));
    },
    displayGroups() {
      return rollUpHomophonousSubtrees(this.visibleRows, {
        complete: !this.busy && !this.more && !this.error,
        getDialect: (row) => row.variant.dialect,
        getPronunciation: (row) => ({
          verified: row.comparable && !row.alternateWritings.length,
          disputed: row.disputed,
          spelling: row.writing,
          ipa: row.ipa,
          scope: JSON.stringify([row.variant.ipa_context, row.stratum || '', row.pinyin || '']),
        }),
      });
    },
    visibleRows() {
      const focus = this.initialFocus.place;
      return this.matchedRows.map((row) => (
        focus && row.pointIds.includes(focus) ? { ...row, pointId: focus } : row
      ));
    },
    active() { return this.visibleRows.find((row) => row.uid === this.activeUid); },
    pitchRow() {
      return this.active || this.visibleRows.find((row) => row.uid === this.selectedUid);
    },
    pitchColumns() {
      const row = this.pitchRow;
      if (!row || row.disputed || row.variant?.status !== 'reviewed'
        || /推导|推测|拟音|待核|未核/u.test(row.variant.plan_note || '')) return [];
      const columns = rubyColumns({
        writing: row.writing, reading: row.variant, spelling: row.pinyin, marks: [],
      });
      return columns.some((col) => col.surfaceTone.length || col.citationTone.length)
        ? columns : [];
    },
    topology() {
      if (this.showAtlas && this.points.length) return [];
      return this.visibleRows.filter((row) => (
        row.place && row.variantId && row.variant.status === 'reviewed'
          && !row.disputed && !row.variant.inferred && !row.variant.questionable
          && !/推导|推测|拟音|待核|未核/u.test(row.variant.plan_note || '')
          && (row.ipa || row.pinyin || row.recordingId)
      )).map((row) => ({
        code: row.uid, accentLabels: [this.pointLabel(row)], name: this.pointLabel(row),
      }));
    },
    topologyLabels() {
      return Object.fromEntries(this.visibleRows.map((row) => [row.uid, {
        writing: row.writing,
        writingHint: writingHint(row, true),
        silent: !row.recordingId && !row.checking,
        color: row.color,
      }]));
    },
    activeCaption() {
      if (!this.active) return '';
      return [this.pointLabel(this.active), this.active.writing].filter(Boolean).join(' · ');
    },
    highlightedIds() { return this.activePrefix ? Object.keys(this.previews) : []; },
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
          writingHint: writingHint(row, true),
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
    conceptId() {
      this.stopPlayback();
      this.activePrefix = '';
      this.expanded = {};
      this.selectedUid = '';
    },
    showAtlas(enabled) {
      if (!enabled) {
        this.stopPlayback();
        this.points = [];
        this.activePrefix = '';
      }
    },
  },
  mounted() {
    this.unsubscribe = audioPlayer.subscribe(({ uid, queue, phase }) => {
      this.activeUid = uid.startsWith(this.prefix) ? uid : '';
      this.activePhase = this.activeUid ? phase : 'idle';
      this.tour = !!this.activeUid && queue;
      if (this.active && phase === 'playing') {
        this.selectedUid = this.active.uid;
        this.$emit('active-variant-change', this.active);
      }
    });
  },
  beforeUnmount() {
    this.probe += 1;
    this.stopPlayback();
    this.unsubscribe?.();
  },
  methods: {
    summaryLabel(group) {
      const places = group.places.slice(0, 2).map((point) => point.name).join('、');
      const count = group.places.length > 2 ? `等${group.places.length}地` : '';
      return `${group.name} · ${places}${count}同音`;
    },
    isExpanded(group) {
      if (this.expanded[group.key] != null) return this.expanded[group.key];
      const { place } = this.initialFocus;
      return group.members.some((row) => row.uid === this.activeUid
        || (place && row.pointIds.includes(place)));
    },
    shownMembers(group) {
      return group.kind === 'row' || this.isExpanded(group) ? group.members : [];
    },
    toggleGroup(group) {
      this.expanded[group.key] = !this.isExpanded(group);
    },
    activatePoint(id) {
      // A marker may combine multiple accents. Do not assign its first
      // record to the others, or infer an accent from a recording place.
      const matches = this.rows.filter((item) => item.pointIds.includes(id));
      const codes = new Set(matches.map((item) => item.dialectCode));
      if (codes.size === 1 && matches[0].dialectCode) this.selectPrefix(matches[0].dialectCode);
      const row = this.previews[id];
      if (!row || row.disputed || row.variant?.questionable || row.variant?.inferred) return;
      if (row.recordingId && row.uid !== this.activeUid) this.playPoint(row);
      else if (!row.recordingId && row.variant?.status === 'reviewed' && !row.checking) {
        this.selectedUid = row.uid;
        this.$emit('active-variant-change', row);
      }
    },
    activateLocal(uid) {
      if (!this.topology.some((point) => point.code === uid)) return;
      const row = this.visibleRows.find((item) => item.uid === uid);
      if (row.dialectCode) this.selectPrefix(row.dialectCode);
      this.selectedUid = uid;
      if (!row.recordingId) this.$emit('active-variant-change', row);
      if (row.recordingId) this.playPoint(row);
      else if (this.canRecord && !row.checking) this.record(row);
      else this.open(row);
    },
    playPoint(row) {
      const { recordingId, uid } = row;
      this.failed = 0;
      audioPlayer.togglePlay(uid, { recordingId }, () => this.playbackError(recordingId), {
        shared: true,
      });
    },
    focusPoint(focus) {
      if (focus.place && focus.layer === 'dialect') {
        if (this.activePrefix && !this.previews[focus.place]) this.selectPrefix('');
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
        romanization: formatSpelling(row.pinyin),
        surface_romanization: row.variant?.shared_contour ? row.variant.surface_romanization : '',
        register_annotation: row.register,
      };
    },
    stopPlayback() {
      if (this.activeUid) audioPlayer.stop(this.activeUid);
    },
    selectPrefix(place) {
      if (this.activePrefix === place) return;
      this.stopPlayback();
      this.failed = 0;
      this.activePrefix = place;
      this.selectedUid = '';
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
      const onError = (_error, uid) => this.playbackError(recordingIds.get(uid));
      audioPlayer.playQueue(this.queue, onError, { shared: true });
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
.matrix__contour { width: min(100%, 32rem); margin-inline: auto; }
.matrix, .matrix__body {
  display: grid;
  min-width: 0;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-2);
}
.matrix__controls, .matrix__actions, .matrix__reading {
  display: flex;
  align-items: center;
  gap: var(--space-1);
}
.matrix__controls { flex-wrap: wrap; }
.matrix__summary-row {
  flex: 1;
  padding: 5px 9px;
  text-align: start;
  font-weight: 400;
}
.matrix__summary :deep(.t-button__content) { width: 100%; min-width: 0; }
.matrix__tour, .matrix__more, .matrix__actions :deep(.base-button) { margin: 0; }
.matrix__tour { min-height: 36px; }
.matrix__rows {
  min-width: 0;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-color);
}
.matrix__row {
  padding: 8px 10px;
  overflow-wrap: anywhere;
  cursor: pointer;
}
.matrix__group + .matrix__group,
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
.matrix__word { flex: 1 1 9rem; }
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
.matrix__word:focus-visible {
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
@container concept-matrix (min-width: 670px) {
  .matrix__body--map { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); align-items: start; }
}
/* #endif */
</style>
