<template>
  <view class="cards">
    <template v-if="card">
      <text class="cards__scope">
        {{ dialect.name }} · {{ mode === 'prompt' ? '待补录词条' : '公开录音' }}
      </text>
      <text class="cards__writing">
        {{ writing }}
      </text>
      <text v-if="gloss">
        {{ gloss }}
      </text>
      <!-- #ifdef H5 || MP-WEIXIN -->
      <PromptQuickRecording
        v-if="quickSeed"
        :key="card.id"
        :seed="quickSeed"
        :active="active"
      />
      <!-- #endif -->
      <BaseButton
        v-if="mode === 'prompt'"
        text="录下这个词"
        @click="record"
      />
      <PeerRecording
        v-else-if="active"
        :key="card.id"
        :row="card"
        :dialect="Number(dialect.id)"
        @done="advance"
        @busy="responding = $event"
      />
      <BaseButton
        variant="text"
        :disabled="responding"
        :text="mode === 'prompt' ? '换一题' : '跳过下一条'"
        @click="advance"
      />
    </template>
    <BaseLoading
      v-else-if="loading"
      text="正在读取题卡"
    />
    <EmptyState
      v-else
      :title="error || (mode === 'prompt' ? '当前口音暂无待补录题卡' : '当前口音暂无可核对的公开录音')"
      :action-text="error ? '重试' : (more ? '继续查找' : '重新读取')"
      @action="retry"
    />
  </view>
</template>

<script setup>
import {
  computed, onBeforeUnmount, ref, watch,
} from 'vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import { CAPABILITIES, ensureCapability } from '@/services/capabilities';
import { goRecord } from '@/services/navigation';
import { loadContributionCards, quickPromptSeed } from '../services/contributionCards';
import { promptCompleted } from '../services/promptReceipts';
import PeerRecording from './PeerRecording.vue';
import PromptQuickRecording from './PromptQuickRecording.vue';

const props = defineProps({
  mode: { type: String, required: true },
  dialect: { type: Object, required: true },
  active: Boolean,
});
const emit = defineEmits(['queue-change']);
const queue = ref([]);
const seen = new Set();
const more = ref(true);
const loading = ref(false);
const responding = ref(false);
const error = ref('');
const card = computed(() => queue.value[0]);
const quickSeed = computed(() => (props.mode === 'prompt'
  ? quickPromptSeed(card.value, props.dialect) : null));
const writing = computed(() => (props.mode === 'prompt'
  ? card.value?.display_writing : card.value?.original_writing || card.value?.original_gloss));
const gloss = computed(() => {
  if (!card.value) return '';
  if (props.mode === 'prompt') return card.value.summary;
  return card.value.original_writing ? card.value.original_gloss : '';
});
let next = 1;
let mounted = true;

// Report only the current batch. Skipping a card is not a submission.
watch([() => queue.value.length, loading, more, error], ([remaining, busy, hasMore, failure]) => {
  if (props.mode === 'prompt') {
    emit('queue-change', {
      remaining, loading: busy, more: hasMore, failed: Boolean(failure),
    });
  }
});

async function load() {
  if (!mounted || !props.active || !more.value || loading.value) return;
  loading.value = true;
  error.value = '';
  try {
    const result = await loadContributionCards(props.mode, props.dialect.id, next);
    if (!mounted) return;
    result.rows.forEach((row) => {
      const done = props.mode === 'prompt' && promptCompleted(row.id, props.dialect.id);
      if (seen.has(row.id) || done) return;
      seen.add(row.id);
      queue.value.push(row);
    });
    more.value = result.more;
    next += 1;
  } catch {
    if (mounted) error.value = '题卡未能读取，请检查网络。';
  } finally {
    if (mounted) loading.value = false;
  }
}

function advance() {
  queue.value.shift();
  responding.value = false;
  if (queue.value.length <= 3) load();
}
function retry() {
  if (!more.value) {
    seen.clear();
    next = 1;
    more.value = true;
  }
  load();
}
function record() {
  if (!card.value || !ensureCapability(CAPABILITIES.RECORDING, 'record')) return;
  const params = { entry_id: card.value.id, dialect_id: props.dialect.id, prompt: '1' };
  goRecord(params, { standalone: true });
}
watch(() => props.active, (active) => {
  if (active && props.mode === 'prompt') {
    queue.value = queue.value.filter((row) => !promptCompleted(row.id, props.dialect.id));
  }
  if (active && queue.value.length <= 3) load();
  if (!active) responding.value = false;
}, { immediate: true });
onBeforeUnmount(() => {
  mounted = false;
});
</script>

<style scoped>
.cards {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4);
  min-width: 0;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
}
.cards__scope { color: var(--text-secondary-color); }
.cards__writing { font-size: var(--font-size-xl); font-weight: 700; overflow-wrap: anywhere; }
</style>
