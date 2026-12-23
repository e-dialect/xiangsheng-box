<template>
  <view
    class="sense-list"
    role="list"
  >
    <view
      v-for="row in rows"
      :id="'entry-sense-' + row.sense.id"
      :key="row.sense.id"
      role="listitem"
      class="sense-row"
      :class="{
        'sense-row--highlight': row.sense.id === anchor,
        'sense-row--single': rows.length === 1,
      }"
    >
      <BaseButton
        v-if="canPick && row.sense.status === 'reviewed'"
        class="sense-row__choice"
        shape="circle"
        size="small"
        :variant="row.sense.id === selected ? 'primary' : 'ghost'"
        :aria-pressed="String(row.sense.id === selected)"
        :aria-label="'选择第 ' + row.sense.sense_number + ' 条释义用于分享'"
        :text="String(row.sense.sense_number)"
        @click="$emit('pick', row.sense.id)"
      />
      <text
        v-else
        class="sense-row__number"
      >
        {{ row.sense.sense_number }}
      </text>
      <view class="sense-row__content">
        <BaseButton
          v-if="row.binding"
          class="sense-row__binding"
          size="small"
          variant="ghost"
          :aria-pressed="String(row.binding.key === readingKey)"
          :text="'仅限 ' + row.binding.label"
          @click="$emit('reading', row.binding.value)"
        />
        <view class="sense-row__definition">
          <ReaderText
            v-if="row.text"
            class="sense-row__gloss"
            :text="row.text"
            :tokens="row.tokens"
            :headword="entry.display_writing"
            :entry-id="entry.id"
            @lookup="$emit('lookup')"
          />
          <ReadingDoubt v-if="row.sense.readingUncertain" />
        </view>
        <view
          v-if="row.sense.usage_note"
          class="sense-row__note"
        >
          {{ row.sense.usage_note }}
        </view>
        <SenseExamples
          :examples="row.examples"
          :compounds="row.sense.compounds"
          :compact="row.compact"
          :headword="entry.display_writing || ''"
          :entry-id="entry.id"
          @lookup="$emit('lookup')"
        />
        <InlinePhonetic
          v-for="(clip, index) in row.sense.public_example_recording_ids"
          ref="examples"
          :key="clip"
          :recording-id="clip"
          :label="'第 ' + row.sense.sense_number + ' 义例句录音 ' + (index + 1)"
          icon-only
          size="sm"
        />
        <SenseEvidenceDrawer
          :sense="row.sense"
          :open="evidenceId === row.sense.id"
          :entry-id="entry.id"
          :sources="row.sources"
          :reader-sources="readerSources"
          :can-correct="canCorrect && row.sense.status === 'reviewed'"
          @toggle="$emit('evidence', $event)"
          @lookup="$emit('lookup')"
          @correct="$emit('correct', $event)"
        />
        <SenseConcepts
          v-if="row.concepts"
          :concepts="row.concepts"
          @lookup="$emit('lookup')"
        />
      </view>
    </view>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import ReaderText from '@/components/lexicon/ReaderText.vue';
import ReadingDoubt from '@/components/lexicon/ReadingDoubt.vue';
import InlinePhonetic from '@/components/lexicon/InlinePhonetic.vue';
import SenseExamples from '@/components/SenseExamples.vue';
import SenseConcepts from '@/components/SenseConcepts.vue';
import SenseEvidenceDrawer from './SenseEvidenceDrawer.vue';

export default {
  components: {
    BaseButton,
    ReaderText,
    ReadingDoubt,
    InlinePhonetic,
    SenseExamples,
    SenseConcepts,
    SenseEvidenceDrawer,
  },
  props: {
    entry: { type: Object, required: true },
    rows: { type: Array, required: true },
    readerSources: { type: Object, required: true },
    evidenceId: { type: Number, default: null },
    anchor: { type: Number, default: null },
    selected: { type: Number, default: null },
    readingKey: { type: String, default: '' },
    canPick: Boolean,
    canCorrect: Boolean,
  },
  emits: ['pick', 'lookup', 'reading', 'correct', 'evidence'],
  methods: {
    stopPlayback() {
      this.$refs.examples?.forEach((player) => player.stopPlayback?.());
    },
  },
};
</script>

<style scoped>
.sense-list {
  background: var(--surface-color);
  border-radius: var(--radius-lg);
}
.sense-row {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  padding: var(--space-3);
  gap: var(--space-3);
  align-items: start;
  scroll-margin-top: 110px;
}
.sense-row + .sense-row { border-top: 1px solid var(--border-color); }
.sense-row__number {
  display: grid;
  place-items: center;
  color: var(--accent-color);
  border: 1px solid currentColor;
  border-radius: 50%;
  font-weight: 700;
  font-size: var(--font-size-sm);
  min-width: 24px;
  height: 24px;
}
.sense-row__choice { margin: 0; }
.sense-row--highlight {
  border-radius: var(--radius-md);
  box-shadow: inset 3px 0 var(--accent-color);
  background: var(--accent-subtle-color);
}
.sense-row .sense-row__binding {
  margin-bottom: var(--space-2);
  max-width: 100%;
  min-height: 32px;
  height: auto;
  padding: 4px 10px;
  white-space: normal;
}
.sense-row__definition { line-height: 1.65; }
.sense-row__gloss { font-weight: 700; font-size: var(--font-size-lg); }
.sense-row__note { color: var(--text-secondary-color); font-size: var(--font-size-sm); }
.sense-row--single :deep(.sense-examples__item) { border-inline-start-color: var(--accent-color); }
</style>
