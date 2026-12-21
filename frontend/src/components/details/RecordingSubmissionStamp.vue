<template>
  <view
    class="recording-submission-stamp"
    role="status"
  >
    <text v-if="stamp.dialect">
      {{ stamp.dialect }}
    </text>
    <text v-if="stamp.date">
      提交日期 {{ stamp.date }}
    </text>
  </view>
</template>

<script>
export default {
  props: {
    stamp: { type: Object, required: true },
  },
};
</script>

<style scoped>
.recording-submission-stamp {
  display: flex;
  flex-wrap: wrap;
  align-self: flex-end;
  align-items: baseline;
  justify-content: flex-end;
  gap: var(--space-1) var(--space-2);
  max-width: 100%;
  padding: var(--space-1) var(--space-2);
  border: 3px double var(--border-color);
  border-radius: var(--radius-sm);
  background: var(--surface-color);
  color: var(--text-secondary-color);
  font-size: var(--font-size-xs);
  font-variant-numeric: tabular-nums;
  overflow-wrap: anywhere;
}

@media (prefers-reduced-motion: no-preference) {
  .recording-submission-stamp { animation: recording-stamp-in 180ms ease-out both; }
  @keyframes recording-stamp-in {
    from { opacity: 0; transform: translateY(-4px) scale(1.02); }
    to { opacity: 1; transform: translateY(0) scale(1); }
  }
}
</style>
