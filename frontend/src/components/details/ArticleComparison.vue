<template>
  <view class="article-comparison">
    <BaseButton
      v-if="!rows"
      text="查看词条对比"
      size="small"
      variant="ghost"
      :loading="loading"
      @click="load"
    />
    <template v-else>
      <view
        v-for="(row, index) in rows"
        :key="ids[index]"
        class="article-comparison__item"
      >
        <template v-if="row">
          <text>{{ dialectLabel(row.usage_dialect) }}</text>
          <ArticleWord
            :entry-id="ids[index]"
            :label="entryTitle(row)"
            :playable="!!articleClipCandidate(row) && !unavailable.includes(ids[index])"
            @unavailable="$emit('unavailable', $event)"
            @preview="$emit('preview', $event)"
          />
        </template>
        <text v-else>
          词条暂不可用
        </text>
      </view>
    </template>
  </view>
</template>
<script>
import BaseButton from '@/components/BaseButton.vue';
import { articleClipCandidate, publicArticleEntry } from '@/services/articleReferences';
import { dialectLabel, entryTitle } from '@/services/entryRecording';
import ArticleWord from './ArticleWord.vue';

export default {
  components: { BaseButton, ArticleWord },
  props: { ids: { type: Array, required: true }, unavailable: { type: Array, required: true } },
  emits: ['preview', 'unavailable'],
  data: () => ({ rows: null, loading: false }),
  methods: {
    articleClipCandidate,
    entryTitle,
    dialectLabel,
    async load() {
      if (this.loading) return;
      this.loading = true;
      this.rows = await Promise.all(this.ids.map((id) => publicArticleEntry(id).catch(() => null)));
      this.loading = false;
    },
  },
};
</script>
<style scoped>
.article-comparison { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.article-comparison__item { display: grid;
  padding: var(--space-2); border: 1px solid var(--border-color); }
</style>
