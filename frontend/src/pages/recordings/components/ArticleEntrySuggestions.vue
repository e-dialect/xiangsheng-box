<template>
  <view
    v-if="term"
    class="article-suggestions"
  >
    <text>选择公开词条插入有声词卡</text>
    <BaseButton
      v-for="row in rows"
      :key="row.id"
      variant="ghost"
      size="small"
      :text="[row.display_writing, dialectLabel(row.usage_dialect)].filter(Boolean).join(' · ')"
      @click="insert(row)"
    />
    <text
      v-if="message"
      aria-live="polite"
    >
      {{ message }}
    </text>
  </view>
</template>
<script>
import BaseButton from '@/components/BaseButton.vue';
import rawRequest from '@/utils/rawRequest';
import { dialectLabel } from '@/services/entryRecording';
import { validEntryId } from '@/services/articleReferences';

// Only a trailing hashtag typed by the author is sent to the station's search.
const suffix = /#([^\s#[\]]{1,40})$/u;
export default {
  components: { BaseButton },
  props: { content: { type: String, required: true } },
  emits: ['insert'],
  data: () => ({
    rows: [], timer: null, generation: 0, message: '',
  }),
  computed: { term() { return suffix.exec(this.content)?.[1] || ''; } },
  watch: {
    term: {
      immediate: true,
      handler(term) {
        this.generation += 1;
        const request = this.generation;
        clearTimeout(this.timer);
        this.rows = [];
        this.message = '';
        if (!term) return;
        this.timer = setTimeout(async () => {
          try {
            const data = await rawRequest.get('/heritage/article-words/', {
              search: term, mode: 'literal', status: 'reviewed', page_size: 5,
            }, { auth: false, loading: false });
            if (request !== this.generation) return;
            this.rows = (data.results || []).filter((row) => validEntryId(row.id)
              && row.status === 'reviewed' && /^[^\s#[\]]{1,40}$/u.test(row.display_writing || ''));
            if (!this.rows.length) this.message = '未找到匹配的公开词条';
          } catch {
            if (request === this.generation) this.message = '暂时无法读取候选词条';
          }
        }, 250);
      },
    },
  },
  beforeUnmount() { clearTimeout(this.timer); this.generation += 1; },
  methods: {
    dialectLabel,
    insert(row) {
      const text = this.content.replace(suffix, () => `#${row.display_writing}[entry:${row.id}]`);
      if (text.length <= 50000) this.$emit('insert', text);
      else this.message = '正文长度已达到上限';
    },
  },
};
</script>
<style scoped>
.article-suggestions { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-2); }
</style>
