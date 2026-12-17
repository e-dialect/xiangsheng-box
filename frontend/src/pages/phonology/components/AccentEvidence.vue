<template>
  <view
    v-if="survey"
    class="evidence"
  >
    <view class="heading">
      <view class="heading-copy">
        <text class="title">
          {{ title }}
        </text>
        <text
          v-if="paired.length === 1"
          class="caption"
        >
          {{ metricLabel }}相同 {{ paired[0].count }} / {{ paired[0].common }} 条
        </text>
        <text
          v-else-if="!paired.length && !open"
          class="caption"
        >
          只比较两地都实测过的字音
        </text>
      </view>
      <BaseButton
        :text="open ? '收起' : paired.length ? '看对照' : '看一看'"
        variant="ghost"
        size="small"
        :aria-expanded="open ? 'true' : 'false'"
        @click="open = !open"
      />
    </view>
    <view
      v-if="open"
      class="expanded"
    >
      <view
        v-if="anchors.length"
        class="tabs"
        role="group"
        aria-label="按哪种方式比较"
      >
        <BaseButton
          v-for="option in metrics"
          :key="option.id"
          block
          size="small"
          :text="option.text"
          :variant="metric === option.id ? 'primary' : 'ghost'"
          :aria-pressed="metric === option.id ? 'true' : 'false'"
          @click="metric = option.id"
        />
      </view>
      <view
        v-for="row in paired"
        :key="row.key"
        class="pair"
      >
        <text class="sample">
          {{ row.anchor.sample }} 和 {{ row.other.sample }}
        </text>
        <view
          class="track"
          aria-hidden="true"
        >
          <view
            class="bar"
            :style="{ width: row.percent }"
          />
        </view>
        <text class="caption">
          {{ row.percent }} · {{ row.common }} 条中有 {{ row.count }} 条{{ metricLabel }}相同
        </text>
      </view>
      <text
        v-if="!paired.length"
        class="caption"
      >
        {{ missing }}暂缺这份表里的对应采点，无法计算这两处的比例。
      </text>
      <view
        v-if="example"
        class="pair exercise"
      >
        <text class="title">
          “{{ example.first }}”和“{{ example.second }}”在这里同音吗？
        </text>
        <text class="caption">
          {{ example.samples[0].label }} · 按字表里的这组读音判断
        </text>
        <view
          v-if="guess === ''"
          class="tabs"
        >
          <BaseButton
            size="small"
            text="同音"
            @click="guess = 'same'"
          />
          <BaseButton
            size="small"
            text="不同音"
            @click="guess = 'different'"
          />
        </view>
        <template v-else>
          <text
            role="status"
            class="sample"
          >
            {{ (guess === 'same') === example.samples[0].same ? '和这份记录一致' : '这份记录有些不同' }}
          </text>
          <view
            v-for="site in example.samples"
            :key="site.key"
            class="row"
          >
            <text class="caption">
              {{ site.label }}
            </text>
            <text class="answer">
              {{ site.same ? '同音' : '不同音' }}
            </text>
          </view>
          <view class="tabs">
            <BaseButton
              v-if="examples.length > 1"
              size="small"
              text="换一组"
              @click="nextExample"
            />
            <BaseButton
              size="small"
              variant="ghost"
              text="查这两个字"
              @click="lookUp"
            />
          </view>
        </template>
      </view>
      <template v-if="anchors.length">
        <text class="title">
          还可以和哪里比？
        </text>
        <view
          v-if="anchors.length > 1"
          class="sides"
          role="group"
          aria-label="从哪个口音出发"
        >
          <BaseButton
            v-for="point in anchors"
            :key="point.code"
            size="small"
            :text="point.label"
            :variant="anchor.code === point.code ? 'primary' : 'ghost'"
            :aria-pressed="point.code === anchor.code ? 'true' : 'false'"
            @click="picked = point.code"
          />
        </view>
        <view
          v-for="group in groups"
          :key="group.site.key"
          class="nearby"
        >
          <text class="sample">
            从{{ group.site.sample }}看
          </text>
          <text
            v-for="row in group.sameTown"
            :key="row.key"
            class="caption"
          >
            同镇的{{ row.other.sample }} · {{ row.percent }}（{{ row.count }}/{{ row.common }}）
          </text>
          <view
            v-for="row in group.neighbors"
            :key="row.key"
            class="row"
          >
            <view class="summary">
              <view class="summary-line">
                <text>{{ displayPoint(row.other.code) || row.other.name }}</text>
                <text class="percent">
                  {{ row.percent }}
                </text>
              </view>
              <text class="caption">
                {{ row.other.sample }} · {{ row.count }}/{{ row.common }}
              </text>
            </view>
            <BaseButton
              :text="isCurrent(row) ? '对照中' : '对比'"
              size="small"
              :disabled="isCurrent(row)"
              :aria-label="'和' + row.other.sample + '对比'"
              variant="ghost"
              @click="compare(row)"
            />
          </view>
        </view>
      </template>
      <BaseButton
        v-else
        text="换一对有实测资料的口音"
        size="small"
        variant="ghost"
        @click="openExample"
      />
      <text class="caption">
        {{ survey.source }}。只统计两个采点都有记录的同一读项，声调按调类比较。采点、样本数和记音方法都会影响比例，无法据此判断能否听懂。
      </text>
    </view>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import { openPage, ROUTES } from '@/services/navigation';
import { accentByCode } from '@/services/accentCatalog';
import { readingLocation } from '@/utils/dialectTree';
import { accentPointLabel, pointName } from '../services/accentExperience';
import {
  observedSurvey, pairMeasurements, nearestMeasurements, readingExamples,
} from '../services/observedPronunciations';

const metrics = [
  { id: 'identical', text: '声韵和调类' },
  { id: 'segmental', text: '只看声韵' },
];

export default {
  components: { BaseButton },
  props: {
    catalog: { type: Object, required: true },
    left: { type: String, required: true },
    right: { type: String, required: true },
  },
  emits: ['compare'],
  data: () => ({
    open: false, picked: '', metric: 'identical', metrics, exampleIndex: 0, guess: '',
  }),
  computed: {
    survey() { return observedSurvey(this.catalog); },
    metricLabel() { return this.metric === 'identical' ? '声韵和调类' : '声韵'; },
    paired() { return pairMeasurements(this.survey, this.left, this.right, this.metric); },
    examples() { return readingExamples(this.paired); },
    example() { return this.examples[this.exampleIndex]; },
    sides() {
      return [this.left, this.right].map((code) => {
        const point = accentByCode(this.catalog, code);
        const fallback = readingLocation({ qualified_code: code });
        return {
          code,
          name: pointName(point) || fallback,
          label: accentPointLabel(point) || fallback,
          groups: nearestMeasurements(this.survey, code, this.metric),
        };
      });
    },
    anchors() { return this.sides.filter((point) => point.groups.length); },
    missing() {
      return this.sides.filter((point) => !point.groups.length).map((point) => point.name).join('和');
    },
    anchor() { return this.anchors.find(({ code }) => code === this.picked) || this.anchors[0]; },
    groups() { return this.anchor?.groups || []; },
    title() {
      if (this.paired.length === 1) return `实测字音 · ${this.paired[0].percent} 相同`;
      if (this.paired.length) return `实测字音 · ${this.paired.length} 组采点`;
      return this.anchor ? `哪里和${this.anchor.name}读得像？` : '探索其他实测口音';
    },
  },
  watch: {
    left: 'clearExample',
    right: 'clearExample',
    catalog: 'clearExample',
  },
  methods: {
    displayPoint(code) { return accentPointLabel(accentByCode(this.catalog, code)); },
    clearExample() {
      this.exampleIndex = 0;
      this.guess = '';
    },
    nextExample() {
      if (!this.examples.length) return;
      this.exampleIndex = (this.exampleIndex + 1) % this.examples.length;
      this.guess = '';
    },
    lookUp() {
      if (this.example) openPage(ROUTES.characterReadings, { text: this.example.text });
    },
    isCurrent(row) {
      return row.other.code === this.left || row.other.code === this.right;
    },
    compare(row) {
      if (this.isCurrent(row)) return;
      this.$emit('compare', { left: row.anchor.code, right: row.other.code });
    },
    openExample() {
      const sample = this.survey.pairs.find(({ a, b }) => a.code !== b.code);
      if (sample) this.$emit('compare', { left: sample.a.code, right: sample.b.code });
    },
  },
};
</script>

<style scoped>
.evidence, .expanded, .pair, .summary, .nearby, .heading-copy {
  display: grid;
  min-width: 0;
  gap: var(--space-2);
}
.evidence { border-top: 1px solid var(--border-color); padding-top: var(--space-3); }
.heading, .row, .summary-line, .sides {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  min-width: 0;
}
.heading-copy, .summary { gap: 5rpx; flex: 1; }
.tabs { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: var(--space-2); }
.sides, .summary-line { flex-wrap: wrap; }
.title { font-weight: 700; font-size: 29rpx; line-height: 1.45; }
.expanded { font-size: 27rpx; line-height: 1.5; overflow-wrap: anywhere; gap: var(--space-3); }
.pair, .nearby {
  background: var(--surface-subtle-color);
  border-radius: var(--radius-md);
  padding: var(--space-3);
}
.sample { font-weight: 650; }
.answer { flex-shrink: 0; font-weight: 650; }
.track { height: 8rpx; border-radius: 999rpx; overflow: hidden; background: var(--border-color); }
.bar { height: 100%; background-color: var(--accent-color); }
.percent { color: var(--accent-color); font-variant-numeric: tabular-nums; font-weight: 700; }
.caption { color: var(--muted-color); font-size: 24rpx; line-height: 1.55; }
.row { border-top: 1px solid var(--border-color); padding-top: var(--space-2); }
</style>
