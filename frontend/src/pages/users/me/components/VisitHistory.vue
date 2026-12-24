<template>
  <view class="box-panel box-stack">
    <BaseButton
      :text="open ? '收起我的足迹' : '我的足迹与游客关联'"
      variant="ghost"
      :expanded="open"
      @click="toggle"
    />
    <template v-if="open">
      <text>仅自己可见。解除关联会移除对应游客足迹，已登录的投稿和本机查词历史仍保留。</text>
      <BaseButton
        v-if="retry"
        text="重新带入本次游客足迹"
        :loading="busy"
        @click="run('retry')"
      />
      <view
        v-for="visit in visits"
        :key="visit.visitor_id"
        class="visit-line"
      >
        <text>{{ when(visit.claimed_at) }} 关联的访问</text>
        <BaseButton
          variant="danger-ghost"
          size="small"
          text="解除关联"
          :disabled="busy"
          @click="release(visit)"
        />
      </view>
      <BaseLoading v-if="busy" />
      <EmptyState
        v-else-if="failed"
        title="获取足迹失败"
        action-text="重试"
        @action="run()"
      />
      <EmptyState
        v-else-if="!items.length"
        title="暂无可显示的活动"
      />
      <view
        v-for="item in items"
        :key="item.id"
        class="visit-line"
      >
        <text>{{ labels[item.activity] || '站内活动' }}{{ item.from_guest ? ' · 游客' : '' }}</text>
        <text>{{ when(item.created_at) }}</text>
      </view>
      <BaseButton
        v-if="next && !failed"
        text="更早的足迹"
        variant="ghost"
        :disabled="busy"
        @click="run('page')"
      />
    </template>
  </view>
</template>

<script setup>
import { onBeforeUnmount, ref } from 'vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import { confirm, notify } from '@/services/feedback';
import { captureSessionCheck, readAppSession } from '@/services/session';
import { pendingVisit, transferVisit } from '@/services/guestVisit';
import rawRequest from '@/utils/rawRequest';

const props = defineProps({ owner: { type: [Number, String], required: true } });
const labels = {
  play: '播放乡音',
  share: '分享内容',
  search: '查词',
  entry: '浏览词条',
  recording: '查看录音',
  collection: '浏览集盒',
  listen: '浏览乡音',
  theme: '装扮活动',
  exam_start: '开始测评',
  exam_submit: '完成测评',
  exam_share: '分享测评',
  feedback: '核音反馈',
  submit: '投稿录音',
  suggestion: '提交修订',
};
const open = ref(false);
const next = ref(null);
const items = ref([]);
const visits = ref([]);
const busy = ref(false);
const failed = ref(false);
const retry = ref(false);
const api = '/activity/me/';
let generation = 0;
const when = (time) => new Date(time).toLocaleString();
const own = () => String(readAppSession().id) === String(props.owner);

async function run(mode = '', key = '') {
  if (busy.value || !own()) return;
  generation += 1;
  const version = generation;
  const same = captureSessionCheck();
  const current = () => version === generation && same() && own();
  busy.value = true;
  failed.value = false;
  try {
    if (mode === 'retry') {
      const done = await transferVisit(props.owner);
      if (current()) notify({ title: done ? '已带入游客足迹' : '未能带入，请确认凭证有效' });
    }
    if (mode === 'release') {
      await rawRequest.post(api, { visitor_id: key }, { loading: false });
      if (current()) {
        visits.value = visits.value.filter((row) => row.visitor_id !== key);
        items.value = [];
      }
    }
    if (!current()) return;
    retry.value = Boolean(pendingVisit(props.owner));
    const params = mode === 'page' ? { before: next.value } : {};
    const data = await rawRequest.get(api, params, { loading: false });
    if (!current()) return;
    if (!Array.isArray(data.results) || !Array.isArray(data.visits)) throw new Error();
    items.value = mode === 'page' ? [...items.value, ...data.results] : data.results;
    visits.value = data.visits;
    next.value = data.next;
  } catch {
    if (current()) failed.value = true;
  } finally {
    if (version === generation) busy.value = false;
  }
}

async function release(visit) {
  const same = captureSessionCheck();
  if (await confirm({
    title: '解除这次游客关联？',
    content: '这次足迹将从账号移除，无法再次带入。已登录的投稿不受影响。',
    danger: true,
  }) && same() && open.value) await run('release', visit.visitor_id);
}

function clear() {
  generation += 1;
  items.value = [];
  visits.value = [];
  next.value = null;
  busy.value = false;
  failed.value = false;
  retry.value = false;
}

function toggle() {
  open.value = !open.value;
  if (open.value) run();
  else clear();
}
onBeforeUnmount(clear);
</script>

<style scoped>
.visit-line { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 4px; }
</style>
