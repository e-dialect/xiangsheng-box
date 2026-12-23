<template>
  <view class="xray">
    <view class="xray-line">
      <text>{{ column.char }} · 单字本音 {{ column.citation || '待补' }}</text>
      <ReadingStratumBadge :stratum="column.mark" />
      <text v-if="column.toneClass">
        {{ column.toneClass }}
      </text>
      <InlinePhonetic
        v-if="clip"
        ref="player"
        :label="column.char + '单字本音'"
        :recording-id="clip.id"
        source-type="human"
        icon-only
      />
      <text v-if="column.note">
        → {{ column.note }}
      </text>
      <text>→ 词内实读 {{ column.surface || '待补' }}</text>
    </view>
    <BaseButton
      variant="text"
      size="extra-small"
      :text="'查含「' + column.char + '」的词'"
      @click="lookup"
    />
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import { openPage, ROUTES } from '@/services/navigation';
import { publicRecordingAvailable } from '@/services/sharedRecording';
import { isPublicWordRecording } from '@/utils/entryPhoneticGrouper';
import InlinePhonetic from './InlinePhonetic.vue';
import ReadingStratumBadge from './ReadingStratumBadge.vue';

export default {
  components: { BaseButton, InlinePhonetic, ReadingStratumBadge },
  props: { column: { type: Object, required: true } },
  computed: {
    clip() {
      const row = this.column.citationClip;
      return row && !row.is_test && isPublicWordRecording(row)
        && publicRecordingAvailable(row, row.id) ? row : null;
    },
  },
  methods: {
    stopPlayback() { this.$refs.player?.stopPlayback(); },
    lookup() {
      this.stopPlayback();
      openPage(ROUTES.search, { keywords: this.column.char });
    },
  },
};
</script>

<style scoped>
.xray {
  background: var(--surface-color);
  border-inline-start: 2px solid var(--accent-color);
  text-align: start;
  overflow-wrap: anywhere;
  padding: 6px 10px;
  color: var(--text-color);
  font-size: var(--font-size-sm);
  line-height: 1.6;
  animation: xray-rise 160ms ease-out;
}
.xray-line { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 8px; }
@keyframes xray-rise { from { opacity: 0; transform: translateY(-4px); } }
@media (prefers-reduced-motion: reduce) { .xray { animation: none; } }
/* #ifdef H5 */
@media (prefers-reduced-motion: no-preference) {
  .xray { animation: reveal-syllable 160ms ease-out; }
}
@keyframes reveal-syllable {
  from { opacity: 0; transform: translateY(-5px); }
  to { opacity: 1; transform: translateY(0); }
}
/* #endif */
</style>
