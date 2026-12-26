<template>
  <view class="quick-follow-card">
    <view class="quick-follow-card__header">
      <text class="quick-follow-card__badge">
        免填表同义跟录
      </text>
      <view class="quick-follow-card__actions">
        <BaseButton
          v-if="!entry && !loading"
          size="small"
          variant="ghost"
          text="重试读取词条"
          :disabled="disabled"
          @click="$emit('retry')"
        />
        <BaseButton
          size="small"
          variant="ghost"
          :expanded="expanded"
          :disabled="disabled"
          :text="expanded ? '收起补充项' : '补充差异写法 / 修改大意'"
          @click="$emit('toggle-expand')"
        />
        <BaseButton
          size="small"
          variant="text"
          text="取消关联词条"
          :disabled="disabled"
          @click="$emit('clear')"
        />
      </view>
    </view>

    <EntryPhoneticGroup
      v-if="targetGroup"
      :group="targetGroup"
      compact
    />
    <RubyWordBlock
      v-else-if="entry && headword"
      :writing="headword"
      compact
    />
    <BaseLoading
      v-else-if="loading"
      text="正在读取原词条…"
    />
    <text
      v-else
      class="quick-follow-card__retained"
    >
      已保留原词条关联
    </text>

    <view
      v-if="glossSummary"
      class="quick-follow-card__gloss"
    >
      原词大意：{{ glossSummary }}
    </view>
    <view
      v-else-if="!entry && !loading"
      class="quick-follow-card__help"
    >
      词条信息暂时无法读取，保存草稿或提交不会取消关联。
    </view>

    <text
      v-if="example"
      class="quick-follow-card__example"
    >
      {{ example }}
    </text>

    <text class="quick-follow-card__tip">
      {{ glossSummary ? '请确认发声人的口音并核对大意' : '请确认发声人的口音并填写大意' }}
    </text>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EntryPhoneticGroup from '@/components/lexicon/EntryPhoneticGroup.vue';
import RubyWordBlock from '@/components/lexicon/RubyWordBlock.vue';

export default {
  name: 'QuickFollowTargetCard',
  components: {
    BaseButton,
    BaseLoading,
    EntryPhoneticGroup,
    RubyWordBlock,
  },
  props: {
    entry: { type: Object, default: null },
    headword: { type: String, default: '' },
    glossSummary: { type: String, default: '' },
    targetGroup: { type: Object, default: null },
    example: { type: String, default: '' },
    expanded: { type: Boolean, default: false },
    loading: { type: Boolean, default: false },
    disabled: { type: Boolean, default: false },
  },
  emits: ['clear', 'retry', 'toggle-expand'],
};
</script>

<style scoped>
.quick-follow-card {
  flex: 1 1 100%;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-1);
  min-width: 0;
  padding: var(--space-2) var(--space-3);
  border-radius: var(--radius-md);
  background: var(--accent-subtle-color);
  border: 1px solid var(--border-color);
  overflow-wrap: anywhere;
}

.quick-follow-card__header,
.quick-follow-card__actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-1);
}

.quick-follow-card__header {
  justify-content: space-between;
}

.quick-follow-card__badge {
  color: var(--accent-color);
  font-size: var(--font-size-sm);
  font-weight: 700;
}

.quick-follow-card__retained {
  color: var(--text-color);
  font-weight: 650;
}

.quick-follow-card__gloss {
  color: var(--text-color);
  font-size: var(--font-size-sm);
  line-height: 1.45;
}

.quick-follow-card__tip,
.quick-follow-card__help {
  color: var(--text-secondary-color);
  font-size: var(--font-size-xs);
  line-height: 1.45;
}

.quick-follow-card__example {
  display: block;
  padding-left: var(--space-2);
  border-left: 2px solid var(--accent-color);
  color: var(--text-secondary-color);
  font-size: var(--font-size-xs);
}
</style>
