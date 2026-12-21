<template>
  <view
    class="rail"
    role="navigation"
    aria-label="主要入口"
  >
    <view class="rail__scope">
      <DialectScopeChip v-if="!scopeInPage" />
    </view>
    <view class="rail__items">
      <view
        v-for="tab in items"
        :key="tab.key"
        role="button"
        tabindex="0"
        class="rail__item"
        :class="{ 'rail__item--active': tab.key === active }"
        :title="tab.ariaLabel"
        :aria-label="tab.ariaLabel"
        :aria-current="tab.key === active ? 'page' : undefined"
        @tap="activate(tab.key)"
        @keydown.enter.space.prevent="activate(tab.key)"
      >
        <text class="rail__letter">
          {{ tab.label }}
        </text>
        <text class="rail__name">
          {{ tab.name }}
        </text>
      </view>
    </view>
  </view>
</template>
<script>
import { MAIN_AXES, switchAxis } from '@/services/axisNavigation';
import DialectScopeChip from './DialectScopeChip.vue';

export default {
  components: { DialectScopeChip },
  props: {
    active: { type: String, required: true },
    scopeInPage: Boolean,
  },
  data: () => ({
    items: MAIN_AXES,
  }),
  methods: { activate: switchAxis },
};
</script>
<style scoped>
.rail {
  display: flex;
  flex-direction: column;
  align-items: stretch;
  gap: 26px;
  padding: calc(20px + env(safe-area-inset-top)) 5px calc(18px + env(safe-area-inset-bottom));
  height: 100%;
  box-sizing: border-box;
  background: var(--surface-color);
  border-right: 1px solid var(--border-color);
  overflow-y: auto;
}
.rail__items { display: grid; gap: 10px; }
.rail__item {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 3px;
  flex-direction: column;
  border-radius: 13px;
  padding: 9px 1px;
  cursor: pointer;
  color: var(--text-secondary-color);
  min-height: 52px;
  box-sizing: border-box;
}
.rail__item:focus-visible { outline: 2px solid var(--accent-color); outline-offset: 2px; }
.rail__item:focus-visible, .rail__item:hover {
  background: var(--accent-subtle-color);
  color: var(--accent-color);
}
.rail__item--active, .rail__item--active:hover {
  background: var(--accent-color);
  color: var(--on-accent-color);
}
.rail__letter { font: 700 22px/1.2 'Songti SC', STSong, serif; }
.rail__name { font-size: 12px; font-weight: 600; line-height: 1.35; letter-spacing: .08em; }
.rail__scope { min-height: 38px; display: flex; align-items: center; }
@media (min-width: 1200px) {
  .rail { padding-inline: 14px; }
  .rail__item { justify-content: flex-start; flex-direction: row; gap: 15px; padding-inline: 16px; }
  .rail__name { font-size: var(--font-size-base); }
  .rail__letter {
    display: grid; place-items: center; width: 34px; height: 34px;
    border: 1px solid currentColor; border-radius: 10px; font-size: 20px;
  }
}
@media (max-width: 1199px) { .rail__scope { display: none; } }
@media print { .rail { display: none; } }
</style>
