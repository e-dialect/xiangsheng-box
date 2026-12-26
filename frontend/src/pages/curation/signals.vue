<template>
  <PageShell title="乡音反馈分歧">
    <view class="signals">
      <BaseButton
        v-if="entryId"
        size="small"
        variant="ghost"
        :text="'当前词条 #' + entryId + ' · 查看全部词条'"
        :disabled="busy"
        @click="showAll"
      />
      <view
        class="signal-actions"
        role="group"
        aria-label="处理进度"
      >
        <BaseButton
          v-for="tab in tabs"
          :key="tab.value"
          size="small"
          :text="tab.label"
          :variant="closed === tab.value ? 'primary' : 'ghost'"
          :aria-pressed="closed === tab.value"
          :disabled="busy"
          @click="load(1, tab.value)"
        />
        <BaseButton
          size="small"
          variant="text"
          text="刷新"
          :disabled="busy"
          @click="load(page, closed)"
        />
      </view>
      <view class="signal-note">
        按大家自选的主口音统计。同一个人对多段录音意见不同，只计入异读或异词。
      </view>
      <BaseLoading
        v-if="loading"
        text="正在核对反馈…"
      />
      <EmptyState
        v-else-if="error"
        :title="error"
        action-text="重新加载"
        @action="load(page, closed)"
      />
      <EmptyState
        v-else-if="!rows.length"
        :title="closed ? '暂无已处理的反馈' : '暂无待核对的分歧'"
      />
      <template v-else>
        <view class="signal-note">
          第 {{ page }} 页 · 共 {{ count }} 组
        </view>
        <view
          v-for="row in rows"
          :key="row.group_id"
          class="signal-card"
        >
          <view class="signal-heading">
            <text>{{ row.area.name }}</text>
            <text>{{ labels[row.decision] }}</text>
          </view>
          <view class="signal-summary">
            {{ row.summary || '词条 #' + row.entry_id }}
          </view>
          <view>
            同音 {{ row.agree }} 人 · 异读或异词 {{ row.dissent }} 人
          </view>
          <view class="signal-breakdown">
            <view
              v-for="accent in row.accents"
              :key="accent.id"
              class="signal-heading"
            >
              <text>{{ accent.name }}</text>
              <text>同音 {{ accent.agree }} · 异读或异词 {{ accent.dissent }}</text>
            </view>
          </view>
          <view class="signal-actions">
            <BaseButton
              size="small"
              variant="text"
              text="查看词条"
              :disabled="busy"
              @click="openDetail(row.entry_id, false)"
            />
            <BaseButton
              v-for="id in row.recording_ids"
              :key="id"
              size="small"
              variant="text"
              :text="'听录音 #' + id"
              :disabled="busy"
              @click="openDetail(id, true)"
            />
          </view>
          <view class="signal-options">
            <BaseButton
              v-for="choice in row.choices"
              :key="choice.value"
              size="small"
              block
              :text="choice.label"
              :variant="choice.value === 'dismiss' ? 'danger-ghost' : 'ghost'"
              :disabled="busy"
              @click="decide(row, choice.value)"
            />
          </view>
        </view>
        <view
          v-if="page > 1 || hasNext"
          class="signal-actions"
        >
          <BaseButton
            variant="ghost"
            text="上一页"
            :disabled="busy || page <= 1"
            @click="load(page - 1, closed)"
          />
          <BaseButton
            variant="ghost"
            text="下一页"
            :disabled="busy || !hasNext"
            @click="load(page + 1, closed)"
          />
        </view>
      </template>
    </view>
  </PageShell>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import PageShell from '@/components/PageShell.vue';
import { CAPABILITIES, ensureCapability } from '@/services/capabilities';
import { cancelConfirmation, confirm, notifySuccess } from '@/services/feedback';
import { openPage, ROUTES } from '@/services/navigation';
import { captureSessionCheck, readAppSession } from '@/services/session';
import { request } from '@/utils/httpClient';

const endpoint = '/curation/usage-signals/';
const labels = {
  coexist: '本地有并存读法',
  subregions: '按子片核对',
  audio: '待补真人录音',
  dismiss: '不采用本组反馈',
  open: '待核对',
};
const choices = Object.entries(labels).map(([value, label]) => ({
  value, label: value === 'open' ? '撤销处理' : label,
}));
const options = { loading: false, silent: true, visitor: false };

// Keep raw responses and revision tokens out of the mini-program view layer.
function card({
  group_id: groupId, entry_id: entryId, area, decision, summary, agree, dissent,
  accents, recording_ids: recordingIds,
}) {
  return {
    group_id: groupId,
    entry_id: entryId,
    summary,
    area: { name: area.name },
    decision,
    agree,
    dissent,
    accents: accents.map((item) => ({
      id: item.id, name: item.name, agree: item.agree, dissent: item.dissent,
    })),
    recording_ids: recordingIds.filter((id) => Number.isSafeInteger(id) && id > 0),
    choices: choices.filter((choice) => choice.value !== decision),
  };
}

export default {
  name: 'MobileSignals',
  components: {
    BaseButton, BaseLoading, EmptyState, PageShell,
  },
  data() {
    return {
      labels,
      tabs: [{ value: 0, label: '待核对' }, { value: 1, label: '已处理' }],
      entryId: null,
      closed: 0,
      page: 1,
      count: 0,
      hasNext: false,
      rows: [],
      loading: false,
      busy: false,
      error: '',
    };
  },
  computed: {
    account() { return String(readAppSession().id || ''); },
  },
  watch: {
    account() { this.clear('账号已变更，请重新加载。'); },
  },
  onLoad(query = {}) {
    const id = Number(query.entry_id);
    this.entryId = Number.isSafeInteger(id) && id > 0 ? id : null;
  },
  onShow() { this.load(this.page, this.closed); },
  onHide() { this.clear(); },
  beforeUnmount() { this.clear(); },
  methods: {
    showAll() {
      if (this.busy) return;
      this.entryId = null;
      this.load(1, this.closed);
    },
    clear(message = '') {
      cancelConfirmation(this);
      this.current = null;
      this.revisions = null;
      this.rows = [];
      this.count = 0;
      this.hasNext = false;
      this.error = message;
      this.loading = false;
      this.busy = false;
    },
    failed(error) {
      if (error?.statusCode === 409) {
        this.clear('反馈有变化，请刷新后重新核对。');
      } else if ([401, 403].includes(error?.statusCode)) {
        this.clear('请检查当前账号的登录状态和整理权限。');
      } else {
        this.clear('未能确认最新状态，请重新加载后核对。');
      }
    },
    async load(page, closed) {
      if (this.busy) return;
      this.clear();
      if (!this.account) {
        this.error = '请先登录整理账号。';
        return;
      }
      if (!ensureCapability(CAPABILITIES.CURATION_WORKBENCH, 'curation')) {
        this.error = '整理工作台正在维护，请稍后再试。';
        return;
      }
      this.page = page;
      this.closed = closed;
      this.loading = true;
      const valid = captureSessionCheck();
      const current = () => {
        if (this.current !== current) return false;
        if (valid()) return true;
        this.clear('登录状态已变更，请重新加载。');
        return false;
      };
      this.current = current;
      try {
        const query = { page, closed };
        if (this.entryId) query.entry_id = this.entryId;
        const data = await request('GET', endpoint, query, {
          ...options, canPresent: current,
        });
        if (!current()) return;
        this.revisions = new Map(data.results.map((row) => [row.group_id, row.revision]));
        this.rows = data.results.map(card);
        this.count = data.count;
        this.page = data.page;
        this.hasNext = data.has_next;
      } catch (error) {
        if (current()) this.failed(error);
      } finally {
        if (current()) this.loading = false;
      }
    },
    openDetail(id, recording) {
      if (this.busy || !this.current?.()) return;
      openPage(recording ? ROUTES.recordingDetail : ROUTES.entryDetail, { id });
    },
    async decide(row, decision) {
      const { current } = this;
      if (this.busy || !current?.() || !this.rows.includes(row)) return;
      const choice = row.choices.find((item) => item.value === decision);
      const revision = this.revisions.get(row.group_id);
      if (!choice || !revision) return;
      this.busy = true;
      try {
        const accepted = await confirm({
          owner: this,
          title: `确认${choice.label}？`,
          content: `${row.area.name} · 词条 #${row.entry_id}（同音 ${row.agree} 人，异读或异词 ${row.dissent} 人）。将从「${labels[row.decision]}」改为「${labels[decision]}」，可能影响词条公开提示。`,
          confirmText: '确认处理',
          danger: decision === 'dismiss',
        });
        if (!current() || !accepted) return;
        if (!ensureCapability(CAPABILITIES.CURATION_WORKBENCH, 'curation')) {
          this.clear('整理工作台正在维护，请稍后再试。');
          return;
        }
        const url = this.entryId ? `${endpoint}?entry_id=${this.entryId}` : endpoint;
        const result = await request('POST', url, {
          group_id: row.group_id, decision, revision,
        }, { ...options, canPresent: current });
        if (!current()) return;
        if (result?.group_id !== row.group_id || result.decision !== decision) throw new Error();
        notifySuccess('已记录处理结果');
        this.busy = false;
        await this.load(this.page, this.closed);
      } catch (error) {
        if (current()) this.failed(error);
      } finally {
        if (current()) this.busy = false;
      }
    },
  },
};
</script>

<style scoped>
.signals {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-3);
  color: var(--text-color);
  overflow-wrap: anywhere;
  line-height: 1.6;
}
.signal-actions, .signal-heading {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
}
.signal-heading {
  justify-content: space-between;
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}
.signal-note {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}
.signal-card {
  background: var(--surface-color);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  padding: var(--space-3);
}
.signal-summary {
  font-size: var(--font-size-lg);
  font-weight: 700;
  margin: var(--space-2) 0;
}
.signal-breakdown {
  background: var(--surface-subtle-color);
  border-radius: var(--radius-md);
  padding: var(--space-2);
  margin: var(--space-2) 0;
}
.signal-options {
  margin-top: var(--space-3);
  display: grid;
  gap: var(--space-2);
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 135px), 1fr));
}
</style>
