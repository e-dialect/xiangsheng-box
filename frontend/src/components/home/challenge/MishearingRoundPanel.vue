<template>
  <view class="station-panel">
    <text class="station-title">
      第 {{ index + 1 }} / 3 题 · {{ row.scene }}
    </text>
    <text class="station-note">
      {{ row.speaker }}
    </text>
    <BaseButton
      v-if="human || !unavailable.includes(row.ipa)"
      size="small"
      variant="ghost"
      :text="human ? '听公开录音' : '参考试音（端侧合成）'"
      @click="listen"
    />
    <text v-else>
      /{{ row.ipa }}/
    </text>
    <view class="bubble">
      外地朋友听成了「{{ row.misheard }}」
    </view>
    <text>对方想说什么？</text>
    <template v-if="!picked">
      <BaseButton
        v-for="option in row.options"
        :key="option"
        shape="rectangle"
        variant="ghost"
        :text="option"
        @click="choose(option)"
      />
    </template>
    <text
      v-else
      class="station-note"
    >
      你选了「{{ picked }}」
    </text>
    <view
      v-if="picked"
      class="stream station-separator"
      aria-live="polite"
    >
      <text>
        {{ picked === row.answer ? '猜对了' : '原来是' }}
        · {{ row.headword }}（{{ row.answer }}）
      </text>
      <text>{{ row.spelling }} /{{ row.ipa }}/</text>
      <text>{{ row.explanation }}</text>
      <view class="station-tools">
        <BaseButton
          size="small"
          variant="ghost"
          text="查这个词"
          @click="$emit('lookup', row.headword)"
        />
        <BaseButton
          v-if="index < 2"
          size="small"
          text="下一题"
          @click="advance"
        />
      </view>
    </view>
    <view
      v-if="index === 2 && picked"
      class="stream"
      aria-live="polite"
    >
      <text class="station-title">
        {{ summary }}
      </text>
      <view class="station-tools">
        <BaseButton
          size="small"
          variant="ghost"
          text="复制战绩"
          @click="copy"
        />
        <BaseButton
          size="small"
          text="再玩一局"
          @click="$emit('restart')"
        />
      </view>
      <text
        v-if="copyStatus"
        class="station-note"
      >
        {{ copyStatus }}
      </text>
    </view>
  </view>
</template>
<script>
import BaseButton from '@/components/BaseButton.vue';

export default {
  components: { BaseButton },
  props: {
    rows: { type: Array, required: true },
    unavailable: { type: Array, required: true },
    failedRecording: Boolean,
  },
  emits: ['listen', 'demo', 'lookup', 'restart', 'answer', 'stop'],
  data: () => ({
    index: 0, picked: '', score: 0, copyStatus: '',
  }),
  computed: {
    row() { return this.rows[this.index]; },
    human() { return !!this.row.recordingId && !this.failedRecording; },
    summary() {
      const rank = ['初来乍到', '街坊新耳朵', '巷口侦探', '乡音破译高手'][this.score];
      return `空耳乌龙 · ${rank}（${this.score}/3）`;
    },
  },
  methods: {
    listen() {
      if (this.human) this.$emit('listen', this.row.recordingId);
      else this.$emit('demo', this.row.ipa);
    },
    choose(option) {
      if (this.picked) return;
      this.picked = option;
      const correct = option === this.row.answer;
      if (correct) this.score += 1;
      this.$emit('answer', { correct, solved: this.row.id });
    },
    advance() {
      this.$emit('stop');
      if (!this.picked || this.index >= 2) return;
      this.index += 1;
      this.picked = '';
    },
    copy() {
      uni.setClipboardData({
        showToast: false,
        data: `${this.summary}。来听听，你能猜对几句？`,
        success: () => { this.copyStatus = '战绩已复制'; },
        fail: () => { this.copyStatus = '可长按战绩文字复制'; },
      });
    },
  },
};
</script>
<style scoped>
@import '../stream.css';
.bubble {
  padding: var(--space-3);
  border-radius: var(--radius-md) var(--radius-md) 0 var(--radius-md);
  border: 1px solid var(--border-color);
  justify-self: end;
  color: var(--accent-color);
}
</style>
