<template>
  <view class="reading-type">
    <text class="reading-type__title">
      文白读（选填）
    </text>
    <view
      class="reading-type__options"
      role="group"
      aria-label="这段录音的文白读"
    >
      <BaseButton
        v-for="(label, key) in labels"
        :key="key"
        size="small"
        :variant="current === key ? 'primary' : 'ghost'"
        :text="label"
        :aria-pressed="current === key ? 'true' : 'false'"
        :disabled="disabled"
        @click="$emit('update:modelValue', key)"
      />
    </view>
    <text class="reading-type__note">
      只标这次录的读音。文读和白读发音相同时选“文白同读”，拿不准可以跳过。
    </text>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import { RECORDING_READING_TYPES, recordingReadingType } from '@/services/recordingReadingType';

export default {
  components: { BaseButton },
  props: {
    modelValue: { type: String, default: 'unknown' },
    disabled: { type: Boolean, default: false },
  },
  emits: ['update:modelValue'],
  computed: {
    labels() { return RECORDING_READING_TYPES; },
    current() { return recordingReadingType(this.modelValue); },
  },
};
</script>

<style scoped>
.reading-type {
  display: grid;
  gap: var(--space-2);
}
.reading-type__title { font-weight: 650; }
.reading-type__options {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}
.reading-type__note { color: var(--text-secondary-color); }
</style>
