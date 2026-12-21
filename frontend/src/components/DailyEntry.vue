<template>
  <view
    class="daily-entry"
    :class="{ 'daily-entry--ready': entry && !loading && !failed }"
    aria-live="polite"
    @click.self="openCurrent"
  >
    <text
      class="daily-entry__heading"
      @click="openCurrent"
    >
      每日一词
    </text>
    <BaseLoading
      v-if="loading"
      text="正在找今天的词…"
    />
    <template v-else-if="entry">
      <CompactReadings
        ref="readings"
        :entry="entry"
        :title="title"
        @open="openEntry"
      />
    </template>
    <EmptyState
      v-else
      :title="failed ? '每日一词暂时没有加载出来。' : '当前地区范围暂时没有可推荐的词条。'"
      :action-text="failed ? '重试每日一词' : ''"
      @action="loadEntry"
    />
  </view>
</template>

<script>
import CompactReadings from '@/components/lexicon/CompactReadings.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import { entryTitle } from '@/services/entryRecording';
import { getDailyEntry } from '@/services/entrySearchAssist';
import { goEntryDetail, openPage, ROUTES } from '@/services/navigation';

export default {
  components: { CompactReadings, BaseLoading, EmptyState },
  props: {
    dialectId: { type: [String, Number], default: '' },
    dialectScope: { type: String, default: 'exact' },
  },
  data: () => ({
    entry: null,
    failed: false,
    loading: true,
  }),
  computed: {
    title() { return this.entry ? entryTitle(this.entry) : ''; },
  },
  mounted() {
    this.loadEntry();
  },
  methods: {
    async loadEntry() {
      this.loading = true;
      this.failed = false;
      try {
        const entry = await getDailyEntry(this.dialectId, this.dialectScope);
        this.entry = entry?.id ? entry : null;
      } catch {
        this.failed = true;
      } finally {
        this.loading = false;
      }
    },
    openCurrent() {
      if (this.entry && !this.loading && !this.failed) {
        this.openEntry(this.entry, this.$refs.readings?.primaryReading);
      }
    },
    openEntry(entry, reading) {
      if (entry?.id !== this.entry?.id) return;
      if (reading) openPage(ROUTES.entryDetail, { id: entry.id, reading });
      else goEntryDetail(entry.id);
    },
  },
};
</script>

<style lang="scss" scoped>
.daily-entry {
  display: grid;
  gap: 8rpx;
  justify-items: start;
  padding: 22rpx 24rpx;
  border-radius: var(--radius-md);
  background: var(--surface-color);
  border: 1px solid var(--border-color);
  color: var(--text-color);
  overflow-wrap: anywhere;
}

.daily-entry--ready { cursor: pointer; }

.daily-entry :deep(.empty-state) {
  justify-self: stretch;
  padding: var(--space-3) 0;
}

.daily-entry__heading,
.daily-entry__summary {
  color: var(--text-secondary-color);
  font-size: 24rpx;
  line-height: 1.65;
}

.daily-entry__title {
  font-size: 34rpx;
  font-weight: 700;
}
</style>
