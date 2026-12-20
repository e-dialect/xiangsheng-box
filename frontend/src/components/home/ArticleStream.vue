<template>
  <view
    v-if="enabled"
    class="stream"
  >
    <view
      v-if="!limit"
      class="stream__search"
    >
      <BaseForm :data="filter">
        <BaseField
          v-model="filter.q"
          name="q"
          :maxlength="100"
          aria-role="searchbox"
          aria-label="搜标题或摘要"
          placeholder="标题或摘要"
          confirm-type="search"
          clearable
          @confirm="load()"
        />
      </BaseForm>
      <BaseButton
        icon="search"
        title="查询"
        aria-label="查询"
        size="small"
        :loading="busy"
        @click="load()"
      />
    </view>
    <BaseButton
      v-if="!limit && writable"
      text="写文章"
      size="small"
      variant="ghost"
      @click="write"
    />
    <view
      v-for="row in items"
      :key="row.id"
      role="link"
      tabindex="0"
      class="station-panel station-article"
      :aria-label="'阅读' + row.title + '，' + publicationLabel(row.published)"
      @tap="read(row.id)"
      @keydown.enter.space.stop.prevent="read(row.id)"
    >
      <text class="station-article__date">
        {{ publicationLabel(row.published) }}
      </text>
      <view class="station-article__heading">
        <text class="station-title">
          {{ row.title }}
        </text>
        <text aria-hidden="true">
          ›
        </text>
      </view>
      <text v-if="row.description">
        {{ row.description }}
      </text>
      <text
        v-if="row.author"
        class="station-note"
      >
        {{ row.author }}
      </text>
    </view>
    <BaseLoading
      v-if="busy && !items.length"
      text="正在读取…"
    />
    <EmptyState
      v-else-if="error"
      title="暂时无法读取"
      action-text="重试"
      @action="load(more)"
    />
    <EmptyState
      v-else-if="empty && !limit"
      title="暂时没有匹配的内容"
    />
    <BaseButton
      v-else-if="more"
      text="加载更多"
      :loading="busy"
      variant="ghost"
      @click="load(true)"
    />
  </view>
  <EmptyState
    v-else-if="!limit && (features.ready || features.failed)"
    title="乡土专栏暂不可用"
  />
</template>

<script>
import { computed } from 'vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseForm from '@/components/BaseForm.vue';
import BaseField from '@/components/BaseField.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import { useDialectCapabilities } from '@/services/dialectCapabilities';
import { observeStationActions, stationActionEnabled } from '@/services/capabilities';
import { articleCaptions, carryArticleTabs } from '@/services/articleTabs';
import { goRecord } from '@/services/navigation';
import { isH5Runtime, isWechatMiniProgram } from '@/services/platform';
import publicStream from './publicStream';

export default {
  components: {
    BaseButton, BaseForm, BaseField, BaseLoading, EmptyState,
  },
  props: { limit: { type: Number, default: 0 } },
  emits: ['open'],
  setup(props) {
    const features = useDialectCapabilities();
    const enabled = computed(() => features.hasArticleRead && stationActionEnabled('article_read'));
    const writable = computed(() => features.hasArticleWrite && stationActionEnabled('article_write')
      && (isH5Runtime() || isWechatMiniProgram()));
    return {
      features, enabled, writable, ...publicStream('articles', props, enabled),
    };
  },
  mounted() { this.stopObserving = observeStationActions(); },
  beforeUnmount() { this.stopObserving?.(); },
  methods: {
    read(id) {
      if (!this.limit) carryArticleTabs(id, articleCaptions(this.items));
      this.$emit('open', id);
    },
    write() { goRecord({ tab: 'write' }); },
    publicationLabel(published) {
      const parts = typeof published === 'string' && published.trim().match(
        /^(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2}(?::\d{2})?)(?:\.\d+)?(Z|[+-]\d{2}:\d{2})?)?$/u,
      );
      if (!parts) return '发布日期未记录';
      const [, day, clock, zone] = parts;
      const date = new Date(`${day}T00:00:00Z`);
      if (!Number.isFinite(date.getTime()) || date.toISOString().slice(0, 10) !== day) return '发布日期未记录';
      const instant = Date.parse(`${day}T${clock || '00:00'}${zone || '+08:00'}`);
      if (!Number.isFinite(instant)) return '发布日期未记录';
      const local = new Date(instant + 8 * 3600000).toISOString().slice(0, 10);
      return `${local} 发布`;
    },
  },
};
</script>
<style scoped>
@import './stream.css';
.station-article {
  display: grid;
  gap: var(--space-2);
  cursor: pointer;
}
.station-article__date {
  color: var(--accent-color);
  font-size: var(--font-size-sm);
  font-weight: 650;
  font-variant-numeric: tabular-nums;
}
.station-article__heading {
  display: flex;
  justify-content: space-between;
  align-items: baseline;
  gap: var(--space-3);
}
.station-article__heading > :last-child {
  color: var(--muted-color);
}
</style>
