<template>
  <view
    v-if="matches.length || nextCursor"
    class="matches"
    aria-live="polite"
  >
    <text class="matches-title">
      词库里的相近写法
    </text>
    <view
      v-for="item in matches"
      :key="item.id"
      class="match"
    >
      <view
        class="match-info"
        role="link"
        tabindex="0"
        :aria-label="'查看词条 ' + item.writing"
        @tap="open(item)"
        @keydown.enter.space.prevent="open(item)"
      >
        <text class="match-title">
          {{ item.writing }}
        </text>
        <text class="match-caption">
          {{ caption(item) }}
        </text>
      </view>
      <BaseButton
        v-if="recording"
        text="补录"
        size="small"
        variant="ghost"
        :aria-label="'为' + item.writing + '补录'"
        @click="open(item, true)"
      />
    </view>
    <BaseButton
      v-if="extraCount"
      :text="expanded ? '收起' : '展开其余 ' + extraCount + ' 条'"
      variant="text"
      size="small"
      @click="expanded = !expanded"
    />
    <BaseButton
      v-if="nextCursor"
      text="继续查找同形词"
      variant="text"
      size="small"
      :loading="loadingMore"
      @click="loadMore"
    />
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import { browsingCode } from '@/services/browsingContext';
import { CAPABILITIES, isCapabilityEnabled } from '@/services/capabilities';
import rankEntryCandidates from '@/services/entryCandidates';
import { goEntryDetail, goRecord } from '@/services/navigation';
import { formatDialectLabel } from '@/utils/dialectDisplay';
import { request } from '@/utils/httpClient';

const PREVIEW_COUNT = 3;

export default {
  components: { BaseButton },
  props: {
    owner: { type: String, default: '' },
    writing: { type: String, required: true },
    body: { type: String, required: true },
  },
  data: () => ({
    rows: [], nextCursor: null, loadingMore: false, generation: 0, expanded: false,
  }),
  computed: {
    query() {
      const writing = this.writing.trim();
      return writing ? { writing, dialect: browsingCode.value } : null;
    },
    ranked() { return rankEntryCandidates(this.rows, this.body); },
    extraCount() { return Math.max(0, this.ranked.length - PREVIEW_COUNT); },
    matches() { return this.expanded ? this.ranked : this.ranked.slice(0, PREVIEW_COUNT); },
    recording() { return isCapabilityEnabled(CAPABILITIES.RECORDING); },
  },
  watch: {
    owner: { handler() { this.schedule(this.query); }, flush: 'sync' },
    query: { handler: 'schedule', immediate: true, flush: 'sync' },
  },
  beforeUnmount() {
    clearTimeout(this.timer);
    this.generation += 1;
  },
  methods: {
    schedule(query) {
      clearTimeout(this.timer);
      this.generation += 1;
      this.rows = [];
      this.expanded = false;
      this.nextCursor = null;
      this.loadingMore = false;
      if (!query) return;
      this.timer = setTimeout(() => this.fetchPage(query), 350);
    },
    loadMore() {
      if (!this.query || !this.nextCursor || this.loadingMore) return;
      this.expanded = true;
      this.loadingMore = true;
      this.fetchPage(this.query, this.nextCursor);
    },
    async fetchPage(query, cursor = null) {
      const { generation } = this;
      try {
        const response = await request('GET', '/entries/dedup-candidates/', {
          ...query,
          ...(cursor ? { after: cursor } : {}),
        }, {
          auth: false,
          visitor: false,
          silent: true,
          loading: false,
          redirectOnUnauthorized: false,
        });
        if (generation !== this.generation || !Array.isArray(response?.results)) return;
        this.rows = [...this.rows, ...response.results];
        this.nextCursor = response.next_cursor || null;
      } catch {
        // Submission must still work if optional lookup is unavailable.
      } finally {
        if (generation === this.generation) this.loadingMore = false;
      }
    },
    caption(item) {
      return [formatDialectLabel(item.dialect), item.concept, item.sound ? '读音相近' : '']
        .filter(Boolean).join(' · ');
    },
    open(item, record = false) {
      if (!this.matches.some((row) => row.id === item.id)) return;
      if (record && this.recording) {
        // Keep the original editor mounted, even in a split-view drawer.
        const id = item.dialect?.id;
        const dialectId = Number.isSafeInteger(id) && id > 0 ? id : 'choose';
        goRecord({ entry_id: item.id, dialect_id: dialectId }, { standalone: true });
      } else if (!record) goEntryDetail(item.id, { standalone: true });
    },
  },
};
</script>

<style scoped>
.matches {
  padding: var(--space-3);
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
}

.matches-title,
.match-caption {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}

.match {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding-top: var(--space-2);
}

.match-info {
  flex: 1;
  min-width: 0;
  cursor: pointer;
  overflow-wrap: anywhere;
}

.match-title {
  padding-right: var(--space-2);
  font-weight: 600;
  color: var(--accent-color);
}
</style>
