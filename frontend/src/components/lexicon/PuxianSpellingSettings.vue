<template>
  <view
    v-if="available"
    class="spelling-card"
  >
    <view class="spelling-card__header">
      <text class="spelling-card__title">
        莆仙话拼音
      </text>
      <BaseButton
        variant="ghost"
        size="small"
        text="拼音表"
        icon="sound"
        aria-label="打开莆仙话拼音表，试听声母、韵母、声调"
        @click="openTable"
      />
    </view>
    <view
      class="spelling-card__options"
      role="group"
      aria-label="莆仙话各口音的拼音显示"
    >
      <BaseButton
        v-for="item in choices"
        :key="item.value"
        :text="item.label"
        :variant="active === item.value ? 'primary' : 'light'"
        :aria-pressed="String(item.value === active)"
        size="small"
        @click="select(item.value)"
      />
    </view>
    <text class="spelling-card__note">
      {{ explanation }}
    </text>
    <text
      v-if="temporary"
      class="spelling-card__note"
      role="alert"
    >
      设备未能保存设置，本次浏览仍可使用。
    </text>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import { isHinghwaDialect } from '@/utils/dialectTree';
import { productProfile } from '@/services/productProfile';
import { openPage, ROUTES } from '@/services/navigation';
import { puxianSpelling, setPuxianSpelling, spellingOptions } from '@/services/puxianSpelling';

export default {
  components: { BaseButton },
  data: () => ({ choices: spellingOptions, temporary: false }),
  computed: {
    available() {
      const scope = productProfile.default_dialect;
      return !scope || scope === 'all' || isHinghwaDialect(scope);
    },
    active() { return puxianSpelling(); },
    explanation() {
      const choice = this.choices.find(({ value }) => value === this.active);
      return choice.description + (choice.value !== 'default' ? '缺少对应标音时沿用默认拼音。' : '');
    },
  },
  methods: {
    openTable() { openPage(ROUTES.phonologyFilter, { tool: 'pinyin', dialect: '闽.莆仙' }); },
    select(value) { this.temporary = !setPuxianSpelling(value); },
  },
};
</script>

<style scoped>
.spelling-card {
  padding: var(--space-3) var(--space-4);
  border: 1px solid var(--border-color);
  background: var(--surface-color);
  border-radius: var(--radius-lg);
}
.spelling-card__header, .spelling-card__options {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
}
.spelling-card__header { justify-content: space-between; margin-bottom: 10px; }
.spelling-card__title { color: var(--text-color); font-weight: 700; }
.spelling-card :deep(.base-button) { margin: 0; }
.spelling-card__note {
  display: block;
  margin-top: 10px;
  font-size: var(--font-size-sm);
  color: var(--text-secondary-color);
  line-height: 1.6;
}
</style>
