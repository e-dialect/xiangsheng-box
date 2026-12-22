<template>
  <view
    v-if="labels.length"
    class="reading-labels"
    :class="{ 'reading-labels--micro': variant === 'micro-seal' }"
    role="group"
    :aria-label="description"
  >
    <text
      v-for="badge in labels"
      :key="badge.label"
      class="reading-stratum"
      :class="['reading-stratum--' + badge.kind,
               { 'reading-stratum--wide': badge.label.length > 1 }]"
      :aria-label="badge.description"
      :title="badge.description"
    >
      {{ badge.label }}
    </text>
  </view>
</template>

<script>
const LABELS = new Map([
  ['colloquial', '白'], ['白读', '白'], ['白', '白'],
  ['literary', '文'], ['文读', '文'], ['文', '文'],
  ['both', '文白'], ['文白', '文白'], ['文白同读', '文白'],
  ['推', '推'], ['sandhi', '连读'], ['loan', '训读'], ['训读', '训读'],
]);

const KINDS = { 白: 'colloquial', 文: 'literary', 推: 'inferred' };
const DESCRIPTIONS = {
  文: '文读',
  白: '白读',
  文白: '文白同读',
  连读: '连读变调',
  推: '按口音规律推读',
  训读: '训读 · 借义读本音',
};

export default {
  props: {
    stratum: { type: String, default: '' },
    variant: { type: String, default: '' },
    inferred: Boolean,
  },
  computed: {
    labels() {
      const label = LABELS.get(this.stratum);
      const tags = label ? [label] : [];
      if (this.inferred && label !== '推') tags.push('推');
      return tags.map((item) => ({
        label: this.variant === 'micro-seal' && item === '训读' ? '训' : item,
        kind: KINDS[item] || 'other',
        description: DESCRIPTIONS[item] || item,
      }));
    },
    description() { return this.labels.map((item) => item.description).join('，'); },
  },
};
</script>

<style scoped>
.reading-labels {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 3px;
  min-height: 1.48em;
  font-size: var(--font-size-xs, 12px);
  vertical-align: middle;
}
.reading-stratum {
  display: inline-flex;
  box-sizing: border-box;
  flex: none;
  align-items: center;
  justify-content: center;
  min-width: 1.48em;
  height: 1.48em;
  margin-top: 2px;
  border: 1px solid transparent;
  border-radius: 0.27em;
  background-color: var(--accent-subtle-color);
  color: var(--accent-color);
  font-family: system-ui, 'PingFang SC', sans-serif;
  font-size: var(--font-size-xs, 12px);
  font-style: normal;
  font-weight: 650;
  line-height: 1;
  letter-spacing: normal;
  white-space: nowrap;
  vertical-align: top;
}
.reading-stratum--wide { padding: 0 0.22em; }
.reading-stratum--literary {
  color: var(--reading-literary-color, var(--on-accent-color));
  background: var(--reading-literary-bg, var(--accent-color));
}
.reading-stratum--colloquial {
  color: var(--reading-colloquial-color, var(--accent-color));
  background: var(--reading-colloquial-bg, var(--accent-subtle-color));
  border-color: currentColor;
}
.reading-stratum--inferred {
  color: var(--reading-inferred-color, var(--text-color));
  background: var(--reading-inferred-bg, var(--surface-color));
}
.reading-labels--micro { min-height: 13px; }
.reading-labels--micro .reading-stratum {
  min-width: 13px;
  height: 13px;
  padding: 0;
  margin: 0;
  font-size: 11px;
  border: 1px solid currentColor;
  border-radius: 2px;
  color: var(--text-secondary-color);
  background: transparent;
}
.reading-labels--micro .reading-stratum--literary { color: var(--gilt-color, var(--accent-color)); }
.reading-labels--micro .reading-stratum--other { border-style: dashed; border-radius: 50%; }
</style>
