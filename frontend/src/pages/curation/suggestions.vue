<template>
  <PageShell title="审核读者建议">
    <view class="suggestions">
      <BaseButton
        v-if="entryId"
        size="small"
        variant="ghost"
        text="查看全部词条的建议"
        :disabled="busy"
        @click="showAll"
      />
      <view class="choices">
        <BaseButton
          v-for="tab in tabs"
          :key="tab.kind"
          :variant="kind === tab.kind ? 'primary' : 'ghost'"
          :text="tab.label"
          :aria-pressed="String(kind === tab.kind)"
          :disabled="busy"
          @click="switchKind(tab.kind)"
        />
      </view>
      <BaseLoading
        v-if="loading"
        text="核对地区权限…"
      />
      <EmptyState
        v-else-if="error"
        :title="error"
        action-text="刷新待办"
        @action="load(conflict?.page || 1)"
      />
      <EmptyState
        v-else-if="!rows.length"
        title="没有待审核的建议"
        action-text="刷新"
        @action="load(1)"
      />
      <view
        v-for="row in rows"
        :key="row.id"
        class="proposal"
      >
        <view class="choices">
          <text class="title">
            {{ row.writing || '暂无公开写法' }} · {{ row.dialect }} · {{ subject(row) }}
          </text>
          <BaseButton
            size="small"
            variant="ghost"
            text="查看词条"
            :disabled="busy"
            @click="openEntry(row.entry_id)"
          />
        </view>
        <template v-if="kind === 'entry'">
          <view class="muted">
            原文「{{ row.original_value || '尚未填写' }}」
          </view>
          <view>建议改为「{{ row.proposed_value }}」</view>
          <view>依据 · {{ row.source }}</view>
        </template>
        <template v-else>
          <view>提交时的读音 · {{ row.sound || '未标音' }}</view>
          <view>{{ strata(row.units) }}</view>
        </template>
        <view
          v-if="row.version_changed"
          role="status"
        >
          {{ kind === 'register' ? '写法或读音已有更新' : '词条原文或版本已有更新' }}，无法直接采纳。请核对后退回，说明需要重新提交的原因。
        </view>
        <view v-if="row.explanation">
          说明 · {{ row.explanation }}
        </view>
        <template v-if="selected === row.id">
          <BaseForm
            ref="reviewForm"
            :data="form"
            :rules="rules"
          >
            <BaseField
              v-model="form.reason"
              label="给建议人的审核说明"
              name="reason"
              type="textarea"
              :maxlength="1000"
              required
              :disabled="busy"
            />
          </BaseForm>
          <view class="choices">
            <BaseButton
              variant="ghost"
              text="退回"
              :disabled="busy"
              @click="decide(row, 'returned')"
            />
            <BaseButton
              text="采纳并公开修改"
              :disabled="busy || row.version_changed"
              @click="decide(row, 'accepted')"
            />
          </view>
        </template>
        <BaseButton
          v-else
          variant="ghost"
          text="填写审核意见"
          :disabled="busy"
          @click="select(row)"
        />
      </view>
      <view
        v-if="!error && (page > 1 || more)"
        class="choices"
      >
        <BaseButton
          text="上一页"
          :disabled="busy || page === 1"
          @click="load(page - 1)"
        />
        <BaseButton
          text="下一页"
          :disabled="busy || !more"
          @click="load(page + 1)"
        />
      </view>
    </view>
  </PageShell>
</template>

<script>
import PageShell from '@/components/PageShell.vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseForm from '@/components/BaseForm.vue';
import BaseField from '@/components/BaseField.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import { reviewSession, reviewError } from '@/services/curationReview';
import { cancelConfirmation, confirm, notifySuccess } from '@/services/feedback';
import { openPage, ROUTES } from '@/services/navigation';
import { captureSessionCheck } from '@/services/session';
import { CAPABILITIES, ensureCapability } from '@/services/capabilities';
import request from '@/utils/request';

const path = '/curation/suggestions/';
const options = { visitor: false, loading: false };
function initial() {
  return {
    conflict: null,
    selected: null,
    form: { reason: '' },
    loading: false,
    busy: false,
    error: '',
    rows: [],
    page: 1,
    more: false,
  };
}

export default {
  components: {
    PageShell, BaseButton, BaseForm, BaseField, BaseLoading, EmptyState,
  },
  mixins: [reviewSession],
  data: () => ({
    ...initial(),
    entryId: null,
    kind: 'entry',
    tabs: [{ kind: 'entry', label: '词条修订' }, { kind: 'register', label: '文白读' }],
    rules: { reason: [{ required: true, message: '请填写审核说明' }] },
  }),
  onLoad(query = {}) {
    const id = Number(query.entry_id);
    this.entryId = Number.isSafeInteger(id) && id > 0 ? id : null;
  },
  onShow() { this.load(1); },
  methods: {
    showAll() {
      if (this.busy) return;
      this.entryId = null;
      this.load(1);
    },
    resetReview() { cancelConfirmation(this); Object.assign(this, initial()); },
    sessionChanged() { this.error = '登录状态已变更，请重新核对权限'; },
    openEntry(id) { openPage(ROUTES.entryDetail, { id }); },
    subject(row) {
      if (this.kind === 'register') return '逐字文白读';
      return row.field === 'writing' ? '主要写法' : '词条大意';
    },
    strata(units) {
      const labels = { literary: '文读', colloquial: '白读' };
      return units.map((unit) => unit.character + (labels[unit.stratum] || '待核')).join(' · ');
    },
    switchKind(kind) {
      if (this.busy || this.kind === kind) return;
      this.kind = kind;
      this.load(1);
    },
    select(row) {
      this.selected = row.id;
      this.form = { reason: '' };
    },
    enabled() {
      if (ensureCapability(CAPABILITIES.CURATION_WORKBENCH, 'curation')) return true;
      this.clearReview();
      this.error = '整理工作台正在维护，请稍后再试';
      return false;
    },
    async load(page) {
      if (this.busy) return;
      const draft = this.conflict;
      this.clearReview();
      if (!this.enabled()) return;
      if (!uni.getStorageSync('token')) {
        this.error = '请先登录整理员账号';
        return;
      }
      const current = this.reviewGuard();
      this.loading = true;
      try {
        const query = { kind: this.kind, page };
        if (this.entryId) query.entry_id = this.entryId;
        const result = await request.get(path, query, true, options);
        if (!current()) return;
        this.rows = result.results;
        if (draft?.kind === this.kind && draft.current()
          && this.rows.some((row) => row.id === draft.id && row.entry_id === draft.entryId)) {
          this.selected = draft.id;
          this.form = { reason: draft.reason };
        }
        this.page = result.page;
        this.more = result.has_next;
      } catch (err) {
        if (current()) this.error = reviewError(err);
      } finally {
        if (current()) this.loading = false;
      }
    },
    async decide(row, status) {
      if (this.busy || row.id !== this.selected || !this.rows.includes(row)
        || (status === 'accepted' && row.version_changed) || !this.enabled()) return;
      const current = this.reviewGuard();
      this.busy = true;
      try {
        const ref = this.$refs.reviewForm;
        const form = Array.isArray(ref) ? ref[0] : ref;
        this.form.reason = this.form.reason.trim();
        if (await form.validate() !== true || !current()) return;
        const accepted = await confirm({
          owner: this,
          title: status === 'accepted' ? '采纳这条建议并公开修改？' : '退回这条建议？',
          content: this.form.reason,
        });
        if (!accepted || !current() || !this.enabled()) return;
        await request.post(`${path}${this.kind}/${row.id}/`, {
          status, reason: this.form.reason,
        }, true, { ...options, expectedStatus: 200 });
        if (!current()) return;
        notifySuccess(status === 'accepted' ? '已采纳并通知建议人' : '已退回并通知建议人');
        this.busy = false;
        this.load(this.page);
      } catch (err) {
        if (!current()) return;
        const { reason } = this.form;
        const { page } = this;
        this.clearReview();
        if (err.statusCode === 409) {
          this.conflict = {
            kind: this.kind,
            id: row.id,
            entryId: row.entry_id,
            reason,
            page,
            current: captureSessionCheck(),
          };
          this.error = err.message && !err.message.includes('HTTP 409')
            ? err.message : '建议或原文已变化，请刷新后核对';
        } else this.error = reviewError(err);
      } finally {
        if (current()) this.busy = false;
      }
    },
  },
};
</script>

<style scoped>
.suggestions, .proposal {
  display: grid;
  gap: var(--space-3);
  min-width: 0;
}
.suggestions { max-width: 640px; margin: 0 auto; padding: var(--space-3); }
.proposal {
  padding: var(--space-4);
  border: 1px solid var(--border-color);
  border-radius: 16px;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.choices {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  align-items: center;
  justify-content: space-between;
}
.title { font-weight: 600; }
.muted { color: var(--text-secondary-color); }
</style>
