<template>
  <view
    v-if="receipt.version === 'recording-purposes-v1'"
    class="box-stack"
  >
    <text class="box-heading">
      这条录音的其他用途 · 第 1 版
    </text>
    <text v-if="receipt.needs_review">
      说明、录音或发声人信息已变更，原选择已停用，请重新确认。
    </text>
    <text>商业、衍生开发和声音合成均未开放。代录不能代替发声人授权其他用途。</text>
    <text>撤回会停止后续使用，无法收回已传播的副本。重新投稿需重新选择。</text>
    <view
      v-for="option in choices"
      :key="option.key"
      class="box-stack"
    >
      <text>{{ option.title }} · {{ status(option.key) }}</text>
      <BaseButton
        v-if="editable && (selected(option.key) || receipt.offered.includes(option.key))"
        :text="(selected(option.key) ? '撤回' : '同意') + option.title"
        :variant="selected(option.key) ? 'danger-ghost' : 'ghost'"
        :disabled="busy"
        @click="save(option)"
      />
    </view>
    <BaseButton
      v-if="editable && receipt.offered.length && !receipt.selected.length"
      text="全部拒绝"
      variant="ghost"
      :disabled="busy"
      @click="save(null)"
    />
  </view>
</template>

<script setup>
import { onBeforeUnmount, ref } from 'vue';
import BaseButton from '@/components/BaseButton.vue';
import { confirm, notify } from '@/services/feedback';
import { captureSessionCheck, readAppSession } from '@/services/session';
import rawRequest from '@/utils/rawRequest';

const props = defineProps({
  receipt: { type: Object, required: true },
  recordingId: { type: [Number, String], required: true },
  owner: { type: [Number, String], required: true },
  editable: Boolean,
});
const emit = defineEmits(['refresh']);
const choices = [
  { key: 'research', title: '内部研究', copy: '仅供内部研究人员分析这条录音的语言特征。' },
  { key: 'training', title: '模型训练', copy: '仅供训练非合成语音识别模型。' },
];
const busy = ref(false);
let mounted = true;
onBeforeUnmount(() => { mounted = false; });
const selected = (key) => props.receipt.selected.includes(key);
function status(key) {
  if (props.receipt.effective.includes(key)) return '已同意';
  if (selected(key)) return '已选择，当前停用';
  return props.receipt.offered.includes(key) ? '未同意' : '未开放';
}

async function save(option) {
  if (busy.value || !props.editable) return;
  const { receipt, recordingId } = props;
  const same = captureSessionCheck();
  const current = () => mounted && same() && props.receipt === receipt
    && props.recordingId === recordingId && String(readAppSession().id) === String(props.owner);
  if (!current()) return;
  const enabled = Boolean(option && !selected(option.key));
  if (enabled && !receipt.offered.includes(option.key)) return;
  const retained = receipt.selected.filter((key) => option && option.key !== key);
  if (enabled) retained.push(option.key);
  busy.value = true;
  try {
    const title = option ? (enabled ? '同意' : '撤回') + option.title : '拒绝所有其他用途';
    if (!await confirm({
      title: `${title}？`,
      content: enabled ? `${option.copy}不含商业、衍生开发或声音合成。`
        : '仅影响这条录音后续的相应用途，不会撤回公开展示。',
      danger: !enabled,
    }) || !current()) return;
    const result = await rawRequest.post(`/recordings/${recordingId}/purposes/`, {
      selected: retained, revision: receipt.revision, version: receipt.version,
    }, { loading: false });
    if (!current()) return;
    if (!result?.revision || result.version !== receipt.version) throw new Error();
    notify({ title: '用途已更新' });
    emit('refresh');
  } catch (error) {
    if (current()) {
      notify({ title: error.statusCode === 409 ? '授权已变化，请重新确认' : '未能确认更新，请重试' });
      emit('refresh');
    }
  } finally { busy.value = false; }
}
</script>
