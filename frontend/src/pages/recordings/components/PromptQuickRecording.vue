<template>
  <view class="prompt-hold">
    <view class="prompt-hold__note">
      本人发声。松手结束，试听并确认同意后再投稿。
    </view>
    <AudioCapture
      v-show="false"
      ref="capture"
      ephemeral
      @change="receive"
      @clear="cancel"
      @error="recordingError"
    />
    <!-- #ifdef H5 -->
    <view
      ref="pointerSurface"
      @contextmenu.prevent
      @focusout="cancelKeyboard"
    >
      <BaseButton
        block
        :disabled="disabled"
        :text="buttonText"
        aria-label="本人按住录音"
        :aria-pressed="String(Boolean(gesture))"
        @keydown="keyDown"
        @keyup="keyUp"
      />
    </view>
    <!-- #endif -->
    <!-- #ifdef MP-WEIXIN || MP-XHS -->
    <view
      @touchstart="touchStart"
      @touchend="touchEnd"
      @touchcancel="cancel"
    >
      <BaseButton
        block
        :disabled="disabled"
        :text="buttonText"
        aria-label="本人按住录音"
      />
    </view>
    <!-- #endif -->
    <BaseButton
      v-if="pending"
      variant="ghost"
      text="重试保存这段录音"
      :disabled="saving"
      @click="save"
    />
    <text
      v-if="message"
      role="status"
      class="prompt-hold__note"
    >
      {{ message }}
    </text>
  </view>
</template>

<script setup>
import {
  computed, onBeforeUnmount, onMounted, ref, shallowRef, watch,
} from 'vue';
import AudioCapture from '@/components/AudioCapture.vue';
import BaseButton from '@/components/BaseButton.vue';
import { CAPABILITIES, ensureCapability } from '@/services/capabilities';
import { goRecord } from '@/services/navigation';
import { releaseDraftAudioUrl, removeDraftAudio } from '@/services/recordingDraftAudio';
import { createRecordingDraftId, draftOwner, saveRecordingDraft } from '@/services/recordingDrafts';
import { captureSessionCheck } from '@/services/session';

const props = defineProps({
  seed: { type: Object, required: true },
  active: Boolean,
});
const capture = ref(null);
const pointerSurface = ref(null);
let removePointerEvents;
const gesture = ref('');
const saving = ref(false);
const pending = shallowRef(null);
const message = ref('');
let owner;
let sameSession;
let released = false;
const heldAudio = shallowRef(null);
let mounted = true;
const disabled = computed(() => !props.active || saving.value || Boolean(pending.value)
  || capture.value?.recordingSupported === false);
const buttonText = computed(() => {
  if (saving.value) return '正在保存录音草稿';
  if (capture.value?.starting) return '等待麦克风授权，松手取消';
  if (gesture.value && capture.value?.recording) return '正在录音，松手结束';
  if (gesture.value && heldAudio.value) return '已录满，松手继续';
  return '本人按住录音';
});

function dropAudio(audio) {
  if (audio?.persisted) removeDraftAudio(audio);
  else if (capture.value) capture.value.releaseTemporary(audio);
  else releaseDraftAudioUrl(audio);
}

function cancel() {
  gesture.value = '';
  released = false;
  capture.value?.stopActiveSession();
  dropAudio(heldAudio.value);
  heldAudio.value = null;
}

function begin(input) {
  const recorder = capture.value;
  if (disabled.value || gesture.value || !recorder || recorder.stream || recorder.nativeSession
    || !ensureCapability(CAPABILITIES.RECORDING, 'record')) return false;
  owner = draftOwner();
  if (!owner.startsWith('user:')) return false;
  sameSession = captureSessionCheck();
  message.value = '';
  released = false;
  gesture.value = input;
  recorder.startRecord();
  return true;
}

async function save() {
  if (!pending.value || saving.value || !sameSession?.() || owner !== draftOwner()) return;
  saving.value = true;
  const draft = pending.value;
  try {
    const result = await saveRecordingDraft(draft, owner);
    if (result.audioError || !result.audio) throw new Error('音频草稿未能保存，请重试。');
    releaseDraftAudioUrl(draft.audio);
    pending.value = null;
    if (mounted && props.active && sameSession?.() && owner === draftOwner()) {
      goRecord({
        entry_id: draft.entryId,
        dialect_id: draft.form.usage_dialect_id,
        draft_id: result.id,
        prompt: '1',
      }, { standalone: true });
    }
  } catch (error) {
    if (error.persistedAudio) pending.value = { ...draft, audio: error.persistedAudio };
    if (mounted) message.value = error.message || '录音草稿未能保存，请重试。';
    else dropAudio(pending.value?.audio);
  } finally {
    saving.value = false;
  }
}

function receive(audio) {
  if (!mounted || !props.active || !sameSession?.() || owner !== draftOwner()) {
    dropAudio(audio);
    return;
  }
  if (gesture.value) {
    heldAudio.value = audio;
    return;
  }
  if (!released) {
    dropAudio(audio);
    return;
  }
  released = false;
  const {
    entryId, dialectId, writing, gloss,
  } = props.seed;
  pending.value = {
    id: createRecordingDraftId(),
    entryId,
    audio,
    form: {
      usage_dialect_id: dialectId, original_writing: writing, original_gloss: gloss, recording_type: 'word',
    },
  };
  save();
}

function finish(input) {
  if (gesture.value !== input) return;
  gesture.value = '';
  if (heldAudio.value) {
    const audio = heldAudio.value;
    heldAudio.value = null;
    released = true;
    receive(audio);
  } else if (capture.value?.recording) {
    released = true;
    capture.value.stopRecord();
  } else {
    cancel();
  }
}

function down(event) {
  if (event.isPrimary === false || event.button !== 0 || !begin('pointer')) return;
  event.preventDefault();
  event.currentTarget?.setPointerCapture?.(event.pointerId);
}
function up(event) { if (event.isPrimary !== false) finish('pointer'); }
function lostCapture() { if (gesture.value === 'pointer') cancel(); }
function keyDown(event) {
  if (event.key === 'Escape' && gesture.value) cancel();
  if (!['Enter', ' '].includes(event.key)) return;
  event.preventDefault();
  if (!event.repeat) begin(event.key);
}
function keyUp(event) {
  if (!['Enter', ' '].includes(event.key)) return;
  event.preventDefault();
  finish(event.key);
}
function cancelKeyboard() {
  if (['Enter', ' '].includes(gesture.value)) cancel();
}
function touchStart(event) { if (event.touches?.length === 1) begin('touch'); }
function touchEnd(event) { if (!event.touches?.length) finish('touch'); }

function recordingError() {
  cancel();
  message.value = '未能录音，请检查麦克风后重试。';
}

onMounted(() => {
  // #ifdef H5
  // Use the browser's PointerEvent (and its capture) rather than Uni's
  // normalized component touch event, which does not report pointer identity.
  const element = pointerSurface.value?.$el || pointerSurface.value;
  const events = {
    pointerdown: down, pointerup: up, pointercancel: cancel, lostpointercapture: lostCapture,
  };
  Object.entries(events).forEach(([key, handler]) => {
    element?.addEventListener?.(key, handler);
  });
  removePointerEvents = () => {
    Object.entries(events).forEach(([key, handler]) => {
      element?.removeEventListener?.(key, handler);
    });
  };
  // #endif
});
watch(() => props.active, (active) => { if (!active) cancel(); });
onBeforeUnmount(() => {
  mounted = false;
  removePointerEvents?.();
  cancel();
  if (!saving.value) dropAudio(pending.value?.audio);
});
</script>

<style scoped>
.prompt-hold { display: grid; gap: var(--space-2); touch-action: none; user-select: none; }
.prompt-hold__note { color: var(--text-secondary-color); font-size: var(--font-size-sm); }
</style>
