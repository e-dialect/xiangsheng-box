<template>
  <view
    v-if="rows.length"
    class="regional-previews"
    role="group"
    aria-label="公开读音试听"
    @tap.stop
    @click.stop
    @keydown.stop
  >
    <UniversalLexiconRow
      v-for="row in rows"
      :key="row.featured_recording_id"
      class="regional-previews__sample"
    >
      <view class="regional-previews__reading">
        <text
          v-if="row.place_label"
          class="regional-previews__place"
        >
          {{ row.place_label }}
        </text>
        <RubyWordBlock
          :writing="row.headword"
          :spelling="formatSpelling(row.pinyin)"
          compact
        />
        <text
          v-if="row.ipa && formatIpa(row.pinyin) !== formatIpa(row.ipa)"
          class="regional-previews__phonetic"
        >
          {{ formatIpa(row.ipa) }}
        </text>
      </view>
      <template #actions>
        <InlinePhonetic
          icon-only
          shared
          size="sm"
          :label="[row.place_label, row.headword, row.pinyin].filter(Boolean).join(' ')"
          :recording-id="row.featured_recording_id"
        />
      </template>
    </UniversalLexiconRow>
  </view>
</template>

<script>
import UniversalLexiconRow from '@/components/lexicon/UniversalLexiconRow.vue';
import { validRecordingId } from '@/services/sharedRecording';
import { formatIpa, formatSpelling } from '@/utils/phoneticFormat';
import RubyWordBlock from './RubyWordBlock.vue';
import InlinePhonetic from './InlinePhonetic.vue';

export default {
  components: {
    UniversalLexiconRow, InlinePhonetic, RubyWordBlock,
  },
  props: { variants: { type: Array, default: () => [] } },
  computed: {
    rows() {
      return this.variants.filter((row) => (
        row?.headword && validRecordingId(row.featured_recording_id)
      )).slice(0, 3);
    },
  },
  methods: { formatIpa, formatSpelling },
};
</script>

<style scoped>
.regional-previews, .regional-previews__reading {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px 6px;
  min-width: 0;
}
.regional-previews__sample {
  display: flex;
  align-items: center;
  gap: 6px;
  max-width: 100%;
  min-width: 0;
  padding: 3px 4px 3px 8px;
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
  color: var(--text-color);
}
.regional-previews__sample :deep(.phonetic) { --voice-diameter: 36px; }
.regional-previews__place, .regional-previews__phonetic {
  font-size: var(--font-size-xs);
  color: var(--text-secondary-color);
  overflow-wrap: anywhere;
}
.regional-previews__phonetic { font-family: var(--font-mono, monospace); }
</style>
