<template>
  <view
    v-if="available"
    class="puxian-spelling-toggle"
  >
    <BaseButton
      class="puxian-spelling-toggle__button"
      size="extra-small"
      variant="ghost"
      shape="round"
      :text="buttonText"
      :aria-label="ariaLabel"
      :aria-pressed="String(isBuc)"
      @click="toggle"
    />
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import {
  alternateSpelling,
  previousPuxianSpelling,
  puxianSpelling,
  setPuxianSpelling,
} from '@/services/puxianSpelling';

export function canUsePuxianBuc(writing, variants) {
  if (!writing || !variants) return false;
  const list = Array.isArray(variants) ? variants : [variants];
  return list.some(
    (item) => item && !item.inferred && Boolean(alternateSpelling(writing, item, 'buc')?.text),
  );
}

export default {
  name: 'PuxianSpellingToggle',
  components: { BaseButton },
  props: {
    writing: { type: String, default: '' },
    variants: {
      type: [Array, Object],
      default: () => [],
    },
  },
  computed: {
    activeScheme() {
      return puxianSpelling();
    },
    isBuc() {
      return this.activeScheme === 'buc';
    },
    available() {
      return canUsePuxianBuc(this.writing, this.variants);
    },
    buttonText() {
      return this.isBuc ? '平话字 · 切回拼音' : '拼音 ⇄ 平话字';
    },
    ariaLabel() {
      return this.isBuc
        ? '全局首选标音为平话字，切回莆仙话拼音'
        : '将全局首选标音切换为莆仙话平话字（拼音 ⇄ 平话字）';
    },
  },
  methods: {
    toggle() {
      setPuxianSpelling(this.isBuc ? previousPuxianSpelling() : 'buc');
    },
  },
};
</script>

<style scoped>
.puxian-spelling-toggle {
  display: inline-flex;
  align-items: center;
  flex: none;
  flex-shrink: 0;
  white-space: nowrap;
}
.puxian-spelling-toggle :deep(.base-button) {
  margin: 0;
  white-space: nowrap;
}
</style>
