<template>
  <view
    class="reader-nav"
    role="group"
    aria-label="逐词阅读"
  >
    <BaseButton
      v-if="multiple"
      variant="ghost"
      toolbar
      icon="arrow-left"
      :title="previousLabel"
      :aria-label="previousLabel"
      @click="$emit('turn', -1)"
    />
    <BaseButton
      v-if="canRecord"
      icon="microphone"
      text="我来录"
      aria-label="录下我这边的说法"
      title="录下我这边的说法"
      size="small"
      @click="$emit('record')"
    />
    <BaseButton
      variant="text"
      :text="openLabel"
      size="small"
      @click="$emit('open')"
    />
    <BaseButton
      v-if="multiple"
      variant="ghost"
      toolbar
      icon="arrow-right"
      :title="nextLabel"
      :aria-label="nextLabel"
      @click="$emit('turn', 1)"
    />
  </view>
</template>
<script>
import BaseButton from '@/components/BaseButton.vue';

export default {
  components: { BaseButton },
  props: {
    multiple: Boolean,
    canRecord: Boolean,
    openLabel: { type: String, default: '打开词条' },
    previousLabel: { type: String, default: '上一个词' },
    nextLabel: { type: String, default: '下一个词' },
  },
  emits: ['turn', 'record', 'open'],
};
</script>
<style scoped>
.reader-nav {
  position: sticky;
  bottom: 0;
  z-index: 2;
  display: flex;
  justify-content: space-around;
  flex-wrap: wrap;
  align-items: center;
  gap: 4px;
  padding: var(--space-2) 0;
  background: var(--surface-color);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  box-shadow: 0 2px 0 var(--border-color);
}
</style>
