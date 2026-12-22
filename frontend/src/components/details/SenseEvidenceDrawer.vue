<template>
  <view
    v-if="hasClaims || canCorrect"
    class="proof"
  >
    <BaseButton
      v-if="hasClaims"
      class="proof__toggle"
      variant="ghost"
      size="small"
      :icon="open ? 'chevron-up' : 'chevron-down'"
      :text="summary"
      :aria-expanded="String(open)"
      @click="$emit('toggle', open ? null : sense.id)"
    />
    <view
      v-if="open || !hasClaims"
      class="proof__body"
    >
      <view
        v-for="section in sections"
        :key="section.label"
        :class="{ 'proof__differences': section.disputed }"
      >
        <text
          v-if="section.disputed"
          class="proof__heading"
        >
          用法差异
        </text>
        <view
          v-for="claim in section.rows"
          :key="claim.id"
          class="proof__claim"
        >
          <view class="proof__byline">
            {{ category(claim.source_type) }}
            <text v-if="claim.citation">
              · {{ claim.citation }}
            </text>
            <text v-if="claim.contributor_label">
              · {{ claim.contributor_label }}
            </text>
          </view>
          <view v-if="claim.original_writing">
            原写「{{ claim.original_writing }}」
          </view>
          <text v-if="claim.original_text">
            {{ claim.original_text }}
          </text>
        </view>
      </view>
      <SourceCitations
        v-if="legacy.length"
        :sources="legacy"
        :reader-sources="readerSources"
        :entry-id="entryId"
        @lookup="$emit('lookup')"
      />
      <BaseButton
        v-if="canCorrect"
        variant="ghost"
        size="small"
        icon="add"
        text="补充例句或出处"
        :aria-label="'为第 ' + sense.sense_number + ' 义补充例句或出处'"
        @click="$emit('correct', sense.id)"
      />
    </view>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import SourceCitations from '@/components/lexicon/SourceCitations.vue';

export default {
  components: { BaseButton, SourceCitations },
  props: {
    entryId: { type: Number, required: true },
    sense: { type: Object, required: true },
    sources: { type: Array, required: true },
    readerSources: { type: Object, required: true },
    canCorrect: Boolean,
    open: Boolean,
  },
  emits: ['lookup', 'correct', 'toggle'],
  computed: {
    supports() { return this.sense.evidence_summary?.supports || []; },
    disputes() { return this.sense.evidence_summary?.disputes || []; },
    sections() {
      return [
        { label: '出处', rows: this.supports },
        { label: '用法差异', rows: this.disputes, disputed: true },
      ].filter(({ rows }) => rows.length);
    },
    legacy() {
      // Reader records and evidence have different IDs. Never count the
      // same citation twice. The complete reader index remains available.
      return this.sections.length ? [] : this.sources.filter((row) => row?.source?.title);
    },
    hasClaims() { return Boolean(this.sections.length || this.legacy.length); },
    summary() {
      const count = this.supports.length || this.legacy.length;
      return [count && `${count} 处依据`, this.disputes.length && `${this.disputes.length} 条差异`]
        .filter(Boolean).join(' · ');
    },
  },
  methods: {
    category(type) {
      if (['book', 'article', 'archive'].includes(type)) return '文献';
      if (['oral', 'fieldwork', 'user_statement'].includes(type)) return '口述与采录';
      return '资料';
    },
  },
};
</script>

<style scoped>
.proof { margin-top: var(--space-2); }
.proof__toggle {
  border: 1px solid var(--gilt-color);
  color: var(--text-color);
  font-size: var(--font-size-sm);
}
.proof__body {
  border-inline-start: 2px solid var(--gilt-color);
  margin-top: var(--space-2);
  padding-inline-start: var(--space-3);
  line-height: 1.65;
}
.proof__claim { overflow-wrap: anywhere; margin-block: var(--space-2); white-space: pre-wrap; }
.proof__byline { color: var(--text-secondary-color); font-size: var(--font-size-sm); }
.proof__differences {
  padding: var(--space-2) var(--space-3);
  border: 1px dashed var(--gilt-color);
  border-radius: var(--radius-md);
}
.proof__heading { font-weight: 700; }
</style>
