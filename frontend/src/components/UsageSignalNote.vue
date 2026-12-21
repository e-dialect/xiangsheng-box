<template>
  <text
    v-if="label"
    class="usage-signal-note"
  >
    {{ label }}
  </text>
</template>

<script>
import { signalOwner } from '@/services/usageSignals';
import { observeUsageNote, releaseUsageNote, usageNoteText } from '@/services/usageSignalNotes';

export default {
  name: 'UsageSignalNote',
  options: { virtualHost: true },
  props: {
    entryId: { type: [String, Number], required: true },
  },
  data: () => ({ state: null }),
  computed: {
    identity() { return `${this.entryId}:${signalOwner()}`; },
    label() { return usageNoteText(this.state?.note); },
  },
  watch: {
    identity: {
      immediate: true,
      handler() {
        releaseUsageNote(this.handle);
        this.handle = observeUsageNote(this.entryId);
        this.state = this.handle?.state || null;
      },
    },
  },
  beforeUnmount() { releaseUsageNote(this.handle); },
};
</script>

<style scoped>
.usage-signal-note {
  display: block;
  min-width: 0;
  color: var(--text-secondary-color);
  font-size: var(--font-size-xs);
  line-height: 1.5;
  overflow-wrap: anywhere;
  pointer-events: none;
}
</style>
