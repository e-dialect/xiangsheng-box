<template>
  <view class="collection-recording">
    <CollectionPublicationTag :label="label" />
    <EntryRecordingCard
      ref="player"
      :compact="compact"
      :community="false"
      concise-context
      :recording="recording"
      @open-entry="$emit('open-entry', $event)"
      @continue="$emit('continue', $event)"
    />
  </view>
</template>

<script>
import EntryRecordingCard from '@/components/EntryRecordingCard.vue';
import CollectionPublicationTag from './CollectionPublicationTag.vue';
import { publicationLabel, publicationState } from './publication';

export default {
  components: { CollectionPublicationTag, EntryRecordingCard },
  props: {
    item: { type: Object, required: true },
    compact: Boolean,
  },
  emits: ['open-entry', 'continue'],
  computed: {
    label() { return publicationLabel(this.item); },
    recording() {
      const record = this.item.recording || this.item;
      // The collection label replaces the card's legacy workflow text. Keep
      // the source intact and never fall back to a URL for restricted audio.
      if (publicationState(this.item) !== 'public') {
        return {
          ...record, visibility: false, status: undefined, audio_url: '',
        };
      }
      return record;
    },
  },
  methods: {
    stopPlayback() { this.$refs.player?.stopPlayback?.(); },
  },
};
</script>

<style scoped>
.collection-recording {
  display: grid;
  min-width: 0;
  gap: var(--space-1);
}
</style>
