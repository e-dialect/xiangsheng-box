<template>
  <view class="speaker-declaration">
    <text>谁在发声，怎样取得同意？</text>
    <text class="box-note">
      此处同意仅用于审核试听和通过后的公开展示。研究、训练和声音合成须另行取得许可。
    </text>
    <view
      class="speaker-declaration__options"
      role="group"
      aria-label="发声人授权"
    >
      <BaseButton
        v-for="item in declarations"
        :key="item.value"
        :variant="source === item.value ? 'primary' : 'ghost'"
        :disabled="disabled"
        :aria-pressed="source === item.value"
        :text="item.text"
        @click="$emit('choose', item.value)"
      />
    </view>
    <BaseField
      v-if="source && source !== 'self'"
      :model-value="speakerLabel"
      :disabled="disabled"
      name="speaker_label"
      label="发声人称呼或关系（可选，仅你和审核员可见）"
      placeholder="例如家中长辈，无需实名"
      :maxlength="40"
      @update:model-value="$emit('label', $event)"
    />
  </view>
</template>
<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseField from '@/components/BaseField.vue';
import { speakerDeclarations } from '@/services/recordingSpeaker';

export default {
  components: { BaseButton, BaseField },
  props: {
    onBehalf: Boolean,
    source: { type: String, default: '' },
    speakerLabel: { type: String, default: '' },
    disabled: { type: Boolean, default: false },
  },
  emits: ['choose', 'label'],
  computed: {
    declarations() {
      return this.onBehalf ? speakerDeclarations.filter(({ value }) => value !== 'self') : speakerDeclarations;
    },
  },
};
</script>
<style scoped>
.speaker-declaration {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-2);
}
.speaker-declaration__options {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 9em), 1fr));
  gap: var(--space-2);
}
.speaker-declaration :deep(.base-button) {
  max-width: 100%;
  height: auto;
  padding-block: 4px;
  min-height: var(--td-button-medium-height, 40px);
}
.speaker-declaration :deep(.t-button__content) {
  white-space: normal;
  overflow-wrap: anywhere;
  line-height: 1.35;
}
</style>
