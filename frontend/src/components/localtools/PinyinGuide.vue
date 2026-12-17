<template>
  <view class="pinyin-guide">
    <text
      v-for="section in introduction"
      :key="section.title"
      class="guide-intro"
    >
      {{ section.text }}
    </text>
    <view
      v-if="groups.length > 1"
      class="guide-nav"
      role="group"
      aria-label="拼音类别"
    >
      <BaseButton
        v-for="(group, index) in groups"
        :key="group.title"
        size="small"
        :variant="activeIndex === index ? 'primary' : 'ghost'"
        :text="group.title"
        :aria-pressed="String(activeIndex === index)"
        @click="activeIndex = index"
      />
    </view>
    <view
      v-if="activeGroup"
      class="guide-section"
      role="list"
      :aria-label="activeGroup.title"
    >
      <text
        v-if="activeGroup.text"
        class="guide-intro"
      >
        {{ activeGroup.text }}
      </text>
      <view
        v-for="row in activeRows"
        :key="row.key"
        class="guide-row"
        role="listitem"
      >
        <view class="guide-reading">
          <text class="guide-form">
            {{ row.form }}
          </text>
          <text
            v-if="row.ipa"
            class="guide-ipa"
          >
            {{ row.ipa }}
          </text>
        </view>
        <text v-if="row.example">
          {{ row.example }}
        </text>
        <view class="guide-actions">
          <InlinePhonetic
            v-if="row.mode"
            ref="players"
            size="sm"
            :label="[row.form, row.example].filter(Boolean).join(' · ')"
            :audio-url="row.audioUrl"
            :recording-id="row.recordingId"
            :tts-payload="row.ttsPayload"
            :icon-only="row.mode !== 'synthetic'"
            @error="unavailable(row)"
          />
          <text
            v-else-if="failures[row.key]"
            class="guide-status"
            role="status"
          >
            试听暂不可用
          </text>
          <BaseButton
            v-if="row.entry_id"
            size="small"
            variant="ghost"
            toolbar
            icon="chevron-right"
            title="查看词条"
            aria-label="查看词条"
            @click="goEntryDetail(row.entry_id)"
          />
        </view>
      </view>
    </view>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import InlinePhonetic from '@/components/lexicon/InlinePhonetic.vue';
import oldGuide from '@/const/pinyin';
import { CITY_DIALECT, normalizeCitySpeechExample } from '@/services/citySpeech';
import { useDialectCapabilities } from '@/services/dialectCapabilities';
import { goEntryDetail } from '@/services/navigation';

const LEGACY_GROUPS = [
  ['声母', oldGuide.shengmu],
  ['韵母 · 开尾', oldGuide.kai],
  ['韵母 · 鼻尾', oldGuide.bi],
  ['韵母 · 塞尾', oldGuide.se],
  ['声调', oldGuide.tone],
].map(([title, rows]) => ({
  title,
  rows: rows.map((row) => ({
    form: row.pinyin || row.type,
    ipa: row.IPA || row.tone,
    example: row.example,
    legacyKey: row.pinyin || row.type,
  })),
}));

function sample(example = '') {
  const [writing, pinyin] = example.trim().split(/\s+/u);
  const exactPinyin = normalizeCitySpeechExample(pinyin);
  return { key: writing && exactPinyin ? [writing, exactPinyin].join(' ') : '', pinyin: exactPinyin };
}

export default {
  components: { BaseButton, InlinePhonetic },
  props: {
    sections: { type: Array, required: true },
    soundRows: { type: Array, default: () => [] },
    cityGuide: Boolean,
    localReference: Boolean,
  },
  setup(props) {
    return { cityCaps: useDialectCapabilities(() => (props.cityGuide ? CITY_DIALECT : 'all')) };
  },
  data() { return { activeIndex: 0, failures: {} }; },
  computed: {
    introduction() { return this.sections.filter(({ rows, text }) => !rows?.length && text); },
    publishedGroups() {
      return this.sections.filter(({ rows }) => rows?.length);
    },
    groups() { return this.localReference ? LEGACY_GROUPS : this.publishedGroups; },
    activeGroup() { return this.groups[this.activeIndex] || this.groups[0]; },
    references() {
      const pairs = new Map(this.soundRows.map((row) => (
        [[row.character, row.form].join(' '), row]
      )));
      this.publishedGroups.flatMap(({ rows }) => rows).forEach((row) => {
        const { key } = sample(row.example);
        if (key) pairs.set(key, { ...pairs.get(key), ...row });
      });
      return pairs;
    },
    activeRows() {
      const base = import.meta.env.VITE_PINYIN_AUDIO_BASE_URL?.trim().replace(/\/+$/u, '') || '';
      const hasClips = this.localReference && /^https:\/\/[^/?#]+(?:\/[^?#]*)?$/iu.test(base);
      return (this.activeGroup?.rows || []).map((row, index) => {
        const key = [this.activeGroup.title, row.form, index].join(':');
        const sounds = sample(row.example);
        const reference = { ...this.references.get(sounds.key), ...row };
        const failed = this.failures[key] || {};
        const canUseRecording = reference.recording_id && !failed.recording;
        const canSynthesize = this.cityGuide && this.cityCaps.hasCityTts
          && sounds.pinyin && !failed.synthetic;
        let playback = {};
        if (hasClips && row.legacyKey && !failed.legacy) {
          playback = {
            mode: 'legacy',
            audioUrl: `${base}/${encodeURIComponent(row.legacyKey)}.mp3`,
          };
        } else if (canUseRecording) {
          playback = { mode: 'recording', recordingId: reference.recording_id };
        } else if (canSynthesize) {
          playback = {
            mode: 'synthetic',
            ttsPayload: {
              dialect: CITY_DIALECT, notation: 'pinyin', text: sounds.pinyin, style: 'citation',
            },
          };
        }
        return { ...reference, key, ...playback };
      });
    },
  },
  methods: {
    goEntryDetail,
    stopPlayback() { (this.$refs.players || []).forEach((player) => player.stopPlayback()); },
    unavailable({ key, mode }) {
      this.failures[key] = { ...this.failures[key], [mode]: true };
    },
  },
};
</script>

<style scoped>
.pinyin-guide,
.guide-section {
  display: grid;
  gap: var(--space-3);
  min-width: 0;
}
.pinyin-guide { margin-block-start: var(--space-4); }
.guide-intro { color: var(--text-secondary-color); line-height: 1.65; }
.guide-nav,
.guide-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}
.guide-row {
  display: grid;
  grid-template-columns: minmax(5em, auto) minmax(0, 1fr) auto;
  align-items: center;
  gap: var(--space-2);
  border-bottom: 1px solid var(--border-color);
  padding: var(--space-2) 0;
  overflow-wrap: anywhere;
}
.guide-reading {
  display: grid;
  gap: 2px;
}
.guide-form { font-weight: 700; }
.guide-ipa,
.guide-status { color: var(--text-secondary-color); font-size: var(--font-size-sm); }
@media (max-width: 400px) {
  .guide-row { grid-template-columns: minmax(3.5em, auto) minmax(0, 1fr) auto; }
}
</style>
