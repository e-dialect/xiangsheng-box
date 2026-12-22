<template>
  <view class="sample">
    <view class="sample__head">
      <view>
        <text class="sample__title">
          本地词条样本
        </text>
        <view class="sample__note">
          {{ dialect.name }} · 按编号取样，最多 100 个词
        </view>
      </view>
      <BaseButton
        size="small"
        variant="ghost"
        :text="loaded ? '刷新' : '查看样本'"
        :loading="busy"
        @click="load"
      />
    </view>
    <text
      v-if="notice"
      role="status"
      class="sample__note"
    >
      {{ notice }}
    </text>
    <template v-else-if="items.length">
      <view class="sample__legend">
        <view
          v-for="item in legend"
          :key="item.state"
          class="sample__key"
        >
          <view :class="'sample__swatch sample--' + item.state" />
          {{ item.label }} {{ item.count }}
        </view>
      </view>
      <view
        role="group"
        class="sample__grid"
        aria-label="本地词条录音状态"
      >
        <view
          v-for="item in items"
          :key="item.id"
          :class="'sample__cell sample--' + item.state"
          :title="item.text + ' · ' + labels[item.state]"
        >
          <BaseButton
            v-if="item.state === 'missing'"
            variant="text"
            shape="square"
            size="extra-small"
            :aria-label="'题卡快录 ' + item.text"
            :text="item.glyph"
            @click="record(item)"
          />
          <text
            v-else
            :aria-label="item.text + ' · ' + labels[item.state]"
          >
            {{ item.glyph }}
          </text>
        </view>
      </view>
      <text class="sample__note">
        每格显示词首字。点击虚线格进入题卡快录，提交前可试听。
      </text>
    </template>
  </view>
</template>

<script setup>
import {
  computed, onBeforeUnmount, ref, watch,
} from 'vue';
import BaseButton from '@/components/BaseButton.vue';
import { CAPABILITIES, ensureCapability } from '@/services/capabilities';
import loadCoverageSample from '@/services/coverageSample';
import { goRecord } from '@/services/navigation';
import { captureSessionCheck, readAppSession } from '@/services/session';

const props = defineProps({
  owner: { type: [String, Number], required: true },
  dialect: { type: Object, required: true },
});
const labels = {
  mine: '本人已录', public: '已有公开录音', missing: '待补录', submitted: '本次已提交', unknown: '未核实',
};
const busy = ref(false);
const loaded = ref(false);
const items = ref([]);
const notice = ref('');
let generation = 0;
const legend = computed(() => Object.entries(labels).map(([state, label]) => ({
  state, label, count: items.value.filter((item) => item.state === state).length,
})).filter((item) => item.count));
const sameOwner = () => String(readAppSession().id) === String(props.owner);
watch(() => [props.owner, props.dialect.id], () => {
  generation += 1;
  items.value = [];
  loaded.value = false;
  busy.value = false;
  notice.value = '';
});
onBeforeUnmount(() => { generation += 1; });

async function load() {
  if (busy.value || !sameOwner() || !ensureCapability(CAPABILITIES.ENTRY_SEARCH, 'record')) return;
  generation += 1;
  const version = generation;
  const check = captureSessionCheck();
  const current = () => version === generation && check() && sameOwner();
  busy.value = true;
  items.value = [];
  notice.value = '';
  try {
    const rows = await loadCoverageSample(props.dialect, props.owner, current);
    if (!current()) return;
    items.value = rows.map((row) => ({ ...row, glyph: Array.from(row.text)[0] }));
    if (!rows.length) notice.value = '当前样本没有匹配此口音的词条。';
    loaded.value = true;
  } catch {
    if (current()) notice.value = '样本读取失败，请重试。';
  } finally {
    if (version === generation) busy.value = false;
  }
}

function record(item) {
  if (!sameOwner() || item.state !== 'missing' || !items.value.includes(item)
      || !ensureCapability(CAPABILITIES.RECORDING, 'record')) return;
  goRecord({ entry_id: item.id, dialect_id: props.dialect.id, prompt: '1' }, { standalone: true });
}
</script>

<style scoped>
.sample {
  display: grid;
  align-content: start;
  gap: var(--space-3);
  padding: var(--space-4);
  min-width: 0;
  width: 100%;
  box-sizing: border-box;
  background: var(--surface-color);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  color: var(--text-color);
}
.sample__head, .sample__legend, .sample__key {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  flex-wrap: wrap;
}
.sample__head { justify-content: space-between; }
.sample__head :deep(.base-button) { margin: 0; }
.sample__title { font-size: var(--font-size-lg); font-weight: 700; }
.sample__legend, .sample__note { font-size: var(--font-size-sm); line-height: 1.6; }
.sample__note { color: var(--text-secondary-color); }
.sample__swatch { width: 12px; height: 12px; border-radius: 3px; }
.sample__grid { display: grid; grid-template-columns: repeat(10, minmax(0, 1fr)); gap: 4px; }
.sample__cell {
  display: grid;
  place-items: center;
  min-width: 0;
  aspect-ratio: 1;
  min-height: 24px;
  border-radius: var(--radius-sm);
  font-size: var(--font-size-sm);
  box-sizing: border-box;
}
.sample--mine { background: var(--accent-color); color: var(--on-accent-color); }
.sample--public {
  background: var(--surface-subtle-color);
  box-shadow: inset 0 -3px var(--gilt-color);
}
.sample--submitted { border: 1px solid var(--accent-color); }
.sample--unknown { background: var(--surface-subtle-color); color: var(--text-secondary-color); }
.sample--missing { border: 1px dashed var(--text-secondary-color); }
.sample__cell :deep(.base-button.base-button--text) {
  min-width: 0;
  width: 100%;
  min-height: 0;
  height: 100%;
  padding: 0;
  color: var(--text-color);
}
@media (max-width: 899px) {
  .sample { padding: 8px; }
  .sample__grid { gap: 2px; }
}
</style>
