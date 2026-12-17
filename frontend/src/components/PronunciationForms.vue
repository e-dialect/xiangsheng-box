<template>
  <view class="pronunciation-forms">
    <view
      class="pronunciation-forms__reading"
      :class="{ 'pronunciation-forms__reading--interactive': hasEvidence }"
      :role="hasEvidence ? 'button' : undefined"
      :tabindex="hasEvidence ? 0 : undefined"
      :aria-expanded="hasEvidence ? String(showSource) : undefined"
      :aria-label="hasEvidence ? disclosureLabel : undefined"
      :title="hasEvidence ? sourceButton : undefined"
      @click="toggleSource"
      @keydown.enter.prevent="toggleSource"
      @keydown.space.prevent="toggleSource"
    >
      <PronunciationAlignment
        v-if="marks.length && !alignedBlock"
        :characters="layout.characters"
        :rows="[]"
        :marks="marks"
      />
      <view
        v-for="block in displayBlocks"
        :key="block.id"
        class="pronunciation-forms__block"
      >
        <PronunciationAlignment
          v-if="block.rows"
          :characters="layout.characters"
          :rows="block.rows"
          :marks="block === alignedBlock ? marks : []"
        />
        <view
          v-else
          class="pronunciation-forms__item"
        >
          <view class="pronunciation-forms__row-heading">
            <text
              v-if="block.id === 'surface' && rawComparison"
              class="pronunciation-forms__label"
              aria-label="变为"
            >
              →
            </text>
            <text class="pronunciation-forms__label">
              {{ block.form.label }}
            </text>
          </view>
          <text class="pronunciation-forms__value">
            {{ block.form.text }}
          </text>
        </view>
      </view>
      <text
        v-if="layout.pending"
        class="pronunciation-forms__label"
      >
        本调待核
      </text>
      <text
        v-else-if="!displayBlocks.length"
        class="pronunciation-forms__label"
      >
        读音标注待补充
      </text>
      <ReadingStratumBadge
        v-if="remainingStratum === 'sandhi' || remainingStratum === 'loan'"
        :stratum="remainingStratum"
      />
      <text
        v-else-if="remainingStratum === 'other'"
        class="pronunciation-forms__label"
      >
        其他读法
      </text>
      <text
        v-if="variant.status === 'disputed'"
        class="pronunciation-forms__label"
      >
        读音有分歧
      </text>
    </view>
    <view
      v-if="showSource && hasEvidence"
      class="pronunciation-forms__source-text"
    >
      <text
        v-if="planNote"
        class="pronunciation-forms__note"
      >
        {{ planNote }}
      </text>
      <text
        v-if="registerEvidence"
        class="pronunciation-forms__note"
      >
        {{ registerEvidence }}
      </text>
      <view
        v-for="row in displaySources"
        :key="row.id"
        class="pronunciation-forms__item"
      >
        <text class="pronunciation-forms__label">
          {{ row.label }}
        </text>
        <text class="pronunciation-forms__value">
          {{ row.text }}
        </text>
      </view>
      <text
        v-if="note"
        class="pronunciation-forms__note"
      >
        {{ note }}
      </text>
    </view>
  </view>
</template>

<script>
import ReadingStratumBadge from '@/components/lexicon/ReadingStratumBadge.vue';
import { alternateSpelling } from '@/services/puxianSpelling';
import { readingStratumOf } from '@/utils/entryPhoneticGrouper';
import {
  pronunciationLayout, pronunciationSummary, readingText,
} from '@/utils/pronunciationAlignment';
import wordRegister, { readingMarks } from '@/utils/wordRegister';
import PronunciationAlignment from './PronunciationAlignment.vue';

export default {
  components: {
    PronunciationAlignment, ReadingStratumBadge,
  },
  props: {
    variant: { type: Object, required: true },
    writing: { type: String, default: '' },
    outsideStation: { type: Boolean, default: false },
  },
  data() { return { showSource: false }; },
  computed: {
    displayWriting() { return this.writing || this.variant.entry?.display_writing || ''; },
    layout() {
      // A cross-region comparison retains the other region's script.
      if (this.outsideStation) {
        return pronunciationLayout(this.displayWriting, { ...this.variant, plan_romanization: '', plan_version: '' });
      }
      return pronunciationLayout(this.displayWriting, this.variant);
    },
    alternative() { return alternateSpelling(this.displayWriting, this.variant); },
    displayBlocks() {
      const { blocks } = this.layout;
      if (!this.alternative?.text) return blocks;
      const { label, syllables } = this.alternative;
      const alternate = {
        id: 'alternative',
        shortLabel: label,
        syllables,
        parts: syllables.map((text) => [{ text }]),
      };
      const alignedIpa = blocks.flatMap(({ rows }) => rows || []).filter(({ id }) => id === 'ipa');
      const unalignedIpa = blocks.filter(({ form }) => form?.id === 'ipa');
      return [{ id: alternate.id, rows: [alternate, ...alignedIpa] }, ...unalignedIpa];
    },
    displaySources() {
      const { blocks, sources } = this.layout;
      if (!this.alternative?.text) return sources;
      const original = blocks.flatMap(({ rows, form }) => rows || [form])
        .filter(({ id }) => id !== 'ipa');
      const seen = new Set();
      return [...sources, ...original].filter(({ text }) => {
        if (seen.has(text)) return false;
        seen.add(text);
        return true;
      });
    },
    alignedBlock() { return this.displayBlocks.find((block) => block.rows); },
    marks() {
      const marks = readingMarks(this.displayWriting, this.variant, this.readingStratum);
      return marks.length === this.layout.characters.length ? marks : [];
    },
    planNote() {
      const { plan_version: version, plan_romanization: scheme, plan_note: note } = this.variant;
      const filedPlan = readingText(version) || readingText(scheme);
      return filedPlan && !this.outsideStation ? readingText(note) : '';
    },
    rawComparison() {
      return this.layout.blocks.some(({ form }) => form?.id === 'base');
    },
    note() {
      const { initial, final, tone } = this.variant;
      const parts = [initial, final, tone].map((value) => (
        Number.isFinite(value) ? String(value) : readingText(value)
      )).filter(Boolean);
      return [readingText(this.variant.usage_note), parts.join(' / ')].filter(Boolean).join(' · ');
    },
    registerEvidence() {
      return [...new Set([
        readingText(this.variant.reading_type_evidence),
        readingText(wordRegister(this.displayWriting, this.variant)?.source),
      ].filter(Boolean))].join(' · ');
    },
    hasEvidence() {
      return Boolean(
        this.displaySources.length || this.note || this.registerEvidence || this.planNote,
      );
    },
    sourceButton() {
      return this.showSource ? '收起读音依据' : '查看读音依据';
    },
    disclosureLabel() {
      const pronunciation = this.alternative?.text
        || pronunciationSummary(this.displayWriting, this.variant);
      return [this.displayWriting, pronunciation, this.sourceButton]
        .filter(Boolean).join(' · ');
    },
    readingStratum() { return readingStratumOf(this.variant); },
    remainingStratum() {
      return ['literary', 'colloquial', 'both'].includes(this.readingStratum)
        ? '' : this.readingStratum;
    },
  },
  watch: {
    variant() { this.showSource = false; },
    writing() { this.showSource = false; },
  },
  methods: {
    toggleSource() {
      if (this.hasEvidence) this.showSource = !this.showSource;
    },
  },
};
</script>

<style scoped>
.pronunciation-forms { display: grid; gap: 8px; min-width: 0; overflow-wrap: anywhere; }
.pronunciation-forms__reading { display: grid; gap: 8px; min-width: 0; }
.pronunciation-forms__reading--interactive { cursor: pointer; border-radius: var(--radius-sm); }
.pronunciation-forms__reading--interactive:focus-visible { outline: 2px solid var(--accent-color); }
.pronunciation-forms__block { min-width: 0; }
.pronunciation-forms__item { display: grid; gap: 4px; min-width: 0; }
.pronunciation-forms__row-heading { display: flex; gap: 4px; }
.pronunciation-forms__label { color: var(--text-secondary-color); font-size: var(--font-size-sm); }
.pronunciation-forms__value { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
.pronunciation-forms__note { line-height: 1.6; font-size: var(--font-size-sm); }
.pronunciation-forms__source-text {
  display: grid;
  gap: var(--space-2);
  margin-top: var(--space-2);
  padding-inline-start: var(--space-2);
  border-inline-start: 2rpx solid var(--border-color);
}
</style>
