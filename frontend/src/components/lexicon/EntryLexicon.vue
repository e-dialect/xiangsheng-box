<template>
  <view
    v-if="showPanel || (active && entryLabel && !busy)"
    class="entry-lexicon"
    data-detail-section="lexicon"
  >
    <text v-if="!busy && !showPanel">
      {{ error ? '关联暂时无法加载' : '还没有关联的说法' }}
    </text>
    <DialectStarMap
      v-if="active && entryLabel"
      :key="entryId"
      expanded
      :label="entryLabel"
      :expressions="starExpressions"
      :concepts="concepts"
    />
    <view v-if="visibleConcepts.length || relations.length">
      <view class="entry-lexicon__heading">
        {{ relations.length ? '相关说法' : '相关概念' }}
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
          :text="sourceSenseLabel(item.sense_number) + item.concept.label"
          @click="openConcept(item.concept.id, item.concept.code)"
        />
      </view>
      <view
        v-for="item in groupedRelations"
        :key="item.key"
        class="entry-lexicon__relation"
      >
        <view class="entry-lexicon__detail">
          {{ sourceSenseLabel(item.source_sense_number) }}{{ item.description }}
        </view>
        <BaseButton
          variant="ghost"
          size="small"
          :text="item.targetLabel"
          @click="openEntry(item.expression)"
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
import DialectStarMap from '@/components/atlas/DialectStarMap.vue';
import BaseButton from '@/components/BaseButton.vue';
import { openPage, ROUTES } from '@/services/navigation';
import { getEntryRelations, openConcept } from '@/services/lexicon';
import { readingLocation } from '@/utils/dialectTree';
import RecommendationCards from './RecommendationCards.vue';
import SourceCitations from './SourceCitations.vue';

export default {
  components: {
    BaseButton, DialectStarMap, RecommendationCards, SourceCitations,
  },
  props: {
    entryLabel: { type: String, default: '' },
    active: { type: Boolean, default: true },
    entryId: { type: [Number, String], required: true },
    readerSources: { type: Object, default: () => ({}) },
    shownSenses: { type: Array, default: () => [] },
    senseCount: { type: Number, default: 0 },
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
    starExpressions() { return this.relations.map((item) => item.expression); },
    multipleSourceSenses() {
      return this.senseCount > 1 || this.concepts.some((item) => item.sense_number > 1)
        || this.relations.some((item) => item.source_sense_number > 1);
    },
    groupedRelations() {
      const groups = new Map();
      const targetSenses = new Map();
      this.relations.forEach((item) => {
        const target = item.expression;
        const sense = target.id ?? target.sense_number;
        const direction = ['regional', 'same_meaning', 'alternative'].includes(item.kind)
          ? '' : item.direction;
        const key = JSON.stringify([
          item.source_sense_number, item.kind || item.label, direction, target.entry_id, sense,
        ]);
        if (!targetSenses.has(target.entry_id)) targetSenses.set(target.entry_id, new Set());
        targetSenses.get(target.entry_id).add(sense);
        if (!groups.has(key)) {
          groups.set(key, {
            ...item, key, places: new Set(), evidence: new Map(),
          });
        }
        const group = groups.get(key);
        if (item.direction === 'outgoing' && item.region) {
          const place = readingLocation(item.region);
          if (place) group.places.add(place);
        }
        (item.sources || []).forEach((source) => {
          group.evidence.set(JSON.stringify([source.id, source.regional_note || '']), source);
        });
      });
      return Array.from(groups.values(), (group) => {
        const target = group.expression;
        const distinguish = target.sense_number > 1 || targetSenses.get(target.entry_id).size > 1;
        const places = [...group.places].join('、');
        let description = group.label;
        if (places) {
          description = group.kind === 'regional' ? `${places}的说法` : `${group.label} · ${places}`;
        }
        return {
          key: group.key,
          source_sense_number: group.source_sense_number,
          expression: target,
          targetLabel: distinguish ? `${target.writing} · 第 ${target.sense_number} 义` : target.writing,
          description,
          sources: [...group.evidence.values()],
        };
      });
    },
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
        (this.entryLabel && this.concepts.length) || this.visibleConcepts.length
        || this.relations.length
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
    sourceSenseLabel(number) {
      return this.multipleSourceSenses ? `第 ${number} 义 · ` : '';
    },
    openConcept,
    openEntry(target) {
      openPage(ROUTES.entryDetail, { id: target.entry_id, sense: target.id });
    },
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
