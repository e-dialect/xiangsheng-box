<template>
  <view
    class="quick-overlay"
    @tap.self="$emit('close')"
  >
    <view
      ref="panel"
      class="quick-panel"
      role="dialog"
      aria-modal="true"
      :aria-label="title"
    >
      <text class="quick-title">
        {{ title }}
      </text>
      <BaseButton
        v-for="item in choices"
        :key="item.path"
        :text="item.label"
        variant="ghost"
        @click="$emit('select', item.path)"
      />
      <BaseButton
        text="关闭"
        variant="text"
        @click="$emit('close')"
      />
    </view>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import { AXIS_SHORTCUTS, MAIN_AXES } from '@/services/axisNavigation';

export default {
  components: { BaseButton },
  props: { axis: { type: String, required: true } },
  emits: ['close', 'select'],
  computed: {
    choices() { return AXIS_SHORTCUTS[this.axis]; },
    title() { return `${MAIN_AXES.find((item) => item.key === this.axis)?.ariaLabel}快捷入口`; },
  },
  mounted() {
    // #ifdef H5
    this.panelElement()?.addEventListener?.('keydown', this.handleKey, true);
    this.$nextTick(() => this.controls()[0]?.focus());
    // #endif
  },
  beforeUnmount() {
    // #ifdef H5
    this.panelElement()?.removeEventListener?.('keydown', this.handleKey, true);
    // #endif
  },
  methods: {
    panelElement() { return this.$refs.panel?.$el || this.$refs.panel; },
    controls() {
      return Array.from(this.panelElement()?.querySelectorAll?.('.base-button') || []);
    },
    handleKey(event) {
      if (event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        this.$emit('close');
        return;
      }
      if (event.key !== 'Tab') return;
      const items = this.controls();
      if (!items.length) return;
      const index = items.findIndex((item) => item.contains(event.target));
      event.preventDefault();
      items[(index + (event.shiftKey ? -1 : 1) + items.length) % items.length].focus();
    },
  },
};
</script>

<style scoped>
.quick-overlay {
  position: fixed;
  z-index: 40;
  inset: 0;
  display: flex;
  align-items: flex-end;
  justify-content: center;
  padding: 12px 12px calc(env(safe-area-inset-bottom) + 68px);
  box-sizing: border-box;
  background: var(--overlay-color, rgba(0, 0, 0, .25));
}
.quick-panel {
  display: grid;
  gap: 4px;
  min-width: 12rem;
  max-height: 80vh;
  overflow: auto;
  padding: 12px;
  border-radius: var(--radius-lg);
  border: 1px solid var(--border-color);
  background: var(--surface-color);
  color: var(--text-color);
}
.quick-title { font-weight: 650; padding: 4px; }
.quick-panel :deep(.base-button) { min-height: 44px; }
@media (min-width: 640px) {
  .quick-overlay { align-items: center; justify-content: flex-start; padding-inline-start: 64px; }
}
@media (min-width: 1200px) { .quick-overlay { padding-inline-start: 194px; } }
</style>
