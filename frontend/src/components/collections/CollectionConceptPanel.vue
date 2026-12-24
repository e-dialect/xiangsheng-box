<template>
  <view class="concept-reader">
    <view
      v-if="navigable"
      class="concept-reader__title"
    >
      {{ concept.label }}
    </view>
    <CulturalMediaFigure
      v-if="concept?.media?.url"
      :media="concept.media"
      variant="inline"
    />
    <BaseLoading
      v-if="!state || state.loading"
      text="正在查找词条…"
    />
    <EmptyState
      v-else-if="state.error"
      title="词条暂时无法读取"
      action-text="重试"
      @action="$emit('retry')"
    />
    <EmptyState
      v-else-if="!sounds.length"
      title="暂无可展示的词条读音"
    />
    <CompactReadings
      v-else
      ref="player"
      :sounds="sounds"
      :tabbed="navigable"
      show-targets
      @target="reading = $event"
    />
    <BaseButton
      v-if="state?.next || (navigable && reading?.id)"
      size="small"
      variant="ghost"
      text="查看全部说法"
      @click="openConcept(concept.id, concept.code)"
    />
    <CollectionReaderNav
      v-if="navigable"
      :multiple="multiple"
      :can-record="Boolean(reading?.id)"
      :open-label="reading?.id ? '打开词条' : '打开概念'"
      previous-label="上一个概念"
      next-label="下一个概念"
      @turn="$emit('turn', $event)"
      @record="$emit('record', reading.id)"
      @open="openCurrent"
    />
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import CompactReadings from '@/components/lexicon/CompactReadings.vue';
import CulturalMediaFigure from '@/components/lexicon/CulturalMediaFigure.vue';
import { openConcept } from '@/services/lexicon';
import { openPage, ROUTES } from '@/services/navigation';
import CollectionReaderNav from './CollectionReaderNav.vue';

export default {
  components: {
    BaseButton, BaseLoading, EmptyState, CompactReadings, CulturalMediaFigure, CollectionReaderNav,
  },
  props: {
    concept: { type: Object, required: true },
    state: { type: Object, default: null },
    sounds: { type: Array, default: () => [] },
    navigable: Boolean,
    multiple: Boolean,
  },
  emits: ['turn', 'record', 'retry'],
  data: () => ({ reading: null }),
  methods: {
    openConcept,
    stopPlayback() { this.$refs.player?.stopPlayback?.(); },
    openCurrent() {
      if (!this.reading?.id) {
        openConcept(this.concept.id, this.concept.code);
        return;
      }
      openPage(ROUTES.entryDetail, {
        id: this.reading.id, ...(this.reading.reading ? { reading: this.reading.reading } : {}),
      });
    },
  },
};
</script>
<style scoped>
.concept-reader {
  min-width: 0;
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}
.concept-reader__title {
  color: var(--text-color);
  font: 700 var(--font-size-lg)/1.45 'Box Rare Han', 'Songti SC', STSong, serif;
  overflow-wrap: anywhere;
}
.concept-reader :deep(.reader-nav) { margin-top: auto; }
</style>
