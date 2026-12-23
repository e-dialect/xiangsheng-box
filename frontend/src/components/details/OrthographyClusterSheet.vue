<template>
  <view
    class="orthography"
    role="group"
    aria-label="异写对照"
  >
    <view
      v-if="columns.length"
      class="orthography__slots"
    >
      <view
        v-for="(column, index) in columns"
        :key="index"
        class="orthography__slot"
      >
        <text>第 {{ index + 1 }} 字（{{ column.sound }}）</text>
        <text class="orthography__word">
          {{ column.choices }}
        </text>
      </view>
      <text>逐字对照，收录的整词写法见下方。</text>
    </view>
    <view
      v-for="row in forms"
      :key="row.text"
      class="orthography__row"
    >
      <view>
        <text class="orthography__word">
          {{ row.text }}
        </text>
        <text
          v-if="row.label"
          class="orthography__label"
        >
          {{ row.label }}
        </text>
        <view v-if="row.caption">
          {{ row.caption }}
        </view>
        <view v-if="row.note">
          {{ row.note }}
        </view>
      </view>
      <text v-if="row.text === active">
        当前显示
      </text>
      <BaseButton
        v-else
        variant="text"
        size="small"
        text="以此显示"
        :aria-label="'以此显示' + row.text"
        @click="$emit('choose', row.text)"
      />
    </view>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import { writingSlots } from '@/utils/orthography';

export default {
  components: { BaseButton },
  props: {
    forms: { type: Array, required: true },
    active: { type: String, required: true },
    spelling: { type: String, default: '' },
  },
  emits: ['choose'],
  computed: {
    columns() { return writingSlots(this.forms, this.spelling); },
  },
};
</script>

<style scoped>
.orthography {
  min-width: 0;
  background: var(--surface-subtle-color);
  color: var(--text-secondary-color);
  padding: var(--space-2) var(--space-3);
  border-radius: var(--radius-md);
  font-size: var(--font-size-sm);
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.orthography__slots { padding-bottom: var(--space-2); }
.orthography__slot { display: flex; align-items: baseline; flex-wrap: wrap; gap: 0 var(--space-2); }
.orthography__row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: var(--space-2);
  padding-block: var(--space-2);
}
.orthography__row:not(:first-child) { border-top: 1px solid var(--border-color); }
.orthography__word {
  color: var(--text-color);
  font: 700 var(--font-size-lg)/1.4 'Box Rare Han', 'Songti SC', serif;
}
.orthography__label { margin-inline-start: var(--space-2); color: var(--gilt-color); }
@media (prefers-reduced-motion: no-preference) {
  .orthography { animation: orthography-enter 150ms ease-out; }
}
@keyframes orthography-enter {
  from { opacity: 0; transform: translateY(-4px); }
}
</style>
