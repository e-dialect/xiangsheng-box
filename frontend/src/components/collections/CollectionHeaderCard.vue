<template>
  <view
    class="box-cover-card"
    :class="rootClasses"
  >
    <view class="box-cover-card__tab">
      {{ official ? '官方集盒' : '自定义集盒' }}
    </view>
    <view class="box-cover-card__sheet">
      <view class="box-cover-card__head">
        <view class="box-cover-card__identity">
          <view
            class="box-cover-card__badge"
            aria-hidden="true"
          >
            <TIcon
              :name="visual.icon"
              size="20px"
              :aria-hidden="true"
            />
          </view>
          <text class="box-cover-card__name">
            {{ title }}
          </text>
          <CollectionPublicationTag
            v-if="restricted"
            label="私有"
          />
        </view>
        <view
          v-if="$slots.actions"
          class="box-cover-card__actions"
        >
          <slot name="actions" />
        </view>
      </view>
      <CulturalMediaFigure
        v-if="media?.url"
        :media="media"
        :restricted="restricted"
        variant="banner"
      />
      <text
        v-if="description"
        class="box-cover-card__description"
      >
        {{ description }}
      </text>
      <view
        v-if="summary || hasCoverage"
        class="box-cover-card__summary"
      >
        <text v-if="summary">
          {{ summary }}
        </text>
        <view
          v-if="hasCoverage"
          class="box-cover-card__coverage"
        >
          <view
            class="box-cover-card__track"
            aria-hidden="true"
          >
            <view
              class="box-cover-card__fill"
              :style="{ width: progress }"
            />
          </view>
          <text>有录音 {{ recorded }}/{{ total }}</text>
        </view>
      </view>
      <slot />
    </view>
  </view>
</template>

<script>
import TIcon from '@tdesign/uniapp/icon/icon.vue';
import CulturalMediaFigure from '@/components/lexicon/CulturalMediaFigure.vue';
import CollectionPublicationTag from './CollectionPublicationTag.vue';
import { resolveTopicVisual } from './topicVisuals';

export default {
  components: { CollectionPublicationTag, CulturalMediaFigure, TIcon },
  props: {
    title: { type: String, required: true },
    description: { type: String, default: '' },
    summary: { type: String, default: '' },
    media: { type: Object, default: null },
    slug: { type: String, default: '' },
    preset: { type: String, default: '' },
    presentation: { type: Object, default: null },
    official: Boolean,
    restricted: Boolean,
    recorded: { type: Number, default: null },
    total: { type: Number, default: null },
  },
  computed: {
    visual() {
      return resolveTopicVisual({
        slug: this.slug,
        preset: this.preset,
        title: this.title,
        presentation: this.presentation,
        ...(this.official ? {} : { is_public: !this.restricted }),
      });
    },
    rootClasses() {
      return this.visual.themed && this.visual.tone
        ? ['box-cover-card--themed', `box-cover-card--tone-${this.visual.tone}`]
        : '';
    },
    hasCoverage() {
      return this.total > 0 && Number.isInteger(this.recorded)
        && this.recorded >= 0 && this.recorded <= this.total;
    },
    progress() { return this.hasCoverage ? `${(this.recorded / this.total) * 100}%` : '0%'; },
  },
};
</script>
<style lang="scss" scoped>
$topic-tones: (sky, earth, flora, fauna, kin, food, craft, time);

.box-cover-card {
  --cover-tone-ink: var(--accent-color);
  --cover-tone-bg: var(--accent-subtle-color);
  display: flex;
  flex-direction: column;
  min-width: 0;
  overflow-wrap: anywhere;
}
@each $tone in $topic-tones {
  .box-cover-card--tone-#{$tone} {
    --cover-tone-ink: var(--topic-tone-#{$tone}-ink);
    --cover-tone-bg: var(--topic-tone-#{$tone}-bg);
  }
}
.box-cover-card--themed .box-cover-card__tab {
  background: var(--cover-tone-bg);
  color: var(--cover-tone-ink);
}
.box-cover-card--themed .box-cover-card__sheet {
  box-shadow: inset 0 3px 0 var(--cover-tone-ink), 0 2px 0 var(--border-color);
}
.box-cover-card--themed .box-cover-card__track {
  background: var(--cover-tone-bg);
}
.box-cover-card--themed .box-cover-card__fill {
  background: var(--cover-tone-ink);
}
.box-cover-card__badge {
  flex: 0 0 auto;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 34px;
  height: 34px;
  border-radius: var(--radius-md);
  background: var(--cover-tone-bg);
  color: var(--cover-tone-ink);
}
.box-cover-card__tab {
  align-self: flex-start;
  position: relative;
  margin-bottom: -1px;
  padding: 5px 12px;
  border: 1px solid var(--border-color);
  border-bottom: 0;
  border-radius: 10px 6px 0 0;
  background: var(--accent-subtle-color);
  color: var(--accent-color);
  font-size: var(--font-size-xs);
  font-weight: 600;
}
.box-cover-card__tab::after {
  content: '';
  position: absolute;
  inset: -1px -8px 0 auto;
  width: 14px;
  border: 1px solid var(--border-color);
  border-width: 1px 1px 0 0;
  background: inherit;
  border-radius: 0 6px 0 0;
  transform: skewX(22deg);
}
.box-cover-card__sheet {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-2);
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--border-color);
  border-radius: 0 var(--radius-lg) var(--radius-lg) var(--radius-lg);
  background: var(--surface-color);
  box-shadow: 0 2px 0 var(--border-color);
}
.box-cover-card__head,
.box-cover-card__identity,
.box-cover-card__actions,
.box-cover-card__summary,
.box-cover-card__coverage {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  min-width: 0;
  gap: var(--space-2);
}
.box-cover-card__identity { flex: 1 0 min(100%, 9em); }
.box-cover-card__name {
  color: var(--text-color);
  font: 700 var(--font-size-xl)/1.4 'Box Rare Han', 'Songti SC', STSong, serif;
}
.box-cover-card__actions { margin-inline-start: auto; gap: 4px; }
.box-cover-card__description { font-size: var(--font-size-base); line-height: 1.6; }
.box-cover-card__summary {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
  font-variant-numeric: tabular-nums;
}
.box-cover-card__coverage { flex: 1 1 11rem; }
.box-cover-card__track {
  flex: 1;
  min-width: 3rem;
  max-width: 14rem;
  height: 6px;
  background: var(--accent-subtle-color);
  border-radius: 4px;
}
.box-cover-card__fill { height: 100%; background: var(--accent-color); border-radius: inherit; }
</style>
