<template>
  <view class="result-audio">
    <BaseButton
      variant="ghost"
      size="small"
      :icon="phase === 'playing' ? 'stop-circle' : 'play-circle'"
      :text="buttonText"
      :aria-label="`${buttonText} · ${label}`"
      @click="toggle"
    />
    <text
      v-if="status"
      class="result-audio__status"
      role="status"
    >
      {{ status }}
    </text>
  </view>
</template>

<script>
import {
  computed, onBeforeUnmount, onMounted, ref, watch,
} from 'vue';
import BaseButton from '@/components/BaseButton.vue';
import { listRecordings, pageResults } from '@/services/entryRecording';
import recordingAudio from '@/services/recordingMedia';
import { onExternalStop, playManaged, stopManagedAudio } from '@/utils/audio';
import { recordingAccent } from '@/utils/recordingPresentation';

let activePlayback;

export function stopSearchResultAudio() {
  activePlayback?.stop();
}

function firstAvailable(response) {
  return pageResults(response).find((row) => row.visibility === true && row.status === 'published'
    && (row.media_id || (row.audio_url?.trim() && row.audio_url.trim() !== 'null')));
}

export default {
  components: { BaseButton },
  props: {
    entryId: { type: [Number, String], required: true },
    dialectId: { type: [Number, String], default: '' },
    scopeId: { type: [Number, String], default: '' },
    scopeMatch: { type: String, default: 'subtree' },
    label: { type: String, required: true },
  },
  setup(props) {
    const phase = ref('idle');
    const status = ref('');
    let request = 0;
    let handle;
    let release;
    let unsubscribe;
    const owner = Symbol('search-result-audio');

    const buttonText = computed(() => ({
      loading: '取消', playing: '停止', failed: '重试',
    }[phase.value] || '听录音'));

    function finish(nextPhase = 'idle', message = '') {
      request += 1;
      handle = null;
      release?.();
      release = null;
      if (activePlayback?.owner === owner) activePlayback = undefined;
      phase.value = nextPhase;
      status.value = message;
    }

    function stop() {
      const owned = handle;
      handle = null;
      if (owned) stopManagedAudio(owned);
      finish();
    }

    async function toggle() {
      if (phase.value === 'loading' || phase.value === 'playing') {
        stop();
        return;
      }
      stopSearchResultAudio();
      activePlayback = { owner, stop };
      request += 1;
      const current = request;
      const params = { entry_id: props.entryId, status: 'published', page_size: 20 };
      phase.value = 'loading';
      status.value = '正在读取录音…';
      try {
        let row;
        if (props.dialectId) {
          row = firstAvailable(await listRecordings({
            ...params, dialect_id: props.dialectId, dialect_scope: 'exact',
          }));
        }
        if (current !== request) return;
        const alreadyExact = props.dialectId && String(props.dialectId) === String(props.scopeId)
          && props.scopeMatch === 'exact';
        if (!row && !alreadyExact) {
          const scope = props.scopeId
            ? { dialect_id: props.scopeId, dialect_scope: props.scopeMatch } : {};
          row = firstAvailable(await listRecordings({ ...params, ...scope }));
        }
        if (current !== request) return;
        if (!row) {
          finish('idle', '当前范围暂无公开录音');
          return;
        }

        let source = row.audio_url?.trim();
        if (row.media_id) {
          const audio = await recordingAudio(row.media_id, { requireLogin: false });
          if (current !== request) {
            audio.release();
            return;
          }
          release = () => audio.release();
          source = audio.source;
        }
        if (!source || source === 'null') throw new Error('Missing recording source');
        const started = playManaged(source, {
          onEnded: () => { if (current === request) finish(); },
          onError: () => { if (current === request) finish('failed', '录音暂时无法播放'); },
        });
        if (current !== request) {
          if (started) stopManagedAudio(started);
          return;
        }
        if (!started) throw new Error('Could not start recording');
        handle = started;
        phase.value = 'playing';
        const place = recordingAccent(row.usage_dialect);
        status.value = place ? `正在播放：${place}` : '正在播放录音';
      } catch {
        if (current === request) finish('failed', '录音暂时无法播放');
      }
    }

    watch(() => [props.entryId, props.dialectId, props.scopeId, props.scopeMatch], stop);
    onMounted(() => {
      unsubscribe = onExternalStop((stopped) => {
        if (stopped && stopped === handle) finish();
      });
    });
    onBeforeUnmount(() => {
      stop();
      unsubscribe?.();
    });

    return {
      buttonText, phase, status, toggle,
    };
  },
};
</script>

<style scoped>
.result-audio {
  display: grid;
  justify-items: start;
  gap: var(--space-1);
  min-width: 0;
}

.result-audio__status {
  color: var(--text-secondary-color);
  font-size: var(--font-size-xs);
}
</style>
