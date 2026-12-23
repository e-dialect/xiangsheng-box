<template>
  <view
    v-if="hasRecording"
    class="accent-recordings"
    :class="{ 'accent-recordings--inline': compact }"
    role="group"
    :aria-label="groupLabel"
  >
    <view
      v-if="!compact"
      class="accent-recordings__summary"
    >
      <text class="accent-recordings__title">
        真人录音
      </text>
      <text
        v-if="recordingMeta"
        class="accent-recordings__meta"
      >
        {{ recordingMeta }}
      </text>
      <view
        v-if="readingLabel"
        class="accent-recordings__meta"
      >
        <text>投稿标注 </text>
        <ReadingStratumBadge :stratum="readingLabel" />
      </view>
    </view>
    <view class="accent-recordings__actions">
      <BaseButton
        size="small"
        shape="circle"
        :icon="playbackIcon"
        :title="actionLabel(actionText)"
        :aria-label="actionLabel(actionText)"
        :aria-pressed="String(phase === 'loading' || phase === 'playing')"
        :aria-busy="phase === 'loading' ? 'true' : undefined"
        @click="togglePlayback"
      />
      <BaseButton
        v-if="choices.length > 1 && !compact"
        size="small"
        variant="ghost"
        text="换一段"
        :aria-label="actionLabel('换一段录音')"
        @click="playNext"
      />
      <BaseButton
        v-if="!compact"
        size="small"
        variant="ghost"
        icon="chevron-right"
        shape="circle"
        title="录音详情"
        :aria-label="actionLabel('打开录音详情')"
        @click="openDetails"
      />
    </view>
    <view
      class="accent-recordings__status"
      :class="{ 'accent-recordings__status--quiet': phase !== 'failed' && phase !== 'unavailable' }"
      role="status"
      aria-live="polite"
      aria-atomic="true"
    >
      {{ statusText }}
    </view>
  </view>
</template>

<script>
import {
  computed, onBeforeUnmount, onMounted, ref, watch,
} from 'vue';
import { canPlayRecording, forgetUnavailable } from '@/services/playbackAvailability';
import voiceGlyph from '@/components/voiceGlyph';
import ReadingStratumBadge from '@/components/lexicon/ReadingStratumBadge.vue';
import BaseButton from '@/components/BaseButton.vue';
import { getRecording } from '@/services/entryRecording';
import { goRecordingDetail } from '@/services/navigation';
import recordingAudio from '@/services/recordingMedia';
import { recordingReadingLabel } from '@/services/recordingReadingType';
import { onExternalStop, playManaged, stopManagedAudio } from '@/utils/audio';

let activeAccent;

export function stopAccentRecordings() {
  activeAccent?.stop();
}

const STATUS_TEXT = {
  loading: '正在加载录音…',
  playing: '正在播放录音',
  stopped: '已停止播放',
  cancelled: '已取消加载',
  ended: '录音已播完',
  failed: '录音暂时无法播放，可以重试。',
  unavailable: '这段录音目前未开放播放。',
};

export default {
  name: 'AccentRecordings',
  components: { BaseButton, ReadingStratumBadge },
  props: {
    recordings: { type: Array, required: true },
    compact: { type: Boolean, default: false },
    label: { type: String, required: true },
  },
  expose: ['stopPlayback'],
  setup(props) {
    const owner = Symbol('accent-recordings');
    const available = ref([]);
    const choices = computed(() => (
      props.recordings.filter(({ id }) => available.value.includes(id))
    ));
    watch(() => props.recordings.map(({ id }) => id).join(','), async (_, __, invalidate) => {
      let stale = false;
      invalidate(() => { stale = true; });
      available.value = [];
      const ids = props.recordings.map(({ id }) => id);
      const ready = await Promise.all(ids.map(canPlayRecording));
      if (!stale) available.value = ids.filter((id, index) => ready[index]);
    }, { immediate: true });
    const selectedId = ref(null);
    const phase = ref('idle');
    // Playback handles, URLs and downloaded media never go through template data.
    let requestNumber = 0;
    let playbackHandle;
    let releaseMedia;
    let unsubscribeAudio;

    const selected = computed(() => (
      choices.value.find(({ id }) => id === selectedId.value) || choices.value[0]
    ));
    const position = computed(() => choices.value.indexOf(selected.value) + 1);
    const groupLabel = computed(() => [props.label, '真人录音'].filter(Boolean).join(' · '));
    const senseLabel = computed(() => {
      if (!selected.value?.sense_specific) return '';
      const numbers = [...(selected.value.senses || [])].sort((a, b) => a - b);
      return numbers.length ? `义项 ${numbers.join('、')}` : '';
    });
    const readingLabel = computed(() => recordingReadingLabel(selected.value));
    const recordingMeta = computed(() => [
      choices.value.length > 1 ? `${position.value} / ${choices.value.length}` : '',
      senseLabel.value,
    ].filter(Boolean).join(' · '));
    const actionText = computed(() => ({
      loading: '取消加载',
      playing: '停止',
      failed: '重试',
      unavailable: '重试',
    }[phase.value] || (props.compact ? '听真人录音' : '听录音')));
    const statusText = computed(() => {
      const text = STATUS_TEXT[phase.value];
      if (!text || choices.value.length === 1) return text;
      return `第 ${position.value} 段。${text}`;
    });

    function actionLabel(action) {
      const which = choices.value.length > 1 ? `第 ${position.value} 段` : '';
      return [props.label, which, action, senseLabel.value, readingLabel.value].filter(Boolean).join('，');
    }

    function clearPlayback(nextPhase) {
      requestNumber += 1;
      playbackHandle = null;
      if (activeAccent?.owner === owner) activeAccent = undefined;
      releaseMedia?.();
      releaseMedia = null;
      if (['unavailable', 'failed'].includes(nextPhase)) {
        forgetUnavailable({ recordingId: selectedId.value });
        available.value = available.value.filter((id) => id !== selectedId.value);
        selectedId.value = null;
        phase.value = 'idle';
        return;
      }
      phase.value = nextPhase;
    }

    function stopPlayback() {
      const owned = playbackHandle;
      playbackHandle = null;
      if (owned) stopManagedAudio(owned);
      clearPlayback('idle');
    }

    async function startPlayback(id) {
      stopAccentRecordings();
      selectedId.value = id;
      activeAccent = { owner, stop: stopPlayback };
      phase.value = 'loading';
      requestNumber += 1;
      const request = requestNumber;

      try {
        const recording = await getRecording(id);
        if (request !== requestNumber) return;
        if (String(recording?.id) !== String(id)
            || recording.visibility !== true || recording.status !== 'published') {
          clearPlayback('unavailable');
          return;
        }

        let source = String(recording.audio_url || '').trim();
        if (recording.media_id) {
          const audio = await recordingAudio(recording.media_id, { requireLogin: false });
          if (request !== requestNumber) {
            audio.release();
            return;
          }
          releaseMedia = () => audio.release();
          source = audio.source;
        }
        if (!source || source === 'null') {
          clearPlayback('failed');
          return;
        }
        const started = playManaged(source, {
          onEnded() {
            if (request === requestNumber) clearPlayback('ended');
          },
          onError() {
            if (request === requestNumber) clearPlayback('failed');
          },
        });
        if (request !== requestNumber) {
          if (started) stopManagedAudio(started);
          return;
        }
        if (!started) {
          clearPlayback('failed');
          return;
        }
        playbackHandle = started;
        phase.value = 'playing';
      } catch {
        if (request === requestNumber) clearPlayback('failed');
      }
    }

    function togglePlayback() {
      if (phase.value === 'loading' || phase.value === 'playing') {
        const wasLoading = phase.value === 'loading';
        stopPlayback();
        phase.value = wasLoading ? 'cancelled' : 'stopped';
      } else if (selected.value) {
        startPlayback(selected.value.id);
      }
    }

    function playNext() {
      if (choices.value.length > 1) {
        startPlayback(choices.value[position.value % choices.value.length].id);
      }
    }

    function openDetails() {
      if (!selected.value) return;
      stopAccentRecordings();
      goRecordingDetail(selected.value.id);
    }

    watch(() => choices.value.map(({ id }) => id), (ids) => {
      if (selectedId.value !== null && !ids.includes(selectedId.value)) {
        stopPlayback();
        selectedId.value = null;
      }
    });
    watch(() => props.label, () => {
      stopPlayback();
      selectedId.value = null;
    });

    function onVisibilityChange() {
      if (document.hidden) stopPlayback();
    }

    onMounted(() => {
      unsubscribeAudio = onExternalStop((handle) => {
        if (handle && handle === playbackHandle) clearPlayback('stopped');
      });
      // #ifdef H5
      window.addEventListener('pagehide', stopPlayback);
      document.addEventListener('visibilitychange', onVisibilityChange);
      // #endif
    });
    onBeforeUnmount(() => {
      stopPlayback();
      unsubscribeAudio?.();
      // #ifdef H5
      window.removeEventListener('pagehide', stopPlayback);
      document.removeEventListener('visibilitychange', onVisibilityChange);
      // #endif
    });

    return {
      choices,
      actionLabel,
      actionText,
      playbackIcon: computed(() => voiceGlyph(phase.value)),
      groupLabel,
      hasRecording: computed(() => /^[1-9]\d*$/u.test(selected.value?.id)),
      openDetails,
      phase,
      playNext,
      recordingMeta,
      readingLabel,
      senseLabel,
      statusText,
      stopPlayback,
      togglePlayback,
    };
  },
  deactivated() {
    this.stopPlayback();
  },
  onPageHide() {
    this.stopPlayback();
  },
};
</script>

<style scoped>
.accent-recordings {
  min-width: 0;
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
  color: var(--text-color);
}

.accent-recordings__summary,
.accent-recordings__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}

.accent-recordings__summary {
  margin-bottom: var(--space-2);
}

.accent-recordings__title {
  font-size: var(--font-size-base);
  font-weight: 600;
}

.accent-recordings__meta,
.accent-recordings__status {
  color: var(--muted-color);
  font-size: var(--font-size-xs);
  line-height: 1.45;
  overflow-wrap: anywhere;
}

.accent-recordings__status--quiet {
  position: absolute;
  width: 1px;
  height: 1px;
  overflow: hidden;
  clip-path: inset(50%);
  white-space: nowrap;
}
.accent-recordings__status:not(:empty):not(.accent-recordings__status--quiet) {
  margin-top: var(--space-1);
}
.accent-recordings--inline {
  padding: 0;
  border: 0;
  background: transparent;
}
</style>
