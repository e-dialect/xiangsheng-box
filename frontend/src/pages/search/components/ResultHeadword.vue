<template>
  <UniversalLexiconRow class="result-word">
    <view
      class="result-word__detail"
      :role="detailLabel ? 'link' : undefined"
      :tabindex="detailLabel ? 0 : undefined"
      :aria-label="detailLabel || undefined"
      :aria-describedby="descriptionId || undefined"
      @keydown.enter.space="openFromKeyboard"
    >
      <view class="result-word__heading">
        <ReadingHeadword
          :entry="presentation"
          :variant="variant"
          :projection="projection"
          :stratum="group?.stratum"
          :stratum-conflict="group?.stratumConflict"
          :writing="writing"
          compact
          hide-source
          hide-attribution
        />
        <WritingHint :entry="entry" />
      </view>
      <text
        v-if="attestedIpa"
        class="result-word__ipa"
      >
        {{ attestedIpa }}
      </text>
    </view>
    <text
      v-if="location"
      class="result-word__location"
    >
      {{ location }}
    </text>
    <template #actions>
      <view
        v-if="!projection?.inferred && (clip || speech)"
        class="result-word__play"
        @click.stop
        @tap.stop
        @keydown.stop
      >
        <InlinePhonetic
          :label="writing + ' ' + (variant?.plan_romanization || '')"
          :recording-id="clip?.id"
          :recording-count="clips.length"
          :tts-payload="speech"
          icon-only
          size="sm"
        />
      </view>
    </template>
  </UniversalLexiconRow>
</template>

<script>
import WritingHint from '@/components/lexicon/WritingHint.vue';
import UniversalLexiconRow from '@/components/lexicon/UniversalLexiconRow.vue';
import { formatIpa } from '@/utils/phoneticFormat';
import InlinePhonetic from '@/components/lexicon/InlinePhonetic.vue';
import ReadingHeadword from '@/components/lexicon/ReadingHeadword.vue';
import { citationSpeechPayload, groupEntryPhonetics } from '@/utils/entryPhoneticGrouper';
import { CITY_DIALECT } from '@/services/citySpeech';

export default {
  components: {
    UniversalLexiconRow, InlinePhonetic, ReadingHeadword, WritingHint,
  },
  props: {
    entry: { type: Object, required: true },
    variant: { type: Object, default: null },
    projection: { type: Object, default: null },
    writing: { type: String, required: true },
    location: { type: String, default: '' },
    allowSpeech: Boolean,
    detailLabel: { type: String, default: '' },
    descriptionId: { type: String, default: '' },
  },
  emits: ['open'],
  computed: {
    attestedIpa() {
      const reading = this.variant;
      if (this.projection?.inferred || !reading?.ipa || reading.status !== 'reviewed'
        || reading.questionable || reading.inferred || /推导|推测|拟音|待核|未核/u.test(reading.plan_note || '')) {
        return '';
      }
      const ipa = formatIpa(reading.ipa);
      return ipa === formatIpa(reading.plan_romanization || reading.romanization) ? '' : ipa;
    },
    presentation() {
      const { plan_version: version, plan_romanization: spelling } = this.variant || {};
      return { ...this.entry, planView: Boolean(version || spelling) };
    },
    group() {
      const id = this.variant?.id;
      const { display_writing: writing } = this.entry;
      if (id == null || this.projection?.inferred || (writing && writing !== this.writing)) {
        return null;
      }
      return groupEntryPhonetics(this.presentation, { recordings: this.entry.public_recordings })
        .find((row) => row.variant?.id != null && String(row.variant.id) === String(id));
    },
    clips() { return this.group?.recordings || []; },
    clip() { return this.clips[0]; },
    speech() {
      if (this.clip || !this.allowSpeech
        || this.variant?.dialect?.qualified_code !== CITY_DIALECT) return null;
      return citationSpeechPayload(this.variant, this.writing, CITY_DIALECT);
    },
  },
  methods: {
    openFromKeyboard(event) {
      if (!this.detailLabel || event.repeat) return;
      event.preventDefault?.();
      event.stopPropagation?.();
      this.$emit('open');
    },
  },
};
</script>

<style scoped>
.result-word {
  display: flex;
  vertical-align: middle;
  min-width: 0;
  max-width: 100%;
  align-items: center;
  gap: 4px;
}
.result-word__detail {
  display: flex;
  flex-wrap: wrap;
  gap: 4px;
  align-items: baseline;
  flex: 1 1 6rem;
  min-width: 0;
}
.result-word__heading {
  display: flex;
  align-items: flex-end;
  gap: 4px;
  min-width: 0;
  max-width: 100%;
}
.result-word__heading :deep(.headword) { flex-shrink: 0; }
.result-word__ipa {
  font: 400 13px/1.5 var(--font-mono, monospace);
  color: var(--text-secondary-color);
  overflow-wrap: anywhere;
  white-space: normal;
}
.result-word__location {
  max-width: 34%;
  padding: 3px 7px;
  border-radius: var(--radius-sm);
  color: var(--text-secondary-color);
  background: var(--page-color);
  font-size: var(--font-size-xs);
  line-height: 1.5;
  overflow-wrap: anywhere;
  text-align: center;
}
.result-word__play { flex: none; }
.result-word__detail:focus-visible {
  outline: 2px solid var(--accent-color);
  border-radius: var(--radius-sm);
}
</style>
