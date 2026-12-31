<template>
  <view v-if="label || calls.length">
    <text
      v-if="label"
      class="usage-signal-note"
    >
      {{ label }}
    </text>
    <view
      v-for="item in calls"
      :key="item.dialect.id"
      class="record-call"
    >
      <view>
        {{ item.dialect.name }} · {{ item.kind === 'audio' ? '还需要真人录音' : '不同子片区的说法有待核对' }}
      </view>
      <view class="record-call__note">
        欢迎录下你熟悉的说法。录音时请确认发声人实际使用的方言点。
      </view>
      <BaseButton
        size="small"
        variant="ghost"
        text="补录当地说法"
        @click="$emit('record', item.dialect.id)"
      />
    </view>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import { stationActionEnabled } from '@/services/capabilities';
import { signalOwner } from '@/services/usageSignals';
import { observeUsageNote, releaseUsageNote, usageNoteText } from '@/services/usageSignalNotes';

export default {
  name: 'UsageSignalNote',
  components: { BaseButton },
  props: {
    solicit: Boolean,
    entryId: { type: [String, Number], required: true },
  },
  emits: ['record'],
  options: { virtualHost: true },
  data: () => ({ state: null }),
  computed: {
    calls() {
      if (!this.solicit || !stationActionEnabled('recording')) return [];
      return this.state?.note?.requests || [];
    },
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
.record-call {
  display: grid;
  justify-items: start;
  gap: var(--space-2);
  padding: var(--space-3);
  margin-top: var(--space-2);
  border-left: 3px solid currentColor;
  font-weight: 600;
  overflow-wrap: anywhere;
}
.record-call__note {
  font-weight: 400;
  font-size: var(--font-size-sm);
  color: var(--text-secondary-color);
}
</style>
