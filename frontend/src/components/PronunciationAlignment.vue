<template>
  <scroll-view
    scroll-x
    class="pronunciation-alignment"
    role="group"
    aria-label="字形与读音对照"
  >
    <view class="pronunciation-alignment__columns">
      <view class="pronunciation-alignment__column pronunciation-alignment__labels">
        <text
          v-for="row in topRows"
          :key="row.id"
          class="pronunciation-alignment__cell"
        >
          {{ row.shortLabel }}
        </text>
        <text class="pronunciation-alignment__heading">
          字形
        </text>
        <view
          v-if="marks.length"
          class="pronunciation-alignment__register"
          aria-hidden="true"
        />
        <text
          v-for="row in bottomRows"
          :key="row.id"
          class="pronunciation-alignment__cell"
        >
          {{ row.shortLabel }}
        </text>
      </view>
      <view
        v-for="(character, column) in characters"
        :key="column"
        class="pronunciation-alignment__column"
      >
        <view
          v-for="row in topRows"
          :key="row.id"
          class="pronunciation-alignment__cell pronunciation-alignment__reading"
          :aria-label="`${character} ${row.shortLabel} ${row.syllables[column]}`"
        >
          <text
            v-for="(part, index) in row.parts[column]"
            :key="index"
            :class="{ 'pronunciation-alignment__change': part.changed }"
          >
            {{ part.text }}
          </text>
        </view>
        <text class="pronunciation-alignment__heading pronunciation-alignment__han">
          {{ character }}
        </text>
        <view
          v-if="marks.length"
          class="pronunciation-alignment__register"
        >
          <ReadingStratumBadge
            v-if="marks[column]"
            :stratum="marks[column]"
          />
        </view>
        <view
          v-for="row in bottomRows"
          :key="row.id"
          class="pronunciation-alignment__cell pronunciation-alignment__reading"
          :aria-label="`${character} ${row.shortLabel} ${row.syllables[column]}`"
        >
          <text
            v-for="(part, index) in row.parts[column]"
            :key="index"
            :class="{ 'pronunciation-alignment__change': part.changed }"
          >
            {{ part.text }}
          </text>
        </view>
      </view>
    </view>
  </scroll-view>
</template>

<script>
import ReadingStratumBadge from '@/components/lexicon/ReadingStratumBadge.vue';

export default {
  components: { ReadingStratumBadge },
  props: {
    characters: { type: Array, required: true },
    rows: { type: Array, required: true },
    marks: { type: Array, default: () => [] },
  },
  computed: {
    topRows() {
      return this.rows.filter(({ id }) => id !== 'ipa');
    },
    bottomRows() {
      return this.rows.filter(({ id }) => id === 'ipa');
    },
  },
};
</script>

<style scoped>
.pronunciation-alignment {
  display: block;
  min-width: 0;
  width: 100%;
  max-width: 100%;
  color: var(--text-color);
  border-radius: var(--radius-sm);
  background: var(--surface-subtle-color);
}
.pronunciation-alignment__columns {
  box-sizing: border-box;
  display: inline-flex;
  min-width: 100%;
  gap: 4rpx;
  padding: 8rpx 14rpx;
  white-space: nowrap;
}
.pronunciation-alignment__column {
  display: grid;
  flex: 0 0 auto;
  text-align: center;
  min-width: 62rpx;
}
.pronunciation-alignment__labels {
  color: var(--text-secondary-color);
  text-align: start;
  margin-inline-end: 8rpx;
}
.pronunciation-alignment__heading,
.pronunciation-alignment__cell {
  min-height: 42rpx;
  line-height: 1.6;
  padding-inline: 5rpx;
  font-size: var(--font-size-sm);
}
.pronunciation-alignment__heading {
  min-height: 56rpx;
  line-height: 56rpx;
}
.pronunciation-alignment__han {
  font-size: var(--font-size-xl);
  font-weight: 700;
}
.pronunciation-alignment__reading {
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}
.pronunciation-alignment__register {
  min-height: 36rpx;
  margin-block-end: 5rpx;
}
.pronunciation-alignment__change {
  color: var(--accent-color);
  background: var(--accent-subtle-color);
  border-bottom: 2rpx solid currentColor;
  font-weight: 700;
}
</style>
