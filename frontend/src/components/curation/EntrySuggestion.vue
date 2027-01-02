<template>
  <view class="entry-proposal">
    <view class="proposal-heading">
      <view class="proposal-name">
        <view class="proposal-kind">
          词条整理建议
        </view>
        <view class="word">
          {{ proposal.writing || '词形待补全' }}
        </view>
      </view>
      <BaseButton
        v-if="hasEntry"
        size="small"
        variant="ghost"
        text="查看词条"
        :disabled="busy"
        @click="$emit('open', proposal.entry_id)"
      />
    </view>
    <view class="reading">
      {{ region }} · {{ readings.join('、') || '读音未注明' }}
    </view>
    <view
      v-if="!reviewable"
      class="notice"
      role="status"
    >
      <view class="heading">
        待补全，暂不能审核
      </view>
      {{ proposal.incomplete_reason || '需补齐词条、原释义和具体整理方案后再审核。' }}
    </view>
    <view v-if="proposal.original_gloss">
      <view class="heading">
        原释义
      </view>
      <view class="original">
        {{ proposal.original_gloss }}
      </view>
    </view>
    <view
      v-if="senses.length"
      class="comparison"
    >
      <view class="heading">
        建议分义 · 拆成 {{ senses.length }} 个义项
      </view>
      <view
        v-for="(sense, index) in senses"
        :key="index"
        class="sense"
      >
        <text class="number">
          {{ index + 1 }}
        </text>
        <text>{{ sense }}</text>
      </view>
    </view>
    <view
      v-if="proposal.reason"
      class="detail"
    >
      <text class="heading">
        建议理由
      </text>{{ proposal.reason }}
    </view>
    <view
      v-if="examples.length"
      class="detail"
    >
      <view class="heading">
        相关用例
      </view>
      <view
        v-for="(example, index) in examples"
        :key="index"
      >
        {{ example }}
      </view>
    </view>
    <view
      v-if="sources.length"
      class="detail"
    >
      <text class="heading">
        依据
      </text>{{ sources.join('；') }}
    </view>
    <view
      v-if="reviewable"
      class="guide"
    >
      <view class="heading">
        怎么判断？
      </view>
      对照原文，看看每一项能否独立解释这个词，有没有遗漏或重复。分法准确就采纳，表述不清可修订，同一个意思无需拆开就退回。
      <view class="impact">
        {{ proposal.impact }}
      </view>
    </view>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';

function lines(items) {
  return Array.isArray(items) ? items.filter((item) => typeof item === 'string' && item.trim()) : [];
}

export default {
  name: 'EntrySuggestion',
  components: { BaseButton },
  props: {
    task: { type: Object, required: true },
    reviewable: Boolean,
    busy: Boolean,
  },
  emits: ['open'],
  computed: {
    proposal() { return this.task.suggestion || {}; },
    hasEntry() {
      return Number.isSafeInteger(this.proposal.entry_id) && this.proposal.entry_id > 0;
    },
    readings() { return lines(this.proposal.readings); },
    senses() { return lines(this.proposal.proposed_senses); },
    sources() { return lines(this.proposal.sources); },
    examples() { return lines(this.proposal.examples); },
    region() {
      const { dialect } = this.task;
      return lines(dialect?.path_names).join(' · ') || dialect?.name || '地区未注明';
    },
  },
};
</script>

<style scoped>
.entry-proposal {
  display: grid;
  gap: var(--space-3);
  grid-template-columns: minmax(0, 1fr);
  overflow-wrap: anywhere;
  color: var(--text-color);
  line-height: 1.6;
}
.proposal-heading, .sense {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: var(--space-2);
}
.proposal-name { min-width: 0; flex: 1; }
.proposal-kind { color: var(--accent-color); font-size: var(--font-size-sm); }
.word { font: 700 22px/1.4 var(--font-serif, serif); }
.original, .sense { white-space: pre-wrap; }
.heading { color: var(--text-color); font-weight: 700; }
.detail .heading { margin-right: var(--space-2); }
.detail, .reading, .notice, .guide {
  font-size: var(--font-size-sm);
  color: var(--text-secondary-color);
}
.reading { margin-top: calc(-1 * var(--space-2)); }
.comparison, .notice {
  padding: var(--space-3);
  background: var(--surface-subtle-color);
  border-radius: var(--radius-md);
}
.comparison { background: var(--accent-subtle-color); }
.sense { align-items: baseline; justify-content: flex-start; margin-top: var(--space-2); }
.number { min-width: 1.4em; color: var(--accent-color); font-weight: 700; }
.guide { border-top: 1px solid var(--border-color); padding-top: var(--space-2); }
.impact { margin-top: var(--space-1); color: var(--text-color); }
</style>
