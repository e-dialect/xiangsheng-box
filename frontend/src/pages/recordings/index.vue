<template>
  <AppShell
    title="录语料"
    active="record"
    :scope-label="dialect?.name || '设置主方言'"
    :action-text="'草稿箱（' + draftCount + '）'"
    @scope="goMine()"
    @action="goRecordingDrafts()"
  >
    <view class="contribution-hub">
      <view
        class="contribution-hub__modes"
        role="group"
        aria-label="语料贡献方式"
      >
        <BaseButton
          v-for="item in modes"
          :key="item.key"
          size="small"
          :text="item.label"
          :aria-pressed="item.sheet ? String(mode === item.key) : undefined"
          :variant="mode === item.key ? 'primary' : 'ghost'"
          @click="select(item.key)"
        />
      </view>
      <ContributionCards
        v-if="session.id && dialect?.id"
        :key="session.id + ':' + dialect.id + ':' + mode"
        :mode="mode"
        :dialect="dialect"
        :active="active"
      />
      <EmptyState
        v-else-if="session.id"
        title="先设置主方言即可查看当地题卡"
        action-text="打开我的账户"
        @action="goMine()"
      />
    </view>
  </AppShell>
</template>

<script setup>
import { computed, ref } from 'vue';
import {
  onHide, onLoad, onShow, onUnload,
} from '@dcloudio/uni-app';
import AppShell from '@/components/AppShell.vue';
import BaseButton from '@/components/BaseButton.vue';
import EmptyState from '@/components/EmptyState.vue';
import { requireAuth } from '@/services/authGuard';
import { CAPABILITIES, ensureCapability } from '@/services/capabilities';
import { useDialectCapabilities } from '@/services/dialectCapabilities';
import { goMine, goRecord, goRecordingDrafts } from '@/services/navigation';
import { listRecordingDrafts } from '@/services/recordingDrafts';
import { readAppSession } from '@/services/session';
import ContributionCards from './components/ContributionCards.vue';

const mode = ref('prompt');
const active = ref(false);
const session = computed(readAppSession);
const dialect = computed(() => session.value.user?.primary_dialect);
const caps = useDialectCapabilities(() => dialect.value?.qualified_code);
const modes = computed(() => [
  { key: 'prompt', label: '题卡快录', sheet: true },
  { key: 'peer', label: '同乡核音', sheet: true },
  { key: 'free', label: '自由随手录' },
  ...(caps.hasArticleWrite || caps.hasEntryCreate || caps.hasCorrections
    ? [{ key: 'write', label: '写词与专栏' }] : []),
]);
const draftCount = computed(() => (active.value && session.value.id
  ? listRecordingDrafts(`user:${session.value.id}`).length : 0));

function select(key) {
  if (key === 'write') {
    goRecord({ tab: caps.hasArticleWrite ? 'write' : 'correct' }, { standalone: true });
  } else if (key === 'free') {
    goRecord({}, { standalone: true });
  } else {
    const capability = key === 'peer' ? CAPABILITIES.USAGE_ATTESTATION : CAPABILITIES.RECORDING;
    if (ensureCapability(capability, 'record')) mode.value = key;
  }
}

onLoad(() => requireAuth('record_recording', { page: 'main_navigation' }));
onShow(() => { active.value = true; });
onHide(() => { active.value = false; });
onUnload(() => { active.value = false; });
</script>

<style scoped>
.contribution-hub { display: grid; gap: var(--space-3); max-width: 48rem; margin-inline: auto; }
.contribution-hub__modes {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--space-2);
}
@media (min-width: 700px) {
  .contribution-hub__modes { grid-template-columns: repeat(4, minmax(0, 1fr)); }
}
</style>
