<template>
  <view
    v-if="labels.length"
    class="reading-labels"
    role="group"
    :aria-label="description"
  >
    <template v-for="badge in labels">
      <text
        v-if="badge.kind === 'inferred' && !passive"
        :key="badge.label"
        class="reading-stratum"
        :class="['reading-stratum--' + badge.kind,
                 { 'reading-stratum--wide': badge.label.length > 1 }]"
        role="button"
        tabindex="0"
        :aria-label="badge.description"
        :title="badge.description"
        @tap.stop="explainInferredBadge"
        @click.stop="explainInferredBadge"
        @keydown.enter.stop.prevent="explainInferredBadge"
        @keydown.space.stop.prevent="explainInferredBadge"
      >
        {{ badge.label }}
      </text>
      <text
        v-else
        :key="badge.label"
        class="reading-stratum"
        :class="['reading-stratum--' + badge.kind,
                 { 'reading-stratum--wide': badge.label.length > 1 }]"
        :aria-label="badge.description"
        :title="badge.description"
      >
        {{ badge.label }}
      </text>
    </template>
  </view>
</template>

<script>
import { notify } from '@/services/feedback';

const INFERRED_HINT_TITLE = '「推」为按音系规律推算，暂缺当地实录';
const INFERRED_HINT_LOCK_MS = 120;

const LABELS = new Map([
  ['colloquial', '白'], ['白读', '白'], ['白', '白'],
  ['literary', '文'], ['文读', '文'], ['文', '文'],
  ['both', '文白'], ['文白', '文白'], ['文白同读', '文白'],
  ['推', '推'], ['sandhi', '连'], ['loan', '训'], ['训读', '训'], ['训', '训'],
  ['借读', '借'], ['借', '借'],
]);

const KINDS = {
  白: 'colloquial', 文: 'literary', 推: 'inferred', 训: 'loan', 借: 'loan',
};
const DESCRIPTIONS = {
  文: '文读',
  白: '白读',
  文白: '文白同读',
  连: '连读变调',
  推: '按口音规律推读',
  训: '训读 · 借义读本音',
  借: '借读',
};

function safeNotify(options) {
  try {
    notify(options);
  } catch {
    // Ignore missing native toast bindings in isolated unit tests.
  }
}

export function stratumDescription(stratum) {
  return DESCRIPTIONS[LABELS.get(stratum)] || '';
}

export default {
  props: {
    stratum: { type: String, default: '' },
    inferred: Boolean,
    passive: Boolean,
  },
  data() {
    return {
      lastInferredHintAt: null,
    };
  },
  computed: {
    labels() {
      const label = LABELS.get(this.stratum);
      const tags = label ? [label] : [];
      if (this.inferred && label !== '推') tags.push('推');
      return tags.map((item) => ({
        label: item, kind: KINDS[item] || 'other', description: DESCRIPTIONS[item] || item,
      }));
    },
    description() { return this.labels.map((item) => item.description).join('，'); },
  },
  methods: {
    explainInferredBadge(event) {
      event?.stopPropagation?.();
      event?.preventDefault?.();
      if (event?.repeat) return;
      const now = Date.now();
      if (this.lastInferredHintAt !== null
        && now >= this.lastInferredHintAt
        && now - this.lastInferredHintAt < INFERRED_HINT_LOCK_MS) {
        return;
      }
      this.lastInferredHintAt = now;
      safeNotify({ title: INFERRED_HINT_TITLE, duration: 2200 });
    },
  },
};
</script>

<style scoped>
.reading-labels {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 3px;
  vertical-align: middle;
}
.reading-stratum {
  display: inline-flex;
  box-sizing: border-box;
  flex: none;
  align-items: center;
  justify-content: center;
  width: 14px;
  height: 14px;
  border: 1px solid var(--border-color);
  border-radius: 999px;
  color: var(--text-secondary-color);
  font-family: system-ui, 'PingFang SC', sans-serif;
  font-size: 10px;
  font-style: normal;
  font-weight: 600;
  line-height: 1;
  letter-spacing: normal;
  white-space: nowrap;
}
.reading-stratum--wide { width: auto; padding: 0 2px; }
.reading-stratum--literary {
  border-radius: 3px;
  border-color: currentColor;
  color: var(--gilt-color);
}
.reading-stratum--loan { border: 1px dashed var(--muted-color); }
.reading-stratum--inferred {
  color: var(--text-color);
  cursor: pointer;
}
.reading-stratum--inferred:focus-visible {
  outline: 2px solid var(--accent-color);
  outline-offset: 1px;
}
</style>
