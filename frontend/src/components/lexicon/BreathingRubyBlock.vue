<template>
  <RubyWordBlock
    v-if="!columns.length"
    :writing="writing"
    :spelling="spelling"
    :marks="marks"
    :unaligned="unaligned"
    :inferred="inferred"
    :semantic-loan="semanticLoan"
  />
  <view
    v-else
    class="breathing"
  >
    <view class="breathing-head">
      <text v-if="hasPitch">
        {{ legend }}
      </text>
      <text
        v-if="selected < 0"
        class="breathing-hint"
        aria-hidden="true"
      >
        点汉字看单字本音
      </text>
      <BaseButton
        class="breathing-density"
        variant="text"
        size="extra-small"
        :text="scholar ? '简明' : '学者全标'"
        @click="toggleDensity"
      />
    </view>
    <view
      class="ruby-grid"
      :style="grid"
    >
      <view
        v-for="(column, index) in columns"
        :key="index"
        class="ruby-col"
        :class="{ 'ruby-active': index === active }"
        role="button"
        tabindex="0"
        :aria-expanded="String(selected === index)"
        :aria-label="columnLabel(column)"
        @click.stop="select(index)"
        @keydown.enter.space.stop.prevent="select(index)"
      >
        <text class="ruby-top">
          {{ column.top === '□' ? '—' : column.top }}
        </text>
        <view
          v-if="column.liaison"
          class="ruby-arc"
          aria-hidden="true"
        />
        <text
          class="ruby-char"
          :class="{ 'ruby-selected': selected === index }"
        >
          {{ column.char }}
        </text>
        <ReadingStratumBadge
          v-if="column.seal"
          :stratum="column.seal"
        />
        <template v-if="scholar">
          <text class="ruby-full">
            本音 {{ column.citation || '待补' }}
          </text>
          <text class="ruby-full">
            实读 {{ column.surface || '待补' }}
          </text>
          <text class="ruby-full">
            {{ column.toneClass }} {{ column.mark }}
          </text>
        </template>
      </view>
    </view>
    <view
      v-if="hasPitch"
      :role="vetted ? 'button' : undefined"
      :tabindex="vetted ? 0 : undefined"
      :aria-label="vetted ? '播放当前读音的实录' : undefined"
      :class="{ 'pitch-action': vetted }"
      @click="play"
      @keydown.enter.space.stop.prevent="play"
    >
      <PitchKaraokeTrack
        :columns="columns"
        :active="active"
        :grid="grid"
        :trace="trace"
        :ratio="ratio"
      />
    </view>
    <SyllableXRayCard
      v-if="columns[selected]"
      :key="selected"
      ref="xray"
      :column="columns[selected]"
    />
    <AcousticWaveformBar
      v-if="duration || peaks.length"
      :peaks="peaks"
      :ratio="ratio"
      :duration="duration"
      @seek="$emit('seek', $event)"
      @play="$emit('play')"
    />
    <!-- #ifdef H5 -->
    <LocalPitchPractice
      v-if="hasSurface && pageActive"
      ref="practice"
      :key="identity"
      :has-recording="vetted"
      :page-active="pageActive"
      :can-contribute="allowContributePrompt"
      @start="startPractice"
      @trace="trace = $event"
      @request-record="$emit('request-record')"
    />
    <!-- #endif -->
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import { waveformPeaks } from '@/utils/audioPeaks';
import { rubyColumns } from '@/utils/rubyTone';
import { isPublicWordRecording } from '@/utils/entryPhoneticGrouper';
import AcousticWaveformBar from './AcousticWaveformBar.vue';
// #ifdef H5
import LocalPitchPractice from './LocalPitchPractice.vue';
// #endif
import PitchKaraokeTrack from './PitchKaraokeTrack.vue';
import ReadingStratumBadge, { stratumDescription } from './ReadingStratumBadge.vue';
import RubyWordBlock from './RubyWordBlock.vue';
import SyllableXRayCard from './SyllableXRayCard.vue';

const densityKey = 'ui_phonetic_density';

export default {
  components: {
    AcousticWaveformBar,
    BaseButton,
    PitchKaraokeTrack,
    ReadingStratumBadge,
    RubyWordBlock,
    SyllableXRayCard,
    // #ifdef H5
    LocalPitchPractice,
    // #endif
  },
  props: {
    writing: { type: String, required: true },
    spelling: { type: String, default: '' },
    reading: { type: Object, default: null },
    marks: { type: Array, default: () => [] },
    entry: { type: Object, default: null },
    progress: { type: Object, default: null },
    recording: { type: Object, default: null },
    pageActive: { type: Boolean, default: true },
    unaligned: Boolean,
    inferred: Boolean,
    semanticLoan: Boolean,
    alternate: Boolean,
    allowContributePrompt: Boolean,
  },
  emits: ['seek', 'play', 'request-record', 'practice-start'],
  data() {
    let scholar = false;
    try { scholar = uni.getStorageSync(densityKey) === 'scholar'; } catch { /* optional */ }
    return { selected: -1, scholar, trace: [] };
  },
  computed: {
    columns() { return rubyColumns(this.$props); },
    identity() {
      return JSON.stringify([this.entry?.id, this.reading?.id, this.writing, this.spelling]);
    },
    grid() {
      return { gridTemplateColumns: `repeat(${this.columns.length}, minmax(0, 1fr))` };
    },
    hasSurface() { return this.columns.some((col) => col.surfaceTone.length); },
    hasPitch() { return this.hasSurface || this.hasCitation; },
    hasCitation() {
      return this.columns.some((col) => col.citationTone.length
        && col.citationTone.join('') !== col.surfaceTone.join(''));
    },
    legend() {
      // #ifndef H5
      if (typeof window === 'undefined') return '五度调值';
      // #endif
      return [this.hasSurface && '实线实读', this.hasCitation && '虚线本调',
        this.trace.length && '金线为相对音高', this.duration && '按字均分示意'].filter(Boolean).join(' · ');
    },
    vetted() { return this.pageActive && isPublicWordRecording(this.recording); },
    peaks() {
      if (!this.vetted) return [];
      return waveformPeaks(this.recording.waveform_peaks || this.progress?.waveform_peaks);
    },
    duration() {
      const seconds = this.progress?.duration;
      return this.vetted && Number.isFinite(seconds) && seconds > 0 ? seconds : 0;
    },
    ratio() {
      const time = this.progress?.currentTime;
      return !this.duration || !Number.isFinite(time)
        ? 0 : Math.min(1, Math.max(0, time / this.duration));
    },
    active() {
      return this.duration
        ? Math.min(this.columns.length - 1, Math.floor(this.ratio * this.columns.length)) : -1;
    },
  },
  watch: {
    identity() { this.selected = -1; this.trace = []; },
    pageActive(value) { if (!value) this.selected = -1; },
    // #ifdef H5
    duration(value) {
      if (value > 0) this.$refs.practice?.cancelActiveCapture?.();
    },
    // #endif
  },
  methods: {
    columnLabel(column) {
      return [column.char, column.top, stratumDescription(column.seal), '查看单字读音']
        .filter(Boolean).join(' ');
    },
    play(event) {
      if (this.vetted && !event?.repeat) this.$emit('play');
    },
    toggleDensity() {
      this.scholar = !this.scholar;
      try {
        uni.setStorageSync(densityKey, this.scholar ? 'scholar' : 'simple');
      } catch { /* Still usable for the current view. */ }
    },
    select(index) { this.selected = this.selected === index ? -1 : index; },
    startPractice() {
      this.$refs.xray?.stopPlayback();
      this.$emit('practice-start');
    },
  },
};
</script>

<style scoped>
.pitch-action { cursor: pointer; }
.pitch-action:focus-visible { outline: 2px solid var(--accent-color); }
.breathing { width: 100%; min-width: 0; color: var(--text-color); }
.breathing-head { display: flex; align-items: center; gap: 4px 8px; flex-wrap: wrap; }
.breathing-head, .ruby-full { color: var(--text-secondary-color); font-size: var(--font-size-xs); }
.breathing-hint { color: var(--muted-color); font-size: var(--font-size-xs); }
.breathing-head .breathing-density { margin-inline-start: auto; }
.ruby-grid { display: grid; }
.ruby-col {
  position: relative;
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  min-width: 0;
  overflow-wrap: anywhere;
  cursor: pointer;
}
.ruby-active { color: var(--accent-color); transform: translateY(-2px); }
.ruby-top { font-family: var(--font-mono, monospace); font-size: var(--font-size-sm); }
.ruby-arc {
  position: absolute;
  top: 0.45em;
  left: calc(100% - 7px);
  width: 14px;
  height: 6px;
  border-top: 1px solid var(--accent-color);
  border-radius: 50%;
  opacity: .65;
}
.ruby-char {
  font: 700 clamp(36px, 5vw, 44px)/1.2 'Box Rare Han', 'Songti SC', STSong, SimSun, serif;
  border-bottom: 2px solid transparent;
}
.ruby-selected { border-bottom-color: var(--accent-color); }
.ruby-col:focus-visible { outline: 2px solid var(--accent-color); }
@media (prefers-reduced-motion: reduce) { .ruby-active { transform: none; } }
</style>
