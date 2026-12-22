<template>
  <view class="lexicon-row">
    <view class="lexicon-row__body">
      <view class="lexicon-row__heading">
        <slot>
          <text
            v-if="writing"
            class="lexicon-row__word"
          >
            {{ writing }}
          </text>
          <text v-if="spelling">
            {{ formatSpelling(spelling) }}
          </text>
          <text
            v-if="ipa && formatIpa(ipa) !== formatIpa(spelling)"
            class="lexicon-row__ipa"
          >
            {{ formatIpa(ipa) }}
          </text>
          <ReadingStratumBadge
            v-if="stratum && !['loan', '训读', '训'].includes(stratum)"
            :stratum="stratum"
          />
        </slot>
      </view>
      <view
        v-if="summary || $slots.summary"
        class="lexicon-row__summary"
      >
        <slot name="summary">
          {{ summary }}
        </slot>
      </view>
    </view>
    <view
      v-if="$slots.actions"
      class="lexicon-row__actions"
      @tap.stop
      @click.stop
      @keydown.stop
    >
      <slot name="actions" />
    </view>
  </view>
</template>

<script>
import { formatIpa, formatSpelling } from '@/utils/phoneticFormat';
import ReadingStratumBadge from './ReadingStratumBadge.vue';

// Slots keep the caller's actual play / record / review permissions intact.
export default {
  components: { ReadingStratumBadge },
  props: {
    writing: { type: String, default: '' },
    spelling: { type: String, default: '' },
    ipa: { type: String, default: '' },
    stratum: { type: String, default: '' },
    summary: { type: String, default: '' },
  },
  methods: { formatIpa, formatSpelling },
};
</script>

<style scoped>
.lexicon-row {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  box-sizing: border-box;
  gap: 4px var(--space-2);
  max-width: 100%;
  min-width: 0;
  line-height: 1.4;
  white-space: normal;
  overflow-wrap: anywhere;
}
.lexicon-row__body { flex: 1 1 8rem; min-width: 0; }
.lexicon-row__heading, .lexicon-row__actions {
  display: flex;
  gap: 3px 6px;
  flex-wrap: wrap;
  align-items: center;
  min-width: 0;
  max-width: 100%;
}
.lexicon-row__heading { color: var(--text-color); }
.lexicon-row__word { font: 600 20px/1.2 var(--font-serif, serif); }
.lexicon-row__summary, .lexicon-row__ipa {
  font-size: var(--font-size-sm);
  color: var(--text-secondary-color);
}
.lexicon-row__ipa { font-family: var(--font-mono, monospace); user-select: text; }
.lexicon-row__summary { margin-top: 3px; }
.lexicon-row__actions { justify-content: flex-end; margin-inline-start: auto; }
</style>
