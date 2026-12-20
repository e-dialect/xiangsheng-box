<template>
  <view
    class="kinship-term"
    :class="{ 'kinship-term--linked': term.entry_id || (term.sense_id && term.sense_entry_id) }"
    @click.self="openTerm"
  >
    <CompactReadings
      v-if="sounds.length"
      ref="readings"
      :sounds="sounds"
      :detailed="!compact"
      @open="openTerm"
    />
    <text
      v-if="!sounds.length && term.status !== 'rolePending'"
      class="kinship-term__label"
      @click="openTerm"
    >
      {{ term.text }}
    </text>
    <text
      v-if="term.status === 'rolePending'"
      class="kinship-term__note"
      @click="openTerm"
    >
      方言称谓待核定
    </text>
    <text
      v-else-if="term.status === 'missingWord'"
      class="kinship-term__note"
      @click="openTerm"
    >
      {{ term.legacy_mapping_pending ? '旧词条尚未关联到当前词库。' : '读音待核' }}
    </text>
    <text
      v-if="term.displayDefinition || term.definition"
      @click="openTerm"
    >
      {{ term.displayDefinition || term.definition }}
    </text>
    <text
      v-if="term.usage && term.usage !== 'unknown'"
      @click="openTerm"
    >
      {{ term.usage }}
    </text>
    <view
      v-if="term.entry_id || term.sense_id || term.recording_id"
      class="kinship-term__actions"
    >
      <BaseButton
        v-if="term.sense_id && term.sense_entry_id"
        size="small"
        variant="ghost"
        text="查看词义"
        @click="openEntrySense"
      />
      <BaseButton
        v-else-if="term.entry_id"
        size="small"
        variant="ghost"
        text="查看词条"
        @click="goEntryDetail(term.entry_id)"
      />
      <BaseButton
        v-if="term.recording_id"
        size="small"
        variant="ghost"
        text="录音详情"
        @click="goRecordingDetail(term.recording_id)"
      />
    </view>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import CompactReadings from '@/components/lexicon/CompactReadings.vue';
import entrySounds from '@/components/lexicon/entrySounds';
import {
  goEntryDetail, goRecordingDetail, openPage, ROUTES,
} from '@/services/navigation';
import { preferredReadings, primaryAccent } from '@/utils/readingPreference';

export default {
  components: { BaseButton, CompactReadings },
  props: {
    term: { type: Object, required: true },
    compact: Boolean,
  },
  computed: {
    variants() {
      return this.term.status === 'bound' ? preferredReadings(this.term) : [];
    },
    sounds() {
      if (!this.variants.length) return [];
      const { term } = this;
      const id = term.sense_entry_id || term.entry_id;
      if (!id) return [];
      const sense = term.sense_entry_id && term.sense_id;
      // A material can reference a recording without asserting a reading.
      // Keep that detail link separate from playback of verified summaries.
      return entrySounds([{
        id,
        display_writing: term.text,
        senses: sense ? [{ id: sense }] : [],
        pronunciation_variants: this.variants,
        public_recordings: term.public_recordings || [],
      }], primaryAccent());
    },
  },
  methods: {
    goEntryDetail,
    goRecordingDetail,
    stopPlayback() {
      this.$refs.readings?.stopPlayback?.();
    },
    openTerm() {
      if (this.term.sense_id && this.term.sense_entry_id) this.openEntrySense();
      else if (this.term.entry_id) goEntryDetail(this.term.entry_id);
    },
    openEntrySense() {
      openPage(ROUTES.entryDetail, { id: this.term.sense_entry_id, sense: this.term.sense_id });
    },
  },
};
</script>

<style scoped>
.kinship-term {
  display: grid;
  min-width: 0;
  gap: var(--space-1);
  line-height: 1.55;
}
.kinship-term--linked { cursor: pointer; }
.kinship-term__label { font-weight: 650; }
.kinship-term__note { color: var(--text-secondary-color); font-size: var(--font-size-sm); }
.kinship-term__actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
}
</style>
