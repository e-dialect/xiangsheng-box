<template>
  <view
    v-if="visible.length || busy || failed || !compact"
    class="shelf"
  >
    <view
      v-if="compact"
      class="shelf__header"
    >
      <text class="shelf__title">
        官方集盒
      </text>
      <view class="shelf__links">
        <view
          role="button"
          tabindex="0"
          class="shelf__link"
          @tap="custom"
          @keydown.enter.space.prevent="custom"
        >
          自定义集盒
        </view>
        <view
          role="button"
          tabindex="0"
          class="shelf__link"
          @tap="all"
          @keydown.enter.space.prevent="all"
        >
          全部 ›
        </view>
      </view>
    </view>
    <view
      v-if="visible.length"
      class="shelf__grid"
      :class="{ 'shelf__grid--compact': compact }"
    >
      <CollectionBoxCard
        v-for="(item, index) in visible"
        :key="item.id || item.preset"
        :index="index + 1"
        :box="item"
        :selected="chosen === (item.id || item.preset)"
        @open="show"
      />
    </view>
    <BaseLoading
      v-else-if="busy"
      text="正在打开集盒…"
    />
    <EmptyState
      v-else-if="failed"
      title="集盒暂时没有加载出来"
      action-text="重试"
      @action="load"
    />
    <EmptyState
      v-else-if="!compact"
      :title="filter ? '没有找到相关集盒' : '这个范围还没有官方集盒'"
    />
    <BaseButton
      v-if="!compact && more"
      size="small"
      variant="ghost"
      :loading="busy"
      text="查看更多集盒"
      @click="load(true)"
    />
  </view>
</template>

<script>
import BaseLoading from '@/components/BaseLoading.vue';
import BaseButton from '@/components/BaseButton.vue';
import EmptyState from '@/components/EmptyState.vue';
import { listLexiconTopics } from '@/services/lexicon';
import { heritage } from '@/services/heritage';
import { browsingCode, useDialectCapabilities } from '@/services/dialectCapabilities';
import { goCollectionDetail, goCollections } from '@/services/navigation';
import CollectionBoxCard from './CollectionBoxCard.vue';

export default {
  name: 'OfficialShelf',
  components: {
    BaseLoading, BaseButton, EmptyState, CollectionBoxCard,
  },
  props: {
    compact: Boolean,
    filter: { type: String, default: '' },
    dialect: { type: String, default: '' },
  },
  emits: ['kinship-topic'],
  setup(props) {
    return { caps: useDialectCapabilities(() => props.dialect || browsingCode.value) };
  },
  data() {
    return {
      busy: false,
      failed: false,
      topics: [],
      more: false,
      page: 0,
      generation: 0,
      chosen: null,
      phrases: [],
    };
  },
  computed: {
    scope() { return this.dialect || browsingCode.value; },
    phraseScope() { return this.caps.hasHeritage ? this.scope : ''; },
    visible() {
      const primary = this.topics.filter((item) => item.concept_count);
      const children = primary.flatMap((item) => item.children || []);
      const kin = [...primary, ...children].find((item) => item.presentation?.kind === 'kinship');
      const daily = this.caps.hasHeritage && (!this.busy || this.topics.length) ? {
        preset: 'daily-expressions',
        title: '日常短语',
        description: '每天学一句',
        preview_labels: this.phrases,
      } : null;
      const term = this.filter.trim().toLowerCase();
      const pool = term ? [...primary, ...children] : primary;
      const ordered = [primary[0], kin, ...pool.slice(1, 4), daily, ...pool];
      const seen = new Set();
      const rows = ordered.filter((row) => {
        const key = row?.id || row?.preset;
        if (!key || seen.has(key)) return false;
        seen.add(key);
        if (!term) return true;
        return [row.title, row.description, ...(row.preview_labels || [])]
          .some((item) => item?.toLowerCase().includes(term));
      });
      return this.compact ? rows.slice(0, 6) : rows;
    },
  },
  watch: {
    scope: { immediate: true, handler() { this.load(); } },
    visible: {
      immediate: true,
      handler(rows) {
        if (!this.compact) return;
        const topic = rows.find((row) => row.presentation?.kind === 'kinship');
        this.$emit('kinship-topic', { topic, scope: this.scope });
      },
    },
    phraseScope: {
      immediate: true,
      async handler(code) {
        this.phrases = [];
        if (!code) return;
        try {
          const rows = await heritage('expressions', { page: 1, page_size: 3 });
          if (code === this.phraseScope) {
            this.phrases = (rows?.results || []).map((row) => row.character)
              .filter(Boolean).slice(0, 3);
          }
        } catch { /* This shelf remains usable without a preview. */ }
      },
    },
  },
  beforeUnmount() { this.generation += 1; },
  methods: {
    async load(append = false) {
      const next = append === true ? this.page + 1 : 1;
      const ticket = this.generation + 1;
      this.generation = ticket;
      if (next === 1) { this.topics = []; this.more = false; this.chosen = null; }
      this.busy = true;
      this.failed = false;
      try {
        const response = await listLexiconTopics(next, {
          roots: 1, shelf: 1, dialect: this.scope, page_size: this.compact ? 6 : 60,
        });
        if (ticket !== this.generation) return;
        this.topics = [...this.topics, ...(response.results || [])];
        this.more = Boolean(response.next);
        this.page = next;
      } catch {
        if (ticket === this.generation) this.failed = true;
      } finally {
        if (ticket === this.generation) this.busy = false;
      }
    },
    all() { goCollections({ shelf: 'official', dialect: this.scope }); },
    custom() { goCollections({ shelf: 'custom' }); },
    show(item) {
      this.chosen = item.id || item.preset;
      const kin = item.presentation?.kind === 'kinship';
      goCollectionDetail({
        topic_id: item.id,
        preset: kin ? 'kinship' : item.preset,
        mode: kin ? 'calculator' : '',
        dialect: kin ? item.presentation.dialect : this.scope,
      });
    },
  },
};
</script>

<style scoped>
.shelf { display: grid; gap: 9px; min-width: 0; grid-template-columns: minmax(0, 1fr); }
.shelf__header, .shelf__links {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
}
.shelf__title {
  color: var(--text-color);
  font: 700 var(--font-size-xl)/1.4 'Songti SC', STSong, serif;
  letter-spacing: .05em;
}
.shelf__link {
  color: var(--accent-color);
  font-size: var(--font-size-sm);
  padding-block: 10px;
  cursor: pointer;
}
.shelf__grid {
  display: grid;
  gap: 16px 11px;
  grid-template-columns: repeat(auto-fit, minmax(min(153px, 100%), 1fr));
  padding-block-end: 5px;
}
.shelf__grid--compact { grid-template-columns: repeat(2, minmax(0, 1fr)); }
@media (max-width: 345px), (min-width: 768px) and (max-width: 832px) {
  .shelf__grid--compact { grid-template-columns: minmax(0,1fr); }
  .shelf__links { gap: 9px; }
}
</style>
