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
  data() {
    const initial = puxianSpelling();
    return {
      previousScheme: initial === 'contour' ? 'contour' : 'default',
    };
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
        ? '当前显示平话字，切回莆仙话拼音'
        : '切换为莆仙话平话字（拼音 ⇄ 平话字）';
    },
  },
  watch: {
    activeScheme(next) {
      if (next && next !== 'buc') {
        this.previousScheme = next === 'contour' ? 'contour' : 'default';
      }
    },
  },
  methods: {
    toggle() {
      if (this.isBuc) {
        const target = this.previousScheme === 'contour' ? 'contour' : 'default';
        setPuxianSpelling(target);
        return;
      }
      this.previousScheme = this.activeScheme === 'contour' ? 'contour' : 'default';
      setPuxianSpelling('buc');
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
