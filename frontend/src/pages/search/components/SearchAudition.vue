<template>
  <view
    class="search-audition"
    @tap.stop
    @click.stop
    @keydown.stop
  >
    <InlinePhonetic
      v-if="clip || speech"
      :label="label"
      :recording-id="clip?.id"
      :tts-payload="speech"
      size="sm"
      icon-only
      @availability="available = $event"
    />
    <text v-if="!clip && !speech">
      暂无试听
    </text>
    <text v-else-if="available === false">
      试听暂不可用
    </text>
    <text v-else-if="available === null">
      核验中
    </text>
  </view>
</template>

<script>
import InlinePhonetic from '@/components/lexicon/InlinePhonetic.vue';
import { citationSpeechPayload } from '@/utils/entryPhoneticGrouper';
import { CITY_DIALECT } from '@/services/citySpeech';

export default {
  components: { InlinePhonetic },
  props: {
    writing: { type: String, required: true },
    variant: { type: Object, default: null },
    projection: { type: Object, default: null },
    group: { type: Object, default: null },
    allowSpeech: Boolean,
  },
  data: () => ({ available: null }),
  computed: {
    label() {
      const { projection, variant } = this;
      return [this.writing, projection?.inferred ? projection.spelling : variant?.plan_romanization]
        .filter(Boolean).join(' ');
    },
    clip() {
      // A projected reading is never the recording at the source point.
      return this.projection?.inferred ? null : this.group?.recordings?.[0];
    },
    speech() {
      if (this.projection?.inferred) return this.projection.speech || null;
      if (this.clip || !this.allowSpeech || !this.group || this.group.stratumConflict
        || this.variant?.inferred || this.variant?.questionable
        || (this.variant?.dialect || this.variant?.region)?.qualified_code !== CITY_DIALECT) {
        return null;
      }
      return citationSpeechPayload(this.variant, this.writing, CITY_DIALECT);
    },
  },
};
</script>

<style scoped>
.search-audition {
  display: flex;
  align-items: center;
  justify-content: center;
  gap: 3px;
  min-width: 44px;
  min-height: 44px;
  max-width: 6em;
  text-align: center;
  color: var(--text-secondary-color);
  font-size: var(--font-size-xs);
  overflow-wrap: anywhere;
}
.search-audition :deep(.phonetic__icon) { min-width: 44px; min-height: 44px; }
</style>
