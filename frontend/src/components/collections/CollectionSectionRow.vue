<template>
  <view
    class="directory-row"
    :class="{ 'directory-row--selected': selected }"
  >
    <view
      class="directory-row__open"
      tabindex="0"
      role="button"
      :aria-label="label"
      :aria-pressed="selectable ? String(selected) : undefined"
      @click="$emit('select', section.id)"
      @keydown.enter.space.stop.prevent="$emit('select', section.id)"
    >
      <view class="directory-row__head">
        <text class="directory-row__word">
          {{ title }}
        </text>
        <WritingHint :entry="section.entry" />
        <CollectionPublicationTag :label="publicationLabel(section)" />
        <text
          v-if="section.recording_count"
          class="box-note"
        >
          {{ section.recording_count }} 段录音
        </text>
      </view>
      <text
        v-if="section.entry.summary && title !== section.entry.summary"
        class="box-note"
      >
        {{ section.entry.summary }}
      </text>
    </view>
    <view
      v-if="sample"
      class="directory-row__audio"
      @click.stop
      @keydown.stop
    >
      <InlinePhonetic
        ref="player"
        :label="title"
        :recording-id="sample.recording.id"
        icon-only
      />
    </view>
  </view>
</template>
<script>
import WritingHint from '@/components/lexicon/WritingHint.vue';
import InlinePhonetic from '@/components/lexicon/InlinePhonetic.vue';
import { entryTitle } from '@/services/entryRecording';
import CollectionPublicationTag from './CollectionPublicationTag.vue';
import { publicationLabel, publicationState } from './publication';

export default {
  components: { CollectionPublicationTag, InlinePhonetic, WritingHint },
  props: {
    section: { type: Object, required: true },
    label: { type: String, required: true },
    selected: Boolean,
    selectable: Boolean,
  },
  emits: ['select'],
  computed: {
    title() { return entryTitle(this.section.entry); },
    sample() {
      // Restricted clips keep their authenticated player in the reader.
      return this.section.recordings?.find((row) => !row.needs_review
        && row.recording?.id && row.recording.visibility !== false
        && publicationState(row) === 'public');
    },
  },
  methods: {
    publicationLabel,
    stopPlayback() { this.$refs.player?.stopPlayback?.(); },
  },
};
</script>
<style scoped>
.directory-row {
  display: flex;
  min-width: 0;
  align-items: center;
  border-radius: var(--radius-md);
  color: var(--text-color);
}
.directory-row--selected, .directory-row:hover { background: var(--accent-subtle-color); }
.directory-row--selected { box-shadow: inset 3px 0 0 var(--accent-color); }
.directory-row__open {
  flex: 1;
  min-width: 0;
  cursor: pointer;
  display: grid;
  gap: 4px;
  padding: var(--space-3);
  overflow-wrap: anywhere;
}
.directory-row__open:focus-visible {
  outline: 2px solid var(--accent-color);
  outline-offset: -2px;
}
.directory-row__head { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-2); }
.directory-row__word {
  font: 700 var(--font-size-lg)/1.45 'Box Rare Han', 'Songti SC', STSong, serif;
}
.directory-row__audio { flex: none; padding-inline-end: var(--space-2); }
.box-note { color: var(--text-secondary-color); font-size: var(--font-size-sm); line-height: 1.5; }
</style>
