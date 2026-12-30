<template>
  <view class="stream">
    <view
      v-for="(clue,index) in clues"
      :key="clue.key"
    >
      <BaseButton
        v-if="!revealed"
        size="small"
        variant="ghost"
        :expanded="opened.includes(clue.key)"
        :aria-pressed="String(opened.includes(clue.key))"
        :text="opened.includes(clue.key) ? '收起线索 ' + (index+1) : '翻开线索 ' + (index+1)"
        @click="$emit('flip', clue.key)"
      />
      <view
        v-if="revealed || opened.includes(clue.key)"
        class="station-panel"
      >
        <text>{{ clue.badge }}</text>
        <text>{{ clue.targetTraitLabel }}</text>
        <text class="station-note">
          {{ clue.targetHint }}
        </text>
        <text class="station-note">
          {{ clue.contrastSummary }}
        </text>
        <text
          v-if="revealed && clue.note"
          class="station-note"
        >
          {{ clue.note }}
        </text>
        <text v-if="clue.demoIpa">
          /{{ clue.demoIpa }}/
        </text>
        <BaseButton
          v-if="clue.demoIpa && !unavailable.includes(clue.demoIpa)"
          size="small"
          variant="ghost"
          text="参考试音（端侧合成）"
          @click="$emit('demo', clue.demoIpa)"
        />
      </view>
    </view>
  </view>
</template>
<script>
import BaseButton from '@/components/BaseButton.vue';

export default {
  components: { BaseButton },
  props: {
    clues: { type: Array, required: true },
    opened: { type: Array, required: true },
    unavailable: { type: Array, required: true },
    revealed: Boolean,
  },
  emits: ['flip', 'demo'],
};
</script>
<style scoped>
@import '../stream.css';
</style>
