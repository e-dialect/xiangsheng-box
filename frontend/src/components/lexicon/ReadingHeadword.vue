<template>
  <view
    class="headword"
    :class="{ 'headword--compact': compact }"
  >
    <view
      v-if="syllables.length"
      class="headword__pairs"
      :class="{ 'headword__pairs--aligned-row': keepAlignedRow }"
      role="group"
      :aria-label="writing + ' ' + spelling.text"
    >
      <view
        v-for="(character, index) in characters"
        :key="index"
        class="headword__pair"
      >
        <text class="headword__syllable">
          {{ syllables[index] === '□' ? '—' : syllables[index] }}
        </text>
        <text class="headword__writing">
          {{ character }}
        </text>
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
      <text v-else-if="usePlan && variant && !compact">
        乡音社拼音 · 本调
      </text>
      <text v-if="variant?.plan_note?.startsWith('跨书异注')">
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
import { hanCharacters, schemeSpelling } from '@/utils/pronunciationAlignment';
import { bookSourceLine } from '@/utils/lexiconPresentation';
import { readingLocation } from '@/utils/dialectTree';

export default {
  props: {
    writing: { type: String, required: true },
    entry: { type: Object, required: true },
    variant: { type: Object, default: null },
    compact: Boolean,
    keepAlignedRow: Boolean,
    inAccentSection: Boolean,
    hideSource: Boolean,
    hideAttribution: Boolean,
  },
  computed: {
    showNote() {
      return this.usePlan && this.variant && (this.pending || !this.compact
          || this.variant.plan_note?.startsWith('跨书异注'));
    },
    region() {
      if (this.inAccentSection) return '';
      return readingLocation(this.variant?.dialect || this.entry.usage_dialect);
    },
    characters() { return hanCharacters(this.writing); },
    usePlan() { return this.entry.planView !== false; },
    spelling() {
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
    sources() { return this.hideSource ? '' : bookSourceLine(this.entry.book_sources); },
    more() {
      const keys = new Set((this.entry.pronunciation_variants || []).map(
        (row) => [row.dialect?.id, row.plan_romanization, row.ipa].join('|'),
      ));
      return keys.size > 1 ? keys.size - 1 : 0;
    },
  },
};
</script>

<style scoped>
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
  gap: 1px;
}
.headword__pairs--aligned-row {
  flex-wrap: nowrap;
  align-items: end;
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
