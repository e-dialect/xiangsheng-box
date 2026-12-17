<template>
  <view
    v-if="!iconOnly || actionable"
    class="phonetic"
    :class="[
      `phonetic--${kind}`, `phonetic--${size}`,
      { 'phonetic--action': actionable, 'phonetic--compact': compact },
      { 'phonetic--stacked': stacked, 'phonetic--icon-only': iconOnly },
    ]"
    :role="actionable ? 'button' : undefined"
    :tabindex="actionable ? 0 : undefined"
    :aria-pressed="playable ? String(phase !== 'idle') : undefined"
    :aria-label="accessibleLabel"
    :aria-busy="phase === 'loading' ? 'true' : undefined"
    :title="accessibleLabel"
    @tap.stop
    @click.stop="activate"
    @keydown.enter.stop.prevent="activate"
    @keydown.space.stop.prevent="activate"
  >
    <view
      v-if="!iconOnly && (romanization || $slots.default)"
      class="phonetic__text"
    >
      <slot>{{ romanization }}</slot>
    </view>
    <text
      v-if="!iconOnly && ipa"
      class="phonetic__ipa"
    >
      {{ ipa }}
    </text>
    <view
      v-if="playable || (iconOnly && allowContributePrompt)"
      class="phonetic__icon"
      aria-hidden="true"
    >
      <VoiceIcon
        v-if="phase === 'idle' && playable"
        :synthetic="kind === 'synthetic'"
      />
      <TIcon
        v-else
        :name="glyph"
        size="1em"
      />
    </view>
    <text
      v-if="!iconOnly && kind === 'synthetic'"
      class="phonetic__badge"
    >
      合成
    </text>
    <text
      v-else-if="!iconOnly && kind === 'human' && recordingCount > 1"
      class="phonetic__badge"
    >
      ×{{ recordingCount }}
    </text>
  </view>
</template>

<script>
import {
  computed, onBeforeUnmount, ref, watch,
} from 'vue';
import TIcon from '@tdesign/uniapp/icon/icon.vue';
import voiceGlyph from '@/components/voiceGlyph';
import audioPlayer, { phoneticSource } from '@/services/audioPlayer';
import VoiceIcon from '@/components/VoiceIcon.vue';
import { canPlayRecording, canPlaySpeech, forgetUnavailable } from '@/services/playbackAvailability';
import { notify } from '@/services/feedback';

let sequence = 0;

export default {
  name: 'InlinePhonetic',
  components: { TIcon, VoiceIcon },
  props: {
    uid: { type: String, default: '' },
    label: { type: String, default: '' },
    romanization: { type: String, default: '' },
    ipa: { type: String, default: '' },
    audioUrl: { type: String, default: '' },
    recordingId: { type: [Number, String], default: null },
    preparedSpeech: { type: Object, default: null },
    ttsPayload: { type: Object, default: null },
    sourceType: { type: String, default: 'auto' },
    recordingCount: { type: Number, default: 0 },
    size: { type: String, default: 'md' },
    compact: Boolean,
    iconOnly: Boolean,
    stacked: Boolean,
    allowContributePrompt: { type: Boolean, default: false },
  },
  emits: ['request-record', 'play', 'stop', 'error', 'expired'],
  setup(props, { emit }) {
    sequence += 1;
    const generated = `phonetic-${sequence}`;
    const key = computed(() => props.uid || generated);
    const candidate = computed(() => phoneticSource(props));
    const available = ref(false);
    let verifiedSpeech;
    const source = computed(() => (available.value ? candidate.value : null));
    const kind = computed(() => {
      if (!source.value) return 'muted';
      if (props.sourceType === 'synthetic') return 'synthetic';
      return source.value === props.ttsPayload ? 'synthetic' : 'human';
    });
    const checking = ref(false);
    const actionable = computed(() => (
      !!source.value || (!checking.value && props.allowContributePrompt)
    ));
    const phase = ref('idle');
    const accessibleLabel = computed(() => {
      const reading = [...new Set([props.label, props.romanization, props.ipa].filter(Boolean))].join(' ');
      if (!actionable.value) return undefined;
      if (!source.value) return `补录 ${reading}`;
      const action = { loading: '取消加载', playing: '停止', idle: '播放' }[phase.value];
      return `${action}${kind.value === 'human' ? '真人录音' : '合成试读'} ${reading}`.trim();
    });
    let cancel;
    function stopPlayback() {
      cancel?.();
      cancel = null;
    }
    function activate(event) {
      if (event?.repeat) return;
      if (!source.value) {
        if (props.allowContributePrompt && !checking.value) emit('request-record');
        return;
      }
      if (props.preparedSpeech && phase.value === 'idle'
        && !(props.preparedSpeech.expiresAt > Date.now())) {
        emit('expired');
        return;
      }
      const human = kind.value === 'human';
      const attempted = verifiedSpeech || source.value;
      cancel = audioPlayer.togglePlay(key.value, attempted, (error) => {
        forgetUnavailable(attempted);
        available.value = false;
        emit('error', error);
        notify({ title: human ? '录音播放中断' : '合成音播放中断' });
      });
    }
    const unsubscribe = audioPlayer.subscribe((state) => {
      const next = state.uid === key.value && source.value ? state.phase : 'idle';
      if (phase.value === next) return;
      phase.value = next;
      if (next === 'playing') emit('play', key.value);
      if (next === 'idle') {
        cancel = null;
        emit('stop', key.value);
      }
    });
    // Rebuilt lists often pass fresh but equivalent objects on every render.
    let generation = 0;
    const signature = () => JSON.stringify([
      key.value, candidate.value, props.preparedSpeech?.expiresAt,
    ]);
    watch(signature, async () => {
      stopPlayback();
      phase.value = 'idle';
      generation += 1;
      const request = generation;
      const input = candidate.value;
      verifiedSpeech = null;
      available.value = typeof input === 'string';
      checking.value = Boolean(input && !available.value);
      if (!checking.value) return;
      const ok = await (input.recordingId
        ? canPlayRecording(input.recordingId) : canPlaySpeech(input, { includePlan: true }));
      if (request !== generation) return;
      if (ok && typeof ok === 'object') verifiedSpeech = ok;
      available.value = Boolean(ok);
      checking.value = false;
    }, { immediate: true, flush: 'sync' });
    onBeforeUnmount(() => {
      generation += 1;
      unsubscribe();
      stopPlayback();
    });
    return {
      playable: computed(() => !!source.value),
      kind,
      actionable,
      accessibleLabel,
      glyph: computed(() => (source.value ? voiceGlyph(phase.value, kind.value === 'synthetic') : 'microphone')),
      phase,
      activate,
      stopPlayback,
    };
  },
  deactivated() { this.stopPlayback(); },
  onPageHide() { this.stopPlayback(); },
};
</script>

<style scoped>
.phonetic {
  box-sizing: border-box;
  display: inline-flex;
  align-items: center;
  vertical-align: middle;
  max-width: 100%;
  min-height: 32px;
  gap: 5px;
  padding: 4px 10px;
  border-radius: var(--radius-pill);
  border: 1.5px solid transparent;
  font-size: var(--font-size-base);
  line-height: 1.35;
  color: var(--text-color);
}
.phonetic--compact { min-width: 0; max-width: 94px; }
.phonetic--compact .phonetic__text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.phonetic--action { cursor: pointer; }
.phonetic--action:focus-visible { outline: 2px solid var(--accent-color); outline-offset: 2px; }
.phonetic--human { background: var(--accent-subtle-color); border-color: var(--accent-color); }
.phonetic--synthetic { border: 1.5px dashed var(--border-color); }
.phonetic--muted { padding-inline: 0; }
.phonetic--muted:not(.phonetic--action) { pointer-events: none; }
.phonetic--sm { font-size: var(--font-size-sm); padding-inline: 6px; }
.phonetic--lg { font-size: var(--font-size-lg); }
.phonetic__text, .phonetic__ipa { min-width: 0; overflow-wrap: anywhere; white-space: normal; }
.phonetic__ipa { color: var(--text-secondary-color); font-size: 0.94em; }
.phonetic__badge { flex: none; font-size: var(--font-size-xs); }
.phonetic__icon {
  display: flex;
  align-items: center;
  justify-content: center;
  flex: none;
  width: 1em;
  height: 1em;
  font-size: 1.2em;
  color: var(--accent-color);
}
.phonetic--stacked {
  justify-content: center;
  flex-direction: column;
  padding: 3px 2px;
  flex: 0 0 auto;
  gap: 3px;
  min-width: 34px;
  min-height: 40px;
  border: none;
  border-radius: var(--radius-md);
  color: var(--accent-color);
}
.phonetic--stacked.phonetic--synthetic { background: var(--surface-subtle-color); }
.phonetic--stacked .phonetic__icon { font-size: 16px; }
.phonetic--stacked .phonetic__badge { line-height: 1.15; }
.phonetic--icon-only {
  justify-content: center;
  flex: none;
  padding: 0;
  width: 40px;
  min-height: 40px;
  border-radius: 50%;
}
.phonetic--icon-only.phonetic--sm { width: 34px; min-height: 34px; }
.phonetic--icon-only.phonetic--lg { width: 46px; min-height: 46px; }
.phonetic--icon-only.phonetic--muted { background: var(--surface-subtle-color); }
.phonetic--icon-only.phonetic--synthetic {
  border: 0;
  color: var(--accent-color);
  background: var(--accent-subtle-color);
}
.phonetic--icon-only .phonetic__icon { font-size: 16px; }
.phonetic--icon-only.phonetic--human {
  border: 0;
  color: var(--on-accent-color);
  background: var(--accent-color);
}
.phonetic--icon-only.phonetic--human .phonetic__icon { color: inherit; }
.phonetic--icon-only:hover { box-shadow: 0 0 0 2px var(--accent-color); }
</style>
