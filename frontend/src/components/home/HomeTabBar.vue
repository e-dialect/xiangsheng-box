<template>
  <view
    class="home-tab-bar"
    role="navigation"
    aria-label="主要入口"
  >
    <view class="home-tab-bar__inner">
      <view
        v-for="item in items"
        :key="item.key"
        class="home-tab-bar__item"
        :class="{
          'home-tab-bar__item--active': active === item.key,
          'home-tab-bar__item--record': item.key === 'record',
        }"
        :data-nav-state="navState(item.key)"
        role="button"
        tabindex="0"
        :title="item.ariaLabel"
        :aria-label="item.ariaLabel"
        :aria-current="active === item.key ? 'page' : undefined"
        @tap="open(item.key)"
        @keydown.enter.space.prevent="open(item.key)"
      >
        <view
          class="home-tab-bar__glyph"
          aria-hidden="true"
        >
          {{ item.label }}
        </view>
        <text
          class="home-tab-bar__name"
          aria-hidden="true"
        >
          {{ item.name }}
        </text>
      </view>
    </view>
  </view>
</template>

<script>
import { MAIN_AXES, switchAxis } from '@/services/axisNavigation';

export default {
  name: 'HomeTabBar',
  props: {
    active: { type: String, default: 'listen' },
  },
  data() {
    return { items: MAIN_AXES };
  },
  methods: {
    navState(key) {
      if (key === this.active) return 'selected';
      return key === 'record' ? 'action' : 'idle';
    },
    open: switchAxis,
  },
};
</script>

<style scoped>
.home-tab-bar {
  position: fixed;
  left: 0;
  right: 0;
  bottom: 0;
  z-index: 30;
  background: var(--surface-color);
  border-top: 1px solid var(--dress-tab-bar-border-color, var(--border-color));
  padding: 0 env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left);
}

.home-tab-bar::before {
  content: '';
  position: absolute;
  inset: 0;
  background: var(--dress-tab-bar-background, transparent);
  pointer-events: none;
}

.home-tab-bar__inner {
  position: relative;
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  height: clamp(56px, 112rpx, 64px);
}

.home-tab-bar__item {
  min-width: 0;
  display: flex;
  align-items: center;
  justify-content: center;
  flex-direction: column;
  gap: 2px;
  cursor: pointer;
  color: var(--dress-tab-bar-color, var(--text-secondary-color));
}

.home-tab-bar__glyph {
  display: flex;
  align-items: center;
  justify-content: center;
  width: clamp(28px, 7vw, 33px);
  height: clamp(28px, 7vw, 33px);
  border-radius: 9px;
  font-size: clamp(17px, 4.5vw, 20px);
  font-weight: 700;
  box-sizing: border-box;
}

.home-tab-bar__name {
  font-size: 12px;
  line-height: 15px;
  letter-spacing: .08em;
  font-weight: 550;
}
.home-tab-bar__item--active .home-tab-bar__name { font-weight: 740; }
.home-tab-bar__item--active {
  color: var(--dress-tab-bar-accent, var(--accent-color));
}

.home-tab-bar__item--active .home-tab-bar__glyph,
.home-tab-bar__item--record.home-tab-bar__item--active .home-tab-bar__glyph {
  background: var(--dress-tab-bar-accent, var(--accent-color));
  color: var(--dress-tab-bar-on-accent, var(--on-accent-color));
}

.home-tab-bar__item--record .home-tab-bar__glyph {
  width: clamp(29px, 7.3vw, 34px);
  height: clamp(29px, 7.3vw, 34px);
  border-radius: var(--radius-pill);
}

.home-tab-bar__item--record:not(.home-tab-bar__item--active) .home-tab-bar__glyph {
  border: 1px solid var(--dress-tab-bar-accent, var(--accent-color));
  background: var(--dress-tab-bar-background, var(--surface-color));
  color: var(--dress-tab-bar-emphasis, var(--dress-tab-bar-accent, var(--accent-color)));
}

.home-tab-bar__item:focus-visible {
  outline: 2px solid currentColor;
  outline-offset: -3px;
}

/* #ifdef H5 */
@media screen and (min-width: 600px) and (max-height: 500px) and (orientation: landscape) {
  .home-tab-bar__inner {
    height: 64px;
  }

  .home-tab-bar__glyph,
  .home-tab-bar__item--record .home-tab-bar__glyph {
    width: 36px;
    height: 36px;
    border-radius: 12px;
    font-size: 20px;
    transform: none;
  }

}
/* #endif */
@media print {
  .home-tab-bar { display: none; }
}
</style>
