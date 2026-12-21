<template>
  <view class="peer">
    <BaseButton
      variant="ghost"
      :text="phase === 'idle' ? '听这段录音' : '停止试听'"
      @click="play"
    />
    <text
      v-if="state.mine"
      role="status"
    >
      已反馈这段录音
    </text>
    <view
      v-else
      class="peer__actions"
    >
      <BaseButton
        text="我也这么说"
        :disabled="!heard || busy || !eligible"
        @click="answer('same_word_and_sound')"
      />
      <BaseButton
        variant="ghost"
        text="我的读音略不同"
        :disabled="!heard || busy || !eligible"
        @click="answer('same_word_diff_sound')"
      />
    </view>
    <BaseButton
      v-if="lookupFailed"
      variant="ghost"
      text="重新读取反馈状态"
      :loading="checking"
      @click="loadStatus"
    />
    <text
      v-if="lookupFailed"
      role="status"
    >
      暂时无法读取反馈状态，请联网后重试。
    </text>
    <text
      v-if="message"
      role="status"
    >
      {{ message }}
    </text>
  </view>
</template>

<script setup>
import { computed, onBeforeUnmount, ref } from 'vue';
import BaseButton from '@/components/BaseButton.vue';
import audioPlayer from '@/services/audioPlayer';
import { CAPABILITIES, ensureCapability } from '@/services/capabilities';
import { sharedRecording } from '@/services/sharedRecording';
import {
  currentSignal, observeSignal, readSignal, releaseSignal, signalTarget, writeSignal,
} from '@/services/usageSignals';

const props = defineProps({
  row: { type: Object, required: true },
  dialect: { type: Number, required: true },
});
const emit = defineEmits(['done', 'busy']);
const target = signalTarget(props.row);
const handle = observeSignal(target);
const { state } = handle;
const eligible = computed(() => state.loaded && state.available
  && Number(state.primary?.id) === props.dialect);
const uid = Symbol('peer-recording');
const phase = ref('idle');
const heard = ref(false);
const busy = ref(false);
const message = ref('');
const lookupFailed = ref(false);
const checking = ref(false);
let mounted = true;
const unsubscribe = audioPlayer.subscribe((player) => {
  phase.value = player.uid === uid ? player.phase : 'idle';
});

async function loadStatus() {
  if (checking.value || !mounted || !currentSignal(handle)) return;
  checking.value = true;
  await readSignal(handle);
  if (!mounted || !currentSignal(handle)) return;
  lookupFailed.value = !state.loaded;
  if (state.loaded) message.value = '';
  checking.value = false;
}

loadStatus();

function play() {
  message.value = '';
  audioPlayer.togglePlay(uid, { recordingId: target.recordingId }, () => {
    message.value = '录音暂时无法播放，请重试或跳过。';
  }, {
    shared: true,
    onTimeUpdate: ({ currentTime }) => { if (currentTime > 0) heard.value = true; },
  });
}

async function answer(kind) {
  if (!heard.value || busy.value || !eligible.value || state.mine || !currentSignal(handle)
      || !ensureCapability(CAPABILITIES.USAGE_ATTESTATION, 'record')) return;
  busy.value = true;
  emit('busy', true);
  try {
    const fresh = await sharedRecording(target.recordingId);
    if (!mounted || !currentSignal(handle)) return;
    if (Number(fresh?.usage_dialect?.id) !== props.dialect
        || !signalTarget(fresh, target.entryId)) {
      heard.value = false;
      message.value = '录音或词条关联已更新，请跳过这条。';
      return;
    }
    if (await writeSignal(handle, kind, 'recording') && mounted) emit('done');
  } catch {
    if (!mounted || !currentSignal(handle)) return;
    // A lost POST receipt invalidates this signal. Join its recovery lookup,
    // never resubmit it without a new press.
    if (!state.loaded) await loadStatus();
    if (mounted && currentSignal(handle) && state.loaded && !state.mine) {
      message.value = '未能确认反馈结果，请联网后重试。';
    }
  } finally {
    busy.value = false;
    if (mounted) emit('busy', false);
  }
}

onBeforeUnmount(() => {
  mounted = false;
  unsubscribe();
  audioPlayer.stop(uid);
  releaseSignal(handle);
});
</script>

<style scoped>
.peer { display: grid; gap: var(--space-2); }
.peer__actions { display: flex; gap: var(--space-2); flex-wrap: wrap; }
</style>
