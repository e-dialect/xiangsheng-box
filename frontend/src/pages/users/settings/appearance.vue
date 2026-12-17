<template>
  <PageShell
    title="外观设置"
    :back-fallback="ROUTES.mine"
  >
    <view class="appearance-settings">
      <QuickAppearance />
      <text class="appearance-note">
        外观偏好保存在此设备。
      </text>
      <view
        class="reading-layout"
        role="group"
        aria-label="阅读布局"
      >
        <view class="reading-layout__heading">
          <text>阅读布局</text>
          <text class="appearance-note">
            当前 {{ layoutState.width }} px · {{ layoutState.isSplitView ? '双栏' : '单栏' }}
          </text>
        </view>
        <view class="reading-layout__options">
          <BaseButton
            v-for="mode in choices"
            :key="mode.key"
            :text="mode.label"
            :variant="mode.key === layoutState.mode ? 'primary' : 'light'"
            :aria-pressed="String(mode.key === layoutState.mode)"
            :aria-label="'阅读布局，' + mode.label"
            @click="chooseLayout(mode.key)"
          />
        </view>
        <text
          v-if="layoutState.mode === 'split' && !layoutState.isSplitView"
          class="appearance-note"
        >
          展开屏幕后启用双栏
        </text>
      </view>
      <PuxianSpellingSettings />
      <view class="theme-link">
        <t-cell
          title="主题中心"
          :description="`当前主题 · ${themeLabel}`"
          arrow
          hover
          :bordered="false"
          role="button"
          tabindex="0"
          :aria-label="`打开主题中心，当前主题 ${themeLabel}`"
          @click="openThemes"
          @keydown.enter.space.prevent="openThemes"
        />
      </view>
      <BaseButton
        block
        text="完成"
        @click="finish"
      />
    </view>
  </PageShell>
</template>

<script>
import TCell from '@tdesign/uniapp/cell/cell.vue';
import BaseButton from '@/components/BaseButton.vue';
import PuxianSpellingSettings from '@/components/lexicon/PuxianSpellingSettings.vue';
import PageShell from '@/components/PageShell.vue';
import QuickAppearance from '@/components/QuickAppearance.vue';
import { goBack, goThemeCenter, ROUTES } from '@/services/navigation';
import { layoutState, LAYOUT_CHOICES, setLayoutMode } from '@/services/layoutState';
import { getActiveTheme } from '@/services/themeCenter';

export default {
  components: {
    BaseButton, PageShell, QuickAppearance, PuxianSpellingSettings, TCell,
  },
  data() {
    return {
      ROUTES, themeLabel: getActiveTheme().name, layoutState, choices: LAYOUT_CHOICES,
    };
  },
  onShow() { this.themeLabel = getActiveTheme().name; },
  methods: {
    chooseLayout: setLayoutMode,
    openThemes() { goThemeCenter(); },
    finish() { goBack(ROUTES.mine); },
  },
};
</script>

<style scoped>
.appearance-settings {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-4);
  max-width: 36rem;
  margin-inline: auto;
}
.appearance-note {
  font-size: var(--font-size-sm);
  color: var(--text-secondary-color);
  line-height: 1.6;
}
.reading-layout {
  display: grid;
  gap: 12px;
  padding: 14px;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
}
.reading-layout__heading { display: flex; align-items: center; justify-content: space-between; }
.reading-layout__options {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 6px;
}
.theme-link {
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
  overflow: hidden;
}
.theme-link :deep(.t-cell) { background: transparent; }
.theme-link :deep(.t-cell:focus-visible) {
  outline: 2px solid var(--accent-color);
  outline-offset: -3px;
}
</style>
