<template>
  <view
    class="ruby-word"
    :class="{ 'ruby-word--compact': compact }"
    role="group"
    :aria-label="accessibleReading"
  >
    <text
      v-if="!layout.aligned && spelling"
      class="headword__syllable headword__unaligned"
    >
      {{ spelling }}
    </text>
    <view
      v-if="showPairs"
      class="headword__pairs"
    >
      <view
        v-for="(unit, index) in layout.units"
        :key="index"
        class="headword__pair"
        :class="{ 'headword__pair--punct': unit.isPunct }"
      >
        <text
          v-if="layout.aligned"
          class="headword__syllable"
        >
          {{ unit.syllable === '□' ? '—' : unit.syllable }}
        </text>
        <text class="headword__writing">
          {{ unit.char }}
        </text>
        <ReadingStratumBadge
          v-if="unit.index >= 0 && (unit.stratumMark || inferred)"
          :stratum="unit.stratumMark"
          :inferred="inferred"
        />
      </view>
    </view>
    <template v-else>
      <text
        v-if="writing && !hideUnalignedWriting"
        class="headword__writing"
      >
        {{ writing }}
      </text>
      <ReadingStratumBadge
        v-if="inferred"
        inferred
      />
    </template>
  </view>
</template>

<script>
import { alignRuby } from '@/utils/rubyAligner';
import ReadingStratumBadge from './ReadingStratumBadge.vue';

export default {
  name: 'RubyWordBlock',
  components: { ReadingStratumBadge },
  props: {
    writing: { type: String, required: true },
    spelling: { type: String, default: '' },
    marks: { type: Array, default: () => [] },
    compact: Boolean,
    inferred: Boolean,
    unaligned: Boolean,
    hideUnalignedWriting: Boolean,
  },
  computed: {
    layout() { return alignRuby(this.writing, this.spelling, this.marks, this.unaligned); },
    showPairs() {
      return this.layout.aligned || this.layout.units.some((unit) => (
        unit.stratumMark || (this.inferred && unit.index >= 0)
      ));
    },
    accessibleReading() {
      const register = this.layout.units.filter((unit) => unit.stratumMark)
        .map((unit) => [unit.char, unit.stratumMark, '读'].join(''));
      return [this.writing, this.spelling, ...register, this.inferred ? '推读' : ''].filter(Boolean).join(' ');
    },
  },
};
</script>

<style scoped>
.ruby-word {
  min-width: 0;
  max-width: 100%;
  overflow-wrap: anywhere;
}
.headword__pairs {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  gap: 0.35rem 0.65rem;
}
.headword__pair {
  display: inline-grid;
  flex: none;
  max-width: 100%;
  justify-items: center;
  align-content: start;
  text-align: center;
  row-gap: 0.05em;
}
.headword__pair--punct:not(:first-child) { margin-inline-start: -0.48rem; }
.headword__pair--punct:not(:last-child) { margin-inline-end: -0.38rem; }
.headword__writing {
  min-width: 0;
  color: var(--ruby-text-color, var(--text-color));
  font-family: 'Box Rare Han', 'Songti SC', STSong, SimSun, serif;
  --ruby-base-size: max(clamp(1.35rem, 2.1vw, 1.75rem), calc(var(--font-size-xl) * 1.2));
  font-size: var(--ruby-writing-size, var(--ruby-base-size));
  font-weight: 800;
  line-height: 1.25;
}
.ruby-word--compact .headword__writing { font-size: max(1.2rem, var(--font-size-xl)); }
.headword__syllable {
  min-width: 0;
  min-height: 1.2em;
  font-size: var(--ruby-syllable-size, var(--font-size-xs, 0.78rem));
  font-family: var(--font-mono, ui-monospace, monospace);
  font-weight: 550;
  line-height: 1.2;
  color: var(--ruby-muted-color, var(--muted-color));
  font-variant-numeric: tabular-nums;
}
.headword__unaligned { display: block; margin-bottom: 0.12em; }
</style>
