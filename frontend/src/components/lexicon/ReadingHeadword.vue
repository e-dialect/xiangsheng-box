<template>
  <view
    class="headword"
    :class="{ 'headword--compact': compact }"
  >
    <RubyWordBlock
      :writing="writing"
      :spelling="spelling.text"
      :marks="marks"
      :compact="compact"
      :inferred="inferred"
      :semantic-loan="verifiedLoan"
    />
    <text
      v-if="alternative?.fallback"
      class="headword__fallback"
    >
      默认
    </text>
    <view
      v-if="!hideAttribution && (region || showNote || more)"
      class="headword__attribution"
    >
      <text v-if="region">
        {{ region }}
      </text>
      <text v-if="usePlan && variant && pending">
        本调待核
      </text>
      <text v-if="!inferred && variant?.plan_note?.startsWith('跨书异注')">
        两书注音有异
      </text>
      <text v-if="more">
        另有 {{ more }} 种读音
      </text>
    </view>
    <view
      v-if="sources"
      class="headword__source"
    >
      {{ sources }}
    </view>
  </view>
</template>

<script>
import { semanticLoan } from '@/utils/orthography';
import { alternateSpelling } from '@/services/puxianSpelling';
import { readingMarks } from '@/utils/wordRegister';
import { displaySchemeSpelling } from '@/utils/pronunciationAlignment';
import { alignRuby, rubyCharacters } from '@/utils/rubyAligner';
import { bookSourceLine } from '@/utils/lexiconPresentation';
import { readingPlace } from '@/utils/readingContext';
import { primaryAccent } from '@/utils/readingPreference';
import RubyWordBlock from './RubyWordBlock.vue';

export default {
  components: { RubyWordBlock },
  props: {
    contextDialect: { type: Object, default: null },
    writing: { type: String, required: true },
    entry: { type: Object, required: true },
    variant: { type: Object, default: null },
    projection: { type: Object, default: null },
    stratum: { type: String, default: '' },
    stratumConflict: Boolean,
    compact: Boolean,
    inAccentSection: Boolean,
    hideSource: Boolean,
    hideAttribution: Boolean,
  },
  computed: {
    inferred() { return Boolean(this.projection?.inferred && this.projection.spelling); },
    verifiedLoan() { return semanticLoan(this.entry, this.writing); },
    marks() {
      const {
        writing, variant, stratum, stratumConflict, characters,
      } = this;
      return readingMarks(writing, variant, stratum, stratumConflict, characters);
    },
    showNote() {
      return !this.inferred && this.variant && ((this.usePlan && this.pending)
        || this.variant.plan_note?.startsWith('跨书异注'));
    },
    region() {
      if (this.inAccentSection) return '';
      const local = this.contextDialect || primaryAccent() || this.entry.usage_dialect;
      if (this.inferred) {
        return readingPlace(this.projection.dialect, this.projection.region, local);
      }
      const point = this.variant?.dialect || this.variant?.region || this.entry.usage_dialect;
      return readingPlace(point, '', local);
    },
    characters() { return rubyCharacters(this.writing); },
    usePlan() { return this.entry.planView !== false; },
    alternative() {
      return this.inferred ? null : alternateSpelling(this.writing, this.variant);
    },
    spelling() {
      if (this.inferred) return { text: this.projection.spelling, complete: true };
      if (this.alternative?.text) return { ...this.alternative, complete: true };
      if (!this.usePlan) {
        const v = this.variant || {};
        return { text: v.base_romanization || v.romanization || v.surface_romanization || '' };
      }
      return displaySchemeSpelling(this.variant?.plan_romanization);
    },
    pending() {
      return !this.spelling.complete || (this.characters.length
        && !alignRuby(this.writing, this.spelling.text).aligned);
    },
    sources() { return this.inferred || this.hideSource ? '' : bookSourceLine(this.entry.book_sources); },
    more() {
      if (this.projection) return 0;
      const keys = new Set((this.entry.pronunciation_variants || []).map(
        (row) => [row.dialect?.id, row.plan_romanization, row.ipa].join('|'),
      ));
      return keys.size > 1 ? keys.size - 1 : 0;
    },
  },
};
</script>

<style scoped>
.headword__fallback { font-size: var(--font-size-xs); color: var(--text-secondary-color); }
.headword {
  min-width: 0;
  max-width: 100%;
  overflow-wrap: anywhere;
}
.headword__attribution,
.headword__source {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
  line-height: 1.55;
}
.headword__attribution {
  margin-top: 9px;
  display: flex;
  flex-wrap: wrap;
  gap: 2px 12px;
}
.headword__source { margin-top: 3px; }
.headword--compact .headword__attribution { margin-top: 5px; }
.headword--compact .headword__source { font-size: var(--font-size-xs); }
</style>
