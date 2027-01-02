<template>
  <view class="account-group">
    <t-cell
      :title="title"
      :description="description"
      :note="expanded ? '收起' : '展开'"
      note-style="flex-shrink: 0; white-space: nowrap;"
      :aria-label="title"
      :aria-expanded="expanded"
      :bordered="false"
      hover
      role="button"
      tabindex="0"
      @click="$emit('toggle')"
      @keydown.enter.space.prevent="$emit('toggle')"
    />
    <view
      v-if="expanded"
      class="account-group__content"
    >
      <slot />
    </view>
  </view>
</template>

<script>
import TCell from '@tdesign/uniapp/cell/cell.vue';

export default {
  components: { TCell },
  props: {
    title: { type: String, required: true },
    description: { type: String, required: true },
    expanded: Boolean,
  },
  emits: ['toggle'],
};
</script>

<style scoped>
.account-group {
  min-width: 0;
  border-radius: var(--radius-lg);
  background: var(--surface-color);
  border: 1px solid var(--border-color);
  overflow: hidden;
}
.account-group__content {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-3);
  padding: 0 var(--space-3) var(--space-3);
}
</style>
