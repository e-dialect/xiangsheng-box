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
        :data-axis="tab.key"
        :aria-haspopup="hasShortcuts(tab.key) ? 'dialog' : undefined"
        :aria-expanded="hasShortcuts(tab.key) ? quickAxis === tab.key : undefined"
        :aria-keyshortcuts="hasShortcuts(tab.key) ? 'ArrowDown' : undefined"
        @touchend="finishShortcutHold"
        @longpress="showShortcuts(tab.key)"
        @contextmenu="showShortcuts(tab.key, $event)"
        @keydown.down="showShortcuts(tab.key, $event)"
        @tap="openAxis(tab.key)"
        @keydown.enter.space.prevent="openAxis(tab.key)"
      >
        <text class="rail__letter">
          {{ tab.label }}
        </text>
        <text class="rail__name">
          {{ tab.name }}
        </text>
      </view>
    </view>
    <AxisQuickJumpPopover
      v-if="quickAxis"
      :axis="quickAxis"
      @close="closeShortcuts"
      @select="pickShortcut"
    />
  </view>
</template>
<script>
import AxisQuickJumpPopover from '@/components/AxisQuickJumpPopover.vue';
import axisShortcuts from '@/components/axisShortcuts';
import { MAIN_AXES } from '@/services/axisNavigation';
import DialectScopeChip from './DialectScopeChip.vue';

export default {
  components: { AxisQuickJumpPopover, DialectScopeChip },
  mixins: [axisShortcuts],
  props: {
    active: { type: String, required: true },
    scopeInPage: Boolean,
  },
  data: () => ({
    items: MAIN_AXES,
  }),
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
  width: 60px;
  box-sizing: border-box;
  background: var(--page-color);
  border-right: 1px solid var(--border-color);
  overflow-y: auto;
}
.rail__items { display: grid; gap: 10px; }
.rail__item {
  position: relative;
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 3px;
  flex-direction: column;
  border-radius: 13px;
  padding: 9px 1px;
  cursor: pointer;
  color: var(--muted-color);
  min-height: 52px;
  box-sizing: border-box;
}
.rail__item:focus-visible { outline: 2px solid var(--accent-color); outline-offset: 2px; }
.rail__item:focus-visible, .rail__item:hover {
  background: var(--surface-subtle-color);
  color: var(--text-color);
}
.rail__item--active { color: var(--text-color); }
.rail__letter {
  position: relative;
  font: 500 22px/1.2 'Songti SC', STSong, SimSun, serif;
}
.rail__item--active .rail__letter { font-weight: 800; }
.rail__item--active::before, .rail__item--active .rail__letter::after {
  content: '';
  position: absolute;
  background: var(--accent-color);
  border-radius: var(--radius-pill);
}
.rail__item--active::before { left: 0; top: calc(50% - 12px); width: 2px; height: 24px; }
.rail__item--active .rail__letter::after { top: 1px; right: -5px; width: 4px; height: 4px; }
.rail__name { font-size: 12px; font-weight: 600; line-height: 1.35; letter-spacing: .08em; }
.rail__scope { display: none; }
@media (min-width: 900px) {
  .rail { width: 76px; padding-inline: 8px; }
}
@media (min-width: 1200px) {
  .rail { width: 188px; padding-inline: 14px; }
  .rail__scope { min-height: 38px; display: flex; align-items: center; }
  .rail__item { justify-content: flex-start; flex-direction: row; gap: 15px; padding-inline: 16px; }
  .rail__name { font-size: var(--font-size-base); }
  .rail__letter {
    display: grid; place-items: center; width: 34px; height: 34px;
    font-size: 24px;
  }
}
@media (min-width: 1600px) { .rail { width: 196px; } }
@media print { .rail { display: none; } }
</style>
