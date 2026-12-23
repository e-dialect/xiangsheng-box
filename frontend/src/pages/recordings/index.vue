<template>
  <AppShell
    title="录语料"
    active="record"
    :scope-label="dialect?.name || '设置主方言'"
    :action-text="session.id ? '草稿箱（' + draftCount + '）' : '本机草稿'"
    @scope="goMine()"
    @action="goRecordingDrafts()"
  >
    <template #companion>
      <scroll-view
        v-if="session.id && active"
        scroll-y
        class="contribution-companion"
      >
        <view class="contribution-companion__body">
          <view
            v-if="dialect?.id"
            class="contribution-companion__section"
          >
            <text class="contribution-companion__title">
              本片区缺音进度
            </text>
            <text role="status">
              {{ dialect.name }} · {{ progress }}
            </text>
            <text class="contribution-companion__title">
              本次献声回执
            </text>
            <text>本片区已提交 {{ receiptCount }} 道题卡</text>
            <text class="contribution-companion__note">
              按本次会话最近 {{ PROMPT_RECEIPT_LIMIT }} 道题卡的回执统计，审核结果以贡献履历为准。
            </text>
          </view>
          <view class="contribution-companion__section">
            <text class="contribution-companion__title">
              本地草稿速览
            </text>
            <text class="contribution-companion__note">
              {{ draftCount ? '仅显示本机最近编辑的草稿' : '当前账号在本机还没有草稿' }}
            </text>
            <view
              v-for="draft in previews"
              :key="draft.id"
              class="contribution-companion__draft"
            >
              <text>{{ draft.title }}</text>
              <BaseButton
                variant="ghost"
                size="small"
                text="继续编辑"
                :aria-label="'继续编辑：' + draft.title"
                @click="resume(draft)"
              />
            </view>
            <BaseButton
              v-if="draftCount > previews.length"
              variant="text"
              text="查看全部草稿"
              @click="goRecordingDrafts()"
            />
          </view>
          <CoverageMatrixCard
            v-if="layoutState.isSplitView && dialect?.id"
            :owner="session.id"
            :dialect="dialect"
          />
        </view>
      </scroll-view>
    </template>
    <view
      class="contribution-hub"
      :class="{ 'contribution-hub--single': !layoutState.isSplitView }"
    >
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
        @queue-change="queue = $event"
      />
      <EmptyState
        v-else-if="session.id"
        title="先设置主方言即可查看当地题卡"
        action-text="打开我的账户"
        @action="goMine()"
      />
      <CoverageMatrixCard
        v-if="!layoutState.isSplitView && session.id && active && dialect?.id"
        class="contribution-hub__sample"
        :owner="session.id"
        :dialect="dialect"
      />
    </view>
  </AppShell>
</template>

<script setup>
import { computed, ref, watch } from 'vue';
import {
  onHide, onShow, onUnload,
} from '@dcloudio/uni-app';
import AppShell from '@/components/AppShell.vue';
import CoverageMatrixCard from '@/components/atlas/CoverageMatrixCard.vue';
import BaseButton from '@/components/BaseButton.vue';
import EmptyState from '@/components/EmptyState.vue';
import { requireAuth, takeResumedEditor } from '@/services/authGuard';
import { CAPABILITIES, ensureCapability, hydrateCapabilities } from '@/services/capabilities';
import { getDialectCapabilities, useDialectCapabilities } from '@/services/dialectCapabilities';
import { notify } from '@/services/feedback';
import { layoutState } from '@/services/layoutState';
import { goMine, goRecord, goRecordingDrafts } from '@/services/navigation';
import { listRecordingDrafts } from '@/services/recordingDrafts';
import { captureSessionCheck, readAppSession } from '@/services/session';
import { promptReceiptCount, PROMPT_RECEIPT_LIMIT } from './services/promptReceipts';
import ContributionCards from './components/ContributionCards.vue';

const mode = ref('prompt');
const active = ref(false);
const session = computed(readAppSession);
const dialect = computed(() => session.value.user?.primary_dialect);
const caps = useDialectCapabilities(() => dialect.value?.qualified_code);
let choiceVersion = 0;
const modes = computed(() => [
  { key: 'prompt', label: '题卡快录', sheet: true },
  { key: 'peer', label: '同乡核音', sheet: true },
  { key: 'free', label: '自由随手录' },
  ...(caps.hasArticleWrite || caps.hasEntryCreate || caps.hasCorrections
    ? [{ key: 'write', label: '写词与专栏' }] : []),
]);
const queue = ref(null);
const receiptCount = ref(0);
const draftCount = ref(0);
const previews = ref([]);
const progress = computed(() => {
  if (mode.value !== 'prompt') return '切换到题卡快录查看进度';
  if (queue.value?.remaining) return `本批还有 ${queue.value.remaining} 题待录`;
  if (!queue.value || queue.value.loading) return '正在读取题卡';
  if (queue.value.failed) return '题卡暂时无法读取';
  return queue.value.more ? '本批已看完，可继续查找' : '当前没有更多待录题卡';
});

function refreshLocal() {
  const id = active.value && session.value.id;
  const drafts = id ? listRecordingDrafts(`user:${id}`) : [];
  draftCount.value = drafts.length;
  previews.value = drafts.slice(0, 3).map((item) => ({
    id: item.id,
    owner: item.owner,
    title: item.form.original_gloss || item.form.original_writing || '未命名乡音',
  }));
  receiptCount.value = id && dialect.value?.id ? promptReceiptCount(dialect.value.id) : 0;
}

function resume(draft) {
  const { id } = readAppSession();
  if (!active.value || !id || draft.owner !== `user:${id}`) return;
  if (!listRecordingDrafts(draft.owner).some((item) => item.id === draft.id)) {
    refreshLocal();
    return;
  }
  goRecord({ draft_id: draft.id });
}

watch([() => session.value.id, () => dialect.value?.id, mode], () => { queue.value = null; });
watch([active, session, dialect, () => layoutState.detailTarget], refreshLocal);

function openChoice(key, permissions = caps) {
  if (key === 'write') {
    const canCorrect = permissions.hasEntryCreate || permissions.hasCorrections;
    if (!permissions.hasArticleWrite && !canCorrect) {
      notify({ title: '当前方言暂不开放写词与专栏' });
      return;
    }
    goRecord({ tab: permissions.hasArticleWrite ? 'write' : 'correct' }, { standalone: true });
    return;
  }
  const capability = key === 'peer' ? CAPABILITIES.USAGE_ATTESTATION : CAPABILITIES.RECORDING;
  if (!ensureCapability(capability, 'record')) return;
  if (key === 'free') goRecord({}, { standalone: true });
  else mode.value = key;
}

function select(key) {
  choiceVersion += 1;
  const context = { page: 'main_navigation', contributionMode: key };
  if (requireAuth('record_recording', context)) openChoice(key);
}

async function resumeChoice() {
  const resumed = takeResumedEditor('record_recording', { page: 'main_navigation' });
  const key = resumed?.contributionMode;
  if (!['prompt', 'peer', 'free', 'write'].includes(key)) return;
  const currentSession = captureSessionCheck();
  choiceVersion += 1;
  const version = choiceVersion;
  const code = dialect.value?.qualified_code;
  let permissions = caps;
  if (key === 'write') permissions = await getDialectCapabilities(code, { force: true });
  else await hydrateCapabilities();
  if (!active.value || version !== choiceVersion || !currentSession()
    || code !== dialect.value?.qualified_code) return;
  openChoice(key, permissions);
}

function hideHub() {
  active.value = false;
  choiceVersion += 1;
}

onShow(() => {
  active.value = true;
  if (session.value.id) resumeChoice();
});
onHide(hideHub);
onUnload(hideHub);
</script>

<style scoped>
.contribution-hub { display: grid; width: 100%; min-width: 0; gap: var(--space-3); }
.contribution-hub__sample { margin-top: var(--space-1); min-width: 0; }
.contribution-hub__modes {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--space-2);
}
.contribution-hub--single { max-width: 48rem; margin-inline: auto; }
@media (min-width: 700px) {
  .contribution-hub--single .contribution-hub__modes {
    grid-template-columns: repeat(4, minmax(0, 1fr));
  }
}
.contribution-companion { height: 100%; min-width: 0; }
.contribution-companion__body {
  display: grid;
  gap: var(--space-3);
  padding: calc(var(--header-inset) + 16px) clamp(12px, 3vw, 32px) 24px;
}
.contribution-companion__section {
  display: grid;
  gap: var(--space-2);
  padding: clamp(12px, 2vw, 24px);
  min-width: 0;
  background: var(--surface-color);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  overflow-wrap: anywhere;
}
.contribution-companion__title { font-weight: 700; font-size: var(--font-size-lg); }
.contribution-companion__note { color: var(--muted-color); font-size: var(--font-size-sm); }
.contribution-companion__draft {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: var(--space-2);
  border-top: 1px solid var(--border-color);
  padding-top: var(--space-2);
}
.contribution-companion__draft > text {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
</style>
