<template>
  <view
    class="station-panel"
    aria-live="polite"
  >
    <text class="station-title">
      乡音破译手账
    </text>
    <text>
      已答 {{ book.stats.roundsPlayed }} 题 · 正确 {{ book.stats.correctCount }}
      · 一耳识乡音 {{ book.stats.zeroClueWins }} 次
    </text>
    <text
      v-for="card in cards"
      :key="card.key"
      class="station-separator"
    >
      {{ card.title }} · {{ card.prompt }}
    </text>
    <text v-if="words.length">
      已破译 · {{ words.join('、') }}
    </text>
    <text class="station-note">
      只保存在这台设备，不关联账号。
    </text>
    <BaseButton
      size="small"
      variant="ghost"
      text="清空本地手账记录"
      @click="$emit('clear')"
    />
  </view>
</template>
<script>
import BaseButton from '@/components/BaseButton.vue';

export default {
  components: { BaseButton },
  props: {
    book: { type: Object, required: true },
    cards: { type: Array, required: true },
    words: { type: Array, required: true },
  },
  emits: ['clear'],
};
</script>
<style scoped>
@import '../stream.css';
</style>
