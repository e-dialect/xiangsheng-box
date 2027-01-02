<template>
  <view
    v-if="!iconOnly || actionable"
    class="phonetic"
    :class="[
      `phonetic--${kind}`, `phonetic--${size}`,
      { 'phonetic--compact': compact, 'phonetic--stacked': stacked },
      { 'phonetic--icon-only': iconOnly },
    ]"
  >
    <view
      v-if="!iconOnly && (romanization || $slots.default)"
      class="phonetic__text"
    >
      <slot>{{ romanization }}</slot>
    </view>
    <text
      v-if="!iconOnly && formattedIpa"
      class="phonetic__ipa"
    >
      {{ formattedIpa }}
    </text>
    <view
      v-if="actionable"
      class="phonetic__icon"
      :class="{ 'phonetic__icon--labeled': showPlayLabel && kind === 'synthetic' }"
      role="button"
      tabindex="0"
      :aria-pressed="playable ? String(phase !== 'idle') : undefined"
      :aria-label="accessibleLabel"
      :aria-busy="phase === 'loading' ? 'true' : undefined"
      :title="accessibleLabel"
      @tap.stop
      @click.stop="activate"
      @keydown.enter.stop.prevent="activate"
      @keydown.space.stop.prevent="activate"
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
      <text v-if="showPlayLabel && kind === 'synthetic'">
        {{ phase === 'idle' ? '合成试听' : (phase === 'playing' ? '停止试听' : '取消加载') }}
      </text>
    </view>
    <!-- #ifdef H5 || MP-WEIXIN || MP-XHS -->
    <BaseButton
      v-if="posterClip"
      icon="image"
      shape="circle"
      size="extra-small"
      variant="ghost"
      :aria-label="posterLabel"
      :title="posterLabel"
      @click="openPoster"
    />
    <!-- #endif -->
    <text
      v-if="kind === 'synthetic' && !showPlayLabel"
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
  computed, inject, onBeforeUnmount, ref, watch,
} from 'vue';
import TIcon from '@tdesign/uniapp/icon/icon.vue';
import voiceGlyph from '@/components/voiceGlyph';
import { formatIpa } from '@/utils/pronunciationAlignment';
import audioPlayer, { phoneticSource } from '@/services/audioPlayer';
import { recordingShareClosed } from '@/services/sharedRecording';
import BaseButton from '@/components/BaseButton.vue';
import VoiceIcon from '@/components/VoiceIcon.vue';
import { canPlayRecording, canPlaySpeech, forgetUnavailable } from '@/services/playbackAvailability';
import { notify } from '@/services/feedback';

let sequence = 0;

export default {
  name: 'InlinePhonetic',
  components: { BaseButton, TIcon, VoiceIcon },
  props: {
    uid: { type: String, default: '' },
    label: { type: String, default: '' },
    romanization: { type: String, default: '' },
    ipa: { type: String, default: '' },
    audioUrl: { type: String, default: '' },
    startAt: { type: Number, default: 0 },
    recordingId: { type: [Number, String], default: null },
    preparedSpeech: { type: Object, default: null },
    ttsPayload: { type: Object, default: null },
    sourceType: { type: String, default: 'auto' },
    recordingCount: { type: Number, default: 0 },
    size: { type: String, default: 'md' },
    compact: Boolean,
    iconOnly: Boolean,
    showPlayLabel: Boolean,
    shared: Boolean,
    waveform: Boolean,
    stacked: Boolean,
    allowContributePrompt: { type: Boolean, default: false },
  },
  emits: ['request-record', 'play', 'stop', 'error', 'expired', 'availability', 'progress'],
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
    const openReadingPoster = inject('openReadingPoster', null);
    const posterClip = computed(() => (openReadingPoster && props.iconOnly && !props.shared
      && kind.value === 'human' ? source.value?.recordingId : null));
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
        // A retry rechecks both public endpoints. Never replay a stale media URL.
        available.value = Boolean(props.shared && attempted?.recordingId
          && !recordingShareClosed(error));
        emit('error', error);
        notify({ title: human ? '录音播放中断' : '合成音播放中断' });
      }, {
        ...(props.shared ? { shared: true } : {}),
        startAt: props.startAt,
        ...(props.waveform && human ? { waveform: true } : {}),
        onTimeUpdate: (progress) => emit('progress', progress),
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
      key.value, candidate.value, props.preparedSpeech?.expiresAt, props.shared,
    ]);
    watch(signature, async () => {
      stopPlayback();
      phase.value = 'idle';
      generation += 1;
      const request = generation;
      const input = candidate.value;
      verifiedSpeech = null;
      // Shared landings just checked the public row and playable list together.
      // Tapping repeats these checks instead of trusting a cached player verdict.
      available.value = typeof input === 'string' || Boolean(input?.recordingId && props.shared);
      checking.value = Boolean(input && !available.value);
      if (!checking.value) return;
      const ok = await (input.recordingId
        ? canPlayRecording(input.recordingId) : canPlaySpeech(input, { includePlan: true }));
      if (request !== generation) return;
      if (ok && typeof ok === 'object') verifiedSpeech = ok;
      available.value = Boolean(ok);
      checking.value = false;
    }, { immediate: true, flush: 'sync' });
    watch(() => (checking.value ? null : !!source.value), (value) => {
      emit('availability', value);
    }, { immediate: true });
    onBeforeUnmount(() => {
      generation += 1;
      unsubscribe();
      stopPlayback();
    });
    return {
      posterClip,
      posterLabel: computed(() => `生成有声卡片 ${props.label}`.trim()),
      openPoster() {
        if (posterClip.value) openReadingPoster(posterClip.value);
      },
      formattedIpa: computed(() => formatIpa(props.ipa)),
      playable: computed(() => !!source.value),
      kind,
      actionable,
      accessibleLabel,
      glyph: computed(() => (source.value ? voiceGlyph(phase.value, kind.value === 'synthetic') : 'microphone')),
      phase,
      activate,
      seek: (seconds) => audioPlayer.seek(key.value, seconds),
      stopPlayback,
    };
  },
  deactivated() { this.stopPlayback(); },
  onPageHide() { this.stopPlayback(); },
};
</script>

<style scoped>
.phonetic {
  display: inline-flex;
  align-items: center;
  flex-wrap: wrap;
  vertical-align: middle;
  min-width: 0;
  max-width: 100%;
  gap: 4px 7px;
  font-size: var(--font-size-base);
  line-height: 1.35;
  color: var(--text-color);
}
.phonetic--sm { font-size: var(--font-size-sm); }
.phonetic--lg { font-size: var(--font-size-lg); }
.phonetic--compact { gap: 3px; }
.phonetic--stacked { flex-direction: column; justify-content: center; }
.phonetic--icon-only { flex: none; gap: 3px; }
.phonetic__text, .phonetic__ipa { min-width: 0; overflow-wrap: anywhere; white-space: normal; }
.phonetic__ipa {
  font-family: var(--font-mono, ui-monospace, monospace);
  color: var(--text-secondary-color);
  font-size: 0.94em;
}
.phonetic__badge { flex: none; font-size: var(--font-size-xs); color: var(--muted-color); }
.phonetic__icon {
  box-sizing: border-box;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  flex: none;
  width: var(--voice-diameter, 40px);
  height: var(--voice-diameter, 40px);
  border-radius: 50%;
  color: var(--accent-color);
  background: var(--surface-subtle-color);
  cursor: pointer;
  font-size: max(16px, var(--font-size-base));
}
.phonetic--sm .phonetic__icon {
  width: var(--voice-diameter, 34px);
  height: var(--voice-diameter, 34px);
}
.phonetic--lg .phonetic__icon {
  width: var(--voice-diameter, 46px);
  height: var(--voice-diameter, 46px);
}
.phonetic--synthetic .phonetic__icon {
  border: 1.5px dashed currentColor;
  background: var(--accent-subtle-color);
}
.phonetic--synthetic .phonetic__icon--labeled {
  width: auto;
  min-height: 44px;
  padding: 0 14px;
  gap: 6px;
  border-radius: var(--radius-md);
  border: 0;
  background: var(--accent-color);
  color: var(--on-accent-color);
}
.phonetic--human .phonetic__icon {
  color: var(--voice-foreground, var(--on-accent-color));
  background: var(--voice-background, var(--accent-color));
}
.phonetic__icon:focus-visible { outline: 2px solid var(--accent-color); outline-offset: 2px; }
.phonetic__icon:hover { box-shadow: 0 0 0 2px var(--voice-background, var(--accent-color)); }
</style>
