<template>
  <view
    class="sheet-tabs"
    role="group"
    aria-label="词条内容"
  >
    <BaseButton
      v-for="item in sections"
      :key="item.id"
      :data-sheet="item.id"
      class="sheet-tabs__item"
      :class="{ 'sheet-tabs__item--selected': item.id === current }"
      variant="text"
      block
      size="small"
      :aria-label="item.title"
      :aria-pressed="String(item.id === current)"
      @click="$emit('change', item.id)"
    >
      {{ item.text }}
    </BaseButton>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';

export default {
  components: { BaseButton },
  props: {
    current: { type: String, required: true },
    meanings: { type: Number, required: true },
    readings: { type: Number, required: true },
  },
  emits: ['change'],
  computed: {
    sections() {
      return [
        { id: 'senses', title: '释义与考据', text: `释义${this.meanings ? ` · ${this.meanings}` : ''}` },
        { id: 'regions', title: '各地读音与地图', text: `各地读音${this.readings ? ` · ${this.readings}` : ''}` },
        { id: 'family', title: '字族与星盘', text: '字族与星盘' },
      ];
    },
  },
};
</script>

<style scoped>
.sheet-tabs {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.25fr) minmax(0, 1.1fr);
  gap: 2px;
  padding: 4px;
}
.sheet-tabs .sheet-tabs__item {
  min-width: 0;
  width: 100%;
  min-height: 40px;
  border: 0;
  padding-inline: 0;
  background: transparent;
  font-size: var(--font-size-sm);
  color: var(--text-secondary-color);
}
.sheet-tabs .sheet-tabs__item--selected {
  box-shadow: inset 0 -2px var(--accent-color);
  color: var(--accent-color);
  background: var(--accent-subtle-color);
  font-weight: 700;
}
</style>
