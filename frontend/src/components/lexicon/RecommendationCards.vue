<template>
  <view
    v-if="groups.length"
    class="recommendations"
  >
    <view
      class="recommendations__title"
      role="heading"
      aria-level="2"
    >
      接着查这些词
    </view>
    <view
      v-for="group in groups"
      :key="group.kind"
      class="recommendation-section"
      :data-recommendation-kind="group.kind"
    >
      <view class="recommendation-section__title">
        {{ group.title }}
        <text v-if="group.topic">
          · {{ group.topic }}
        </text>
      </view>
      <view
        class="recommendation-suggestions"
      >
        <BaseButton
          v-for="item in group.items"
          :key="item.id"
          class="recommendation-suggestion__word"
          size="small"
          shape="rectangle"
          variant="ghost"
          :aria-label="`查看${item.concept.label}的各地说法`"
          @click="open(item.concept.id, item.concept.code)"
        >
          <view class="recommendation-suggestion__label">
            <text>{{ item.concept.label }}</text>
            <text
              v-if="relationHint(item, group.kind)"
              class="recommendation-suggestion__topic"
            >
              {{ relationHint(item, group.kind) }}
            </text>
            <text
              v-if="item.topic_title && !group.topic"
              class="recommendation-suggestion__topic"
            >
              {{ item.topic_title }}
            </text>
          </view>
        </BaseButton>
      </view>
    </view>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import { openConcept } from '@/services/lexicon';

const categoryTitles = {
  linked: '相关说法',
  similar: '意思相近或相关',
  topic: '同一主题',
};

export default {
  components: { BaseButton },
  props: {
    recommendations: { type: Array, default: () => [] },
  },
  computed: {
    groups() {
      const categories = { linked: [], similar: [], topic: [] };
      this.recommendations.forEach((item) => {
        if (!item?.concept?.label) return;
        const kind = item.kind === 'similar' || item.kind === 'topic' ? item.kind : 'linked';
        categories[kind].push(item);
      });
      return Object.entries(categories)
        .filter(([, items]) => items.length)
        .map(([kind, items]) => {
          const shared = kind === 'topic' && items.every((item) => (
            item.topic_title && item.topic_title === items[0].topic_title
          ));
          return {
            kind, title: categoryTitles[kind], items, topic: shared ? items[0].topic_title : '',
          };
        });
    },
  },
  methods: {
    open: openConcept,
    relationHint(item, kind) {
      if (kind === 'topic' || (kind === 'similar' && !item.reason)) return '';
      if (['相关概念', '语义关联', '语义相近', '相关说法', '相关', '同一主题'].includes(item.label)) return '';
      return item.label || '';
    },
  },
};
</script>

<style scoped>
.recommendations,
.recommendation-section {
  display: grid;
  gap: var(--space-2);
}
.recommendations__title {
  font-size: var(--font-size-lg);
  font-weight: 800;
}
.recommendation-section__title {
  font-size: var(--font-size-sm);
  color: var(--text-secondary-color);
  font-weight: 700;
}
.recommendation-suggestions {
  display: flex;
  align-items: stretch;
  flex-wrap: wrap;
  gap: 8px;
}
.recommendation-suggestion__word {
  max-width: 100%;
  min-height: 44px;
  height: auto;
  margin: 0;
  padding: 7px 13px;
  border-color: var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-color);
  color: var(--accent-color);
  font-size: 16px;
  font-weight: 650;
  line-height: 1.5;
  white-space: normal;
}
.recommendation-suggestion__label {
  display: grid;
  gap: 2px;
  min-width: 0;
  text-align: start;
  overflow-wrap: anywhere;
}
.recommendation-suggestion__topic {
  font-size: 13px;
  font-weight: 400;
  color: var(--text-secondary-color);
}
</style>
