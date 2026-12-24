<template>
  <view
    class="case"
    :class="rootClasses"
    :title="box.title"
    @tap="$emit('open', box)"
  >
    <view class="case__tab">
      <text class="case__index">
        {{ String(index).padStart(2, '0') }}
      </text>
      <text v-if="caption && caption !== box.title">
        {{ caption }}
      </text>
    </view>
    <view class="case__front">
      <view class="case__head">
        <view
          class="case__line"
          role="button"
          tabindex="0"
          :aria-label="[box.title, caption, coverage].filter(Boolean).join('，')"
          @keydown.enter.space.stop.prevent="$emit('open', box)"
        >
          <view
            class="case__badge"
            aria-hidden="true"
          >
            <TIcon
              :name="visual.icon"
              size="18px"
              :aria-hidden="true"
            />
          </view>
          <text class="case__title">
            {{ box.title }}
          </text>
          <text
            aria-hidden="true"
            class="case__arrow"
          >
            ›
          </text>
        </view>
        <CulturalMediaFigure
          v-if="box.media?.url"
          class="case__media"
          :media="box.media"
          :restricted="box.is_public === false"
          variant="thumb"
        />
      </view>
      <view
        v-if="examples.length || summary"
        class="case__labels"
      >
        <text
          v-for="label in examples"
          :key="label"
          class="case__chip"
        >
          {{ label }}
        </text>
        <text
          v-if="!examples.length"
          class="case__summary"
        >
          {{ summary }}
        </text>
      </view>
      <RegionalSoundPreviews
        v-if="box.is_public !== false && box.preview_variants?.length"
        :variants="box.preview_variants"
      />
      <view
        v-if="coverage"
        class="case__progress"
      >
        <view
          class="case__track"
          aria-hidden="true"
        >
          <view
            v-for="slot in coverageSlots"
            :key="slot"
            class="case__slot"
            :class="{ 'case__slot--covered': slot <= coveredSlots }"
          />
        </view>
        <text>{{ coverage }}</text>
      </view>
    </view>
  </view>
</template>

<script>
import TIcon from '@tdesign/uniapp/icon/icon.vue';
import CulturalMediaFigure from '@/components/lexicon/CulturalMediaFigure.vue';
import RegionalSoundPreviews from '@/components/lexicon/RegionalSoundPreviews.vue';
import { resolveTopicVisual } from './topicVisuals';

export default {
  name: 'CollectionBoxCard',
  components: { CulturalMediaFigure, RegionalSoundPreviews, TIcon },
  props: {
    box: { type: Object, required: true },
    index: { type: Number, default: 1 },
    selected: { type: Boolean, default: false },
  },
  emits: ['open'],
  computed: {
    kinship() { return this.box.presentation?.kind === 'kinship'; },
    visual() { return resolveTopicVisual(this.box); },
    rootClasses() {
      return [
        {
          'case--kin': this.kinship,
          'case--selected': this.selected,
          'case--themed': this.visual.themed && Boolean(this.visual.tone),
        },
        this.visual.themed && this.visual.tone ? `case--tone-${this.visual.tone}` : '',
      ];
    },
    caption() {
      if (this.box.is_public === false) return '私有';
      if (this.kinship) return '亲戚计算器';
      if (this.box.preset === 'daily-expressions') return '';
      if (this.box.concept_count) return `${this.box.concept_count} 个概念`;
      return this.box.is_public === true ? '公开' : '';
    },
    examples() {
      const labels = this.box.preview_labels?.length
        ? this.box.preview_labels : this.box.children?.map((child) => child.title);
      return (labels || []).filter(Boolean).slice(0, 3);
    },
    summary() { return this.box.description !== this.box.title ? this.box.description : ''; },
    coverage() {
      const { recorded_concept_count: count, concept_count: total } = this.box;
      if (!Number.isSafeInteger(count) || !Number.isSafeInteger(total)
        || total <= 0 || count < 0 || count > total) return '';
      return `有录音 ${count}/${total}`;
    },
    coverageSlots() { return Math.min(this.box.concept_count, 8); },
    coveredSlots() {
      const { recorded_concept_count: count, concept_count: total } = this.box;
      if (count === total) return this.coverageSlots;
      if (count === 0) return 0;
      return Math.min(this.coverageSlots - 1, Math.max(1, Math.round(
        (this.coverageSlots * count) / total,
      )));
    },
  },
};
</script>

<style lang="scss" scoped>
$topic-tones: (sky, earth, flora, fauna, kin, food, craft, time);

.case {
  --case-tone-ink: var(--text-secondary-color);
  --case-tone-bg: var(--surface-subtle-color);
  position: relative;
  min-width: 0;
  height: 100%;
  display: flex;
  flex-direction: column;
  cursor: pointer;
  outline-offset: 3px;
}
@each $tone in $topic-tones {
  .case--tone-#{$tone} {
    --case-tone-ink: var(--topic-tone-#{$tone}-ink);
    --case-tone-bg: var(--topic-tone-#{$tone}-bg);
  }
}
.case__tab {
  position: relative; display: inline-flex; align-items: center; gap: 7px; align-self: start;
  padding: 5px 9px 4px 11px; margin: 0 0 -1px; background: var(--surface-subtle-color);
  font-size: var(--font-size-xs); line-height: 1.3; color: var(--text-secondary-color);
  border: 1px solid var(--border-color); border-bottom: 0; border-radius: 9px 5px 0 0;
}
.case__tab::after {
  content: ''; position: absolute; right: -8px; top: -1px; bottom: 0; width: 15px;
  background: inherit; border-top-right-radius: 6px; transform: skewX(22deg);
  border: 1px solid var(--border-color); border-width: 1px 1px 0 0;
}
.case__index { font-variant-numeric: tabular-nums; opacity: .76; font-size: .89em; }
.case__front {
  display: flex; flex-direction: column; flex: 1; min-width: 0; gap: 9px;
  padding: 11px 13px 12px; background: var(--surface-color); border: 1px solid var(--border-color);
  border-radius: 0 12px 12px 12px; box-shadow: 0 3px 0 var(--border-color);
}
.case__head {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 8px;
  min-width: 0;
}
.case__line, .case__progress {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}
.case__line { flex: 1; min-width: 0; }
.case__media { flex: none; }
.case__badge {
  flex: 0 0 auto;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 28px;
  height: 28px;
  border-radius: var(--radius-sm);
  background: var(--case-tone-bg);
  color: var(--case-tone-ink);
}
.case__title {
  flex: 1;
  min-width: 0;
  font: 700 calc(var(--font-size-lg) * 1.08)/1.3 'Songti SC', STSong, serif;
  color: var(--text-color);
  overflow-wrap: anywhere;
}
.case__arrow { color: var(--accent-color); font-size: 1.3em; line-height: 1; }
.case__labels { display: flex; flex-wrap: wrap; gap: 4px; }
.case__labels, .case__progress {
  color: var(--muted-color);
  font-size: var(--font-size-xs);
  line-height: 1.55;
}
.case__chip {
  padding: 1px 5px;
  color: var(--text-secondary-color);
  background: var(--surface-subtle-color);
  border-radius: 4px;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.case__summary {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.case__progress { margin-top: auto; font-variant-numeric: tabular-nums; white-space: nowrap; }
.case__track {
  display: flex;
  flex: 1;
  min-width: 0;
  gap: 3px;
}
.case__slot {
  flex: 1;
  max-width: 12px;
  height: 6px;
  border-radius: 2px;
  background: var(--border-color);
}
.case__slot--covered { background: var(--gilt-color); }
.case--themed .case__tab {
  background: var(--case-tone-bg);
  color: var(--case-tone-ink);
}
.case--themed .case__front {
  box-shadow: inset 0 2px 0 var(--case-tone-bg), 0 3px 0 var(--border-color);
}
.case--themed .case__slot--covered { background: var(--case-tone-ink); }
.case--kin .case__tab { background: var(--accent-color); color: var(--on-accent-color); }
.case:active .case__front, .case:focus-visible .case__front, .case--selected .case__front {
  border-color: var(--accent-color);
  background: var(--accent-subtle-color);
}
.case__line:focus-visible { outline: 2px solid var(--accent-color); outline-offset: 3px; }
@media (hover: hover) { .case:hover .case__front { border-color: var(--accent-color); } }
</style>
