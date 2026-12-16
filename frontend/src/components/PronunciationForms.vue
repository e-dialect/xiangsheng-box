<template>
  <view class="pronunciation-forms">
    <view
      v-for="block in layout.blocks"
      :key="block.id"
      class="pronunciation-forms__block"
    >
      <PronunciationAlignment
        v-if="block.rows"
        :characters="layout.characters"
        :rows="block.rows"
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
      v-if="layout.pending && (foldEvidence || !planNote.includes('本调待核'))"
      class="pronunciation-forms__label"
    >
      本调待核
    </text>
    <text
      v-else-if="!layout.blocks.length && !layout.pending"
      class="pronunciation-forms__label"
    >
      读音标注待补充
    </text>
    <text
      v-if="planNote && !foldEvidence"
      class="pronunciation-forms__note"
    >
      {{ planNote }}
    </text>
    <text
      v-if="readingType"
      class="pronunciation-forms__label"
    >
      {{ readingType }}
    </text>
    <text
      v-if="note && !layout.citationPresentation"
      class="pronunciation-forms__note"
    >
      {{ note }}
    </text>
    <view
      v-if="hasEvidence"
      class="pronunciation-forms__source"
    >
      <BaseButton
        :text="sourceButton"
        :aria-expanded="showSource ? 'true' : 'false'"
        size="small"
        variant="ghost"
        @click="showSource = !showSource"
      />
      <view
        v-if="showSource"
        class="pronunciation-forms__source-text"
      >
        <text
          v-if="foldEvidence && planNote"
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
          v-for="row in layout.sources"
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
          v-if="note && layout.citationPresentation"
          class="pronunciation-forms__note"
        >
          {{ note }}
        </text>
      </view>
    </view>
  </view>
</template>

<script>
import { productProfile } from '@/services/productProfile';
import { pronunciationLayout, readingText } from '@/utils/pronunciationAlignment';
import BaseButton from './BaseButton.vue';
import PronunciationAlignment from './PronunciationAlignment.vue';

export default {
  components: { BaseButton, PronunciationAlignment },
  props: {
    variant: { type: Object, required: true },
    writing: { type: String, default: '' },
    outsideStation: { type: Boolean, default: false },
    foldEvidence: Boolean,
  },
  data() { return { showSource: false }; },
  computed: {
    layout() {
      const writing = this.writing || this.variant.entry?.display_writing;
      // A cross-region comparison retains the other region's script.
      if (this.outsideStation) {
        return pronunciationLayout(writing, { ...this.variant, plan_romanization: '', plan_version: '' });
      }
      return pronunciationLayout(writing, this.variant, productProfile.key === 'pxm');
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
    registerEvidence() { return readingText(this.variant.reading_type_evidence); },
    hasEvidence() {
      return this.layout.sources.length || (this.note && this.layout.citationPresentation)
        || this.registerEvidence || (this.foldEvidence && this.planNote);
    },
    sourceButton() {
      const detail = this.registerEvidence || (this.foldEvidence && this.planNote)
        ? '读音依据' : '原书标音';
      return `${this.showSource ? '收起' : '查看'}${detail}`;
    },
    readingType() {
      const labels = {
        literary: '文读', colloquial: '白读', both: '文白同读', other: '其他读法',
      };
      if (Object.prototype.hasOwnProperty.call(labels, this.variant.reading_type)) {
        return labels[this.variant.reading_type];
      }
      const label = readingText(this.variant.reading_label) || readingText(this.variant.kind);
      const readingType = readingText(this.variant.reading_type);
      return label || (/[\u3400-\u9fff]/u.test(readingType) ? readingType : '');
    },
  },
  watch: {
    variant() { this.showSource = false; },
  },
};
</script>

<style scoped>
.pronunciation-forms { display: grid; gap: 8px; min-width: 0; overflow-wrap: anywhere; }
.pronunciation-forms__block { min-width: 0; }
.pronunciation-forms__item { display: grid; gap: 4px; min-width: 0; }
.pronunciation-forms__row-heading { display: flex; gap: 4px; }
.pronunciation-forms__label { color: var(--text-secondary-color); font-size: var(--font-size-sm); }
.pronunciation-forms__value { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
.pronunciation-forms__note { line-height: 1.6; font-size: var(--font-size-sm); }
.pronunciation-forms__source { min-width: 0; }
.pronunciation-forms__source :deep(.base-button) { margin: 0; }
.pronunciation-forms__source-text {
  display: grid;
  gap: var(--space-2);
  margin-top: var(--space-2);
  padding-inline-start: var(--space-2);
  border-inline-start: 2rpx solid var(--border-color);
}
</style>
