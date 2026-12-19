<template>
  <view
    class="headword"
    :class="{ 'headword--compact': compact }"
  >
    <view
      v-if="syllables.length || marks.length || inferred"
      class="headword__pairs"
      :class="{ 'headword__pairs--aligned-row': keepAlignedRow }"
      role="group"
      :aria-label="accessibleReading"
    >
      <text
        v-if="!syllables.length && !usePlan && spelling.text"
        class="headword__syllable headword__unaligned"
      >
        {{ spelling.text }}
      </text>
      <view
        v-for="(character, index) in characters"
        :key="index"
        class="headword__pair"
      >
        <text
          v-if="syllables.length"
          class="headword__syllable"
        >
          {{ syllables[index] === '□' ? '—' : syllables[index] }}
        </text>
        <text class="headword__writing">
          {{ character }}
        </text>
        <ReadingStratumBadge
          v-if="marks[index] || inferred"
          :inferred="inferred"
          class="headword__register"
          :stratum="marks[index]"
        />
      </view>
    </view>
    <view v-else>
      <view
        v-if="(!characters.length || !usePlan) && spelling.text"
        class="headword__syllable"
      >
        {{ spelling.text }}
      </view>
      <text class="headword__writing">
        {{ writing }}
      </text>
    </view>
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
import { alternateSpelling } from '@/services/puxianSpelling';
import { readingMarks } from '@/utils/wordRegister';
import { hanCharacters, schemeSpelling } from '@/utils/pronunciationAlignment';
import { bookSourceLine } from '@/utils/lexiconPresentation';
import { readingPlace } from '@/utils/readingContext';
import { primaryAccent } from '@/utils/readingPreference';
import ReadingStratumBadge from './ReadingStratumBadge.vue';

export default {
  components: { ReadingStratumBadge },
  props: {
    contextDialect: { type: Object, default: null },
    writing: { type: String, required: true },
    entry: { type: Object, required: true },
    variant: { type: Object, default: null },
    projection: { type: Object, default: null },
    stratum: { type: String, default: '' },
    stratumConflict: Boolean,
    compact: Boolean,
    keepAlignedRow: Boolean,
    inAccentSection: Boolean,
    hideSource: Boolean,
    hideAttribution: Boolean,
  },
  computed: {
    inferred() { return Boolean(this.projection?.inferred && this.projection.spelling); },
    marks() {
      return readingMarks(this.writing, this.variant, this.stratum, this.stratumConflict);
    },
    accessibleReading() {
      const register = this.marks.map((value, index) => (
        value ? [this.characters[index], value, '读'].join('') : ''
      )).filter(Boolean);
      return [this.writing, this.spelling.text, ...register, this.inferred ? '推读' : ''].filter(Boolean).join(' ');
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
    characters() { return hanCharacters(this.writing); },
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
      return schemeSpelling(this.variant?.plan_romanization);
    },
    syllables() {
      const syllables = this.spelling.text ? this.spelling.text.split(' ') : [];
      return this.characters.length === syllables.length ? syllables : [];
    },
    pending() {
      return !this.spelling.complete || (this.characters.length && !this.syllables.length);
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
.headword__unaligned { flex-basis: 100%; }
.headword {
  min-width: 0;
  max-width: 100%;
  overflow-wrap: anywhere;
}
.headword__pairs {
  display: flex;
  flex-wrap: wrap;
  gap: 10px 14px;
}
.headword__pair {
  display: grid;
  justify-items: center;
  min-width: 1.8em;
  align-content: start;
  gap: 1px;
}
.headword__pairs--aligned-row {
  flex-wrap: nowrap;
  align-items: flex-start;
}
.headword__pairs--aligned-row .headword__pair {
  min-width: 0;
}
.headword__pairs--aligned-row .headword__syllable {
  min-width: 0;
  text-align: center;
}
.headword__writing {
  color: var(--text-color);
  font-family: 'Box Rare Han', 'Songti SC', STSong, SimSun, serif;
  font-size: 36px;
  font-weight: 800;
  line-height: 1.3;
}
.headword__syllable {
  font-size: 19px;
  font-weight: 650;
  line-height: 1.4;
  color: var(--accent-color);
  font-variant-numeric: tabular-nums;
}
.headword__attribution,
.headword__source {
  color: var(--text-secondary-color);
  font-size: 13px;
  line-height: 1.55;
}
.headword__attribution {
  margin-top: 9px;
  display: flex;
  flex-wrap: wrap;
  gap: 2px 12px;
}
.headword__source { margin-top: 3px; }
.headword--compact .headword__pairs { gap: 8px 10px; }
.headword--compact .headword__writing { font-size: 26px; line-height: 1.23; }
.headword--compact .headword__syllable { font-size: 14px; }
.headword--compact .headword__attribution { margin-top: 5px; }
.headword--compact .headword__source { font-size: 12px; }
</style>
