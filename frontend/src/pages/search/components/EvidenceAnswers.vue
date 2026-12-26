<template>
  <view
    v-if="answers.length"
    class="answers"
    aria-label="已核资料"
  >
    <text class="answers__title">
      {{ answers.length > 1 ? '已收录多种说法，请对照地区和释义' : '已核资料' }}
    </text>
    <view
      v-for="answer in answers"
      :key="answer.entry_id"
      class="answers__row"
    >
      <BaseButton
        size="small"
        variant="ghost"
        :text="answer.writings.join(' / ') || '查看词条'"
        @click="$emit('open', answer.entry_id)"
      />
      <text
        v-for="(gloss, i) in answer.glosses"
        :key="i"
      >
        {{ answer.glosses.length > 1 ? (i + 1) + '. ' : '' }}{{ gloss }}
      </text>
      <view
        v-for="(reading, i) in answer.readings"
        :key="i"
        class="answers__reading"
      >
        <text>
          {{ reading.dialect?.name || reading.dialect }}
          {{ reading.plan_romanization }} {{ reading.ipa }}
        </text>
        <InlinePhonetic
          v-if="!reading.inferred && reading.recording_ids?.length"
          :recording-id="reading.recording_ids[0]"
          :recording-count="reading.recording_ids.length"
          :label="answer.writings[0]"
          icon-only
          size="sm"
        />
      </view>
      <text class="answers__source">
        {{ answer.source_count }} 处书证 · {{ answer.recording_count }} 条实录
      </text>
    </view>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import InlinePhonetic from '@/components/lexicon/InlinePhonetic.vue';

export default {
  components: { BaseButton, InlinePhonetic },
  props: { answers: { type: Array, default: () => [] } },
  emits: ['open'],
};
</script>

<style scoped>
.answers, .answers__row {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  align-items: flex-start;
  overflow-wrap: anywhere;
}
.answers {
  background: var(--accent-subtle-color);
  border-radius: var(--radius-lg);
  padding: var(--space-3);
}
.answers__row + .answers__row {
  border-top: 1px solid var(--border-color);
  padding-top: var(--space-2);
}
.answers__title { font-weight: 600; }
.answers__reading { display: flex; align-items: center; gap: var(--space-2); }
.answers__source { color: var(--text-secondary-color); font-size: var(--font-size-sm); }
</style>
