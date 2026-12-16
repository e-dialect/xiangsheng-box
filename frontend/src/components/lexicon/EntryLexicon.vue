<template>
  <view
    v-if="showPanel"
    class="entry-lexicon"
    data-detail-section="lexicon"
  >
    <view v-if="visibleConcepts.length || relations.length">
      <view class="entry-lexicon__heading">
        方言说法与概念
      </view>
      <view
        v-if="visibleConcepts.length"
        class="entry-lexicon__concepts"
      >
        <BaseButton
          v-for="item in visibleConcepts"
          :key="`${item.concept.id}-${item.sense_number}-${item.relation_type}`"
          size="small"
          variant="ghost"
          :text="`义 ${item.sense_number} · ${item.concept.label}`"
          @click="openConcept(item.concept.id, item.concept.code)"
        />
      </view>
      <view
        v-for="item in relations"
        :key="item.id"
        class="entry-lexicon__relation"
      >
        <view class="entry-lexicon__detail">
          义 {{ item.source_sense_number }} · {{ item.label }}
          <text v-if="item.region && item.direction === 'outgoing'">
            · {{ dialectName(item.region) }}
          </text>
        </view>
        <BaseButton
          variant="ghost"
          size="small"
          :text="`${item.expression.writing} · 义 ${item.expression.sense_number}`"
          @click="openEntry(item.expression.entry_id)"
        />
        <text>{{ item.expression.gloss }}</text>
        <SourceCitations
          v-if="showSources"
          :sources="item.sources"
          :reader-sources="readerSources"
          :entry-id="entryId"
          @lookup="$emit('lookup', $event)"
        />
      </view>
      <BaseButton
        v-if="next"
        size="small"
        variant="ghost"
        :text="error ? '重试加载' : '加载更多说法'"
        :loading="busy"
        @click="load(page + 1)"
      />
    </view>
    <RecommendationCards :recommendations="recommendations" />
    <SourceCitations
      v-if="showSources"
      :sources="visibleSources"
      :reader-sources="readerSources"
      :entry-id="entryId"
      @lookup="$emit('lookup', $event)"
    />
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import { goEntryDetail } from '@/services/navigation';
import { getEntryRelations, openConcept } from '@/services/lexicon';
import { readingLocation } from '@/utils/dialectTree';
import RecommendationCards from './RecommendationCards.vue';
import SourceCitations from './SourceCitations.vue';

export default {
  components: { BaseButton, RecommendationCards, SourceCitations },
  props: {
    entryId: { type: [Number, String], required: true },
    readerSources: { type: Object, default: () => ({}) },
    shownSenses: { type: Array, default: () => [] },
    heroConcept: { type: Object, default: null },
    heroSenseNumber: { type: [Number, String], default: null },
    showSources: { type: Boolean, default: true },
    shownSourceIds: { type: Array, default: () => [] },
  },
  emits: ['lookup'],
  data() {
    return {
      concepts: [],
      relations: [],
      recommendations: [],
      sources: [],
      page: 0,
      next: false,
      busy: false,
      error: false,
      requestId: 0,
    };
  },
  computed: {
    visibleConcepts() {
      return this.concepts.filter((item) => {
        const matches = (link) => link && String(link.id) === String(item.concept.id)
          && link.relation_type === item.relation_type;
        if (String(this.heroSenseNumber) === String(item.sense_number)
          && matches(this.heroConcept)) return false;
        return !this.shownSenses.some((sense) => (
          String(sense.sense_number) === String(item.sense_number)
          && sense.concepts?.some(matches)
        ));
      });
    },
    visibleSources() {
      const seen = new Set(this.sources.map((source) => source.id));
      const extra = Object.values(this.readerSources).filter((source) => !seen.has(source.id));
      return [...this.sources, ...extra].filter((source) => (
        !this.shownSourceIds.includes(source.id)
      ));
    },
    showPanel() {
      return Boolean(
        this.visibleConcepts.length || this.relations.length
        || this.recommendations.length || (this.showSources && this.visibleSources.length),
      );
    },
  },
  mounted() {
    this.load(1);
  },
  beforeUnmount() {
    this.requestId += 1;
  },
  methods: {
    dialectName: readingLocation,
    openConcept,
    openEntry: goEntryDetail,
    async load(page) {
      if (this.busy) return;
      this.requestId += 1;
      const { requestId } = this;
      this.busy = true;
      this.error = false;
      try {
        const result = await getEntryRelations(this.entryId, page);
        if (this.requestId !== requestId) return;
        this.concepts = result.concepts || [];
        this.relations = [...(page === 1 ? [] : this.relations), ...(result.results || [])];
        this.recommendations = result.recommendations || [];
        this.sources = result.sources || [];
        this.page = page;
        this.next = Boolean(result.next);
      } catch {
        if (this.requestId === requestId) this.error = true;
      } finally {
        if (this.requestId === requestId) this.busy = false;
      }
    },
  },
};
</script>

<style scoped>
.entry-lexicon {
  display: grid;
  gap: 20rpx;
  padding: 28rpx;
  border-radius: var(--radius-lg);
  border: 1rpx solid var(--border-color);
  background: var(--surface-color);
}
.entry-lexicon__heading {
  margin-bottom: 15rpx;
  font-size: var(--font-size-lg);
  font-weight: 800;
}
.entry-lexicon__concepts {
  display: flex;
  flex-wrap: wrap;
  gap: 12rpx;
}
.entry-lexicon__relation {
  display: grid;
  justify-items: start;
  gap: 10rpx;
  margin-top: 16rpx;
  padding: 16rpx;
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
}
.entry-lexicon__detail {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}
</style>
