<template>
  <view class="article-word">
    <BaseButton
      size="extra-small"
      variant="text"
      :text="label"
      :aria-label="'查看词条 ' + label"
      @click="$emit('preview', entryId)"
    />
    <BaseButton
      v-if="playable"
      size="extra-small"
      variant="ghost"
      toolbar
      :aria-pressed="String(playing)"
      :icon="playing ? 'stop-circle' : 'voice-human'"
      :aria-label="action"
      :title="action"
      @click="toggle"
    />
  </view>
</template>
<script>
import BaseButton from '@/components/BaseButton.vue';
import audioPlayer from '@/services/audioPlayer';
import { notify } from '@/services/feedback';

let sequence = 0;
export default {
  components: { BaseButton },
  props: {
    entryId: { type: String, required: true },
    label: { type: String, required: true },
    playable: Boolean,
  },
  emits: ['preview', 'unavailable'],
  data() {
    sequence += 1;
    return { uid: `article-word-${sequence}`, playing: false };
  },
  computed: {
    action() { return `${this.playing ? '停止' : '试听'} ${this.label}`; },
  },
  watch: {
    playable(value) { if (!value) audioPlayer.stop(this.uid); },
  },
  mounted() {
    this.unsubscribe = audioPlayer.subscribe((state) => { this.playing = state.uid === this.uid; });
  },
  beforeUnmount() { this.unsubscribe?.(); audioPlayer.stop(this.uid); },
  methods: {
    toggle() {
      if (!this.playable) return;
      audioPlayer.togglePlay(this.uid, { articleEntryId: this.entryId }, (error) => {
        this.$emit('unavailable', this.entryId);
        notify({ title: error?.message || '暂无可播放的录音' });
      });
    },
  },
};
</script>
<style scoped>
.article-word { display: inline-flex; vertical-align: middle;
  align-items: center; gap: var(--space-1); }
</style>
