<template>
  <view
    class="reading-doubt"
    role="button"
    tabindex="0"
    aria-label="疑，释义与读音的对应关系待核"
    :title="explanation"
    @tap.stop="explain"
    @click.stop
    @keydown.enter.space.stop.prevent="explain"
  >
    <text class="reading-doubt__mark">
      疑
    </text>
  </view>
</template>

<script>
import { message } from '@/services/feedback';

export default {
  data: () => ({
    explanation: '原资料未指明这条释义对应哪个读音，暂列在可能的读音下。',
  }),
  methods: {
    explain() {
      message({ content: this.explanation, duration: 4500 });
    },
  },
};
</script>

<style scoped>
.reading-doubt {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  vertical-align: middle;
  min-width: 26px;
  min-height: 26px;
  margin-inline: -2px 2px;
  cursor: help;
}
.reading-doubt__mark {
  display: inline-block;
  font-size: var(--font-size-xs, 12px);
  font-weight: 650;
  color: var(--text-color);
  line-height: 1.35;
  padding: 0 2px;
  background: var(--surface-color);
  background: color-mix(in srgb, var(--warning-color) 18%, var(--surface-color));
  border: 1px solid var(--warning-color);
  border-radius: 4px;
}
.reading-doubt:focus-visible { outline: 2px solid var(--accent-color); }
</style>
