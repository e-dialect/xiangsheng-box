<template>
  <view
    v-if="active"
    class="suggestion"
    role="dialog"
    aria-modal="true"
    aria-label="词条修订建议"
    @keydown.esc.stop.prevent="back"
  >
    <view
      class="suggestion__panel"
      :aria-hidden="picking"
    >
      <view class="suggestion__row">
        <text class="suggestion__title">
          修订「{{ snapshot.writing || '未标写法' }}」
        </text>
        <BaseButton
          size="small"
          variant="ghost"
          text="关闭"
          @click="close"
        />
      </view>
      <scroll-view
        scroll-y
        class="suggestion__body"
      >
        <view
          class="suggestion__row"
          role="group"
          aria-label="修订字段"
        >
          <BaseButton
            v-for="item in fields"
            :key="item.key"
            :variant="field === item.key ? 'primary' : 'ghost'"
            :aria-pressed="field === item.key"
            :text="item.title"
            :disabled="sending"
            size="small"
            @click="chooseField(item.key)"
          />
        </view>
        <view class="suggestion__card">
          原文
          <view class="suggestion__value">
            {{ original || '尚未填写' }}
          </view>
        </view>
        <BaseLoading
          v-if="loadingPoints"
          text="加载方言点…"
        />
        <EmptyState
          v-else-if="!dialects.length"
          title="暂时无法获取方言点"
          action-text="重新加载"
          @action="loadPoints"
        />
        <BaseButton
          v-else
          block
          variant="ghost"
          :disabled="sending"
          :text="pointLabel"
          @click="picking = true"
        />
        <view
          v-if="point && !enabled"
          class="suggestion__error"
        >
          该方言点暂未开放修订，请稍后再试。
        </view>
        <BaseForm
          ref="form"
          :data="form"
          :rules="rules"
        >
          <BaseField
            v-model="form.proposed_value"
            required
            name="proposed_value"
            label="建议改为"
            :type="field === 'writing' ? 'text' : 'textarea'"
            :maxlength="field === 'writing' ? 160 : 2000"
            :disabled="sending"
            placeholder="填写完整的新内容"
          />
          <BaseField
            v-model="form.explanation"
            required
            name="explanation"
            label="修订说明"
            type="textarea"
            :maxlength="2000"
            :disabled="sending"
            placeholder="哪里需要改？当地人怎么说？"
          />
          <BaseField
            v-model="form.source"
            required
            name="source"
            label="依据或来源"
            :maxlength="1000"
            :disabled="sending"
            placeholder="如当地口述、书名与页码"
          />
        </BaseForm>
        <view
          v-if="notice"
          role="status"
          :class="{ 'suggestion__error': failed }"
        >
          {{ notice }}
        </view>
        <BaseButton
          block
          text="提交修订建议"
          :loading="sending"
          :disabled="sending || !enabled"
          @click="send"
        />
        <view class="suggestion__row">
          <text class="suggestion__title">
            我对这个词的建议
          </text>
          <BaseButton
            variant="text"
            size="small"
            text="刷新回执"
            :disabled="loadingHistory || sending"
            @click="loadHistory"
          />
        </view>
        <BaseLoading v-if="loadingHistory" />
        <EmptyState
          v-else-if="historyError"
          title="暂时无法获取回执"
          action-text="重试"
          @action="loadHistory"
        />
        <view v-else-if="!history.length">
          还没有提交记录
        </view>
        <view
          v-for="row in history"
          :key="row.id"
          class="suggestion__card"
        >
          <view>
            {{ labels[row.field] }} · {{ statuses[row.status] || '状态待确认' }}
            · {{ pointName(row.dialect_id) }}
          </view>
          <view class="suggestion__value">
            {{ row.proposed_value }}
          </view>
          <view v-if="row.review_reason">
            审核说明：{{ row.review_reason }}
          </view>
        </view>
      </scroll-view>
    </view>
    <DialectSelector
      v-if="picking"
      v-model:visible="picking"
      :value="point?.id || ''"
      :dialects="dialects"
      :owner-scope="account"
      :allow-profile-fallback="false"
      title="选择这条建议适用的方言点"
      @change="choosePoint"
    />
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseField from '@/components/BaseField.vue';
import BaseForm from '@/components/BaseForm.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import DialectSelector from '@/components/DialectSelector.vue';
import EmptyState from '@/components/EmptyState.vue';
import { dialectBreadcrumb } from '@/utils/dialectTree';
import { listAllDialects } from '@/services/guantou';
import { readAppSession, captureSessionCheck } from '@/services/session';
import {
  observeStationActions, refreshStationActionOnDenial, stationActionEnabled,
} from '@/services/capabilities';
import { listEntrySuggestions, submitEntrySuggestion } from '@/services/entrySuggestions';

const labels = { summary: '词条大意', writing: '主要写法' };
const emptyForm = () => ({ proposed_value: '', explanation: '', source: '' });
const owner = () => String(readAppSession().id || '');

export default {
  name: 'EntrySuggestionSheet',
  components: {
    BaseButton, BaseField, BaseForm, BaseLoading, DialectSelector, EmptyState,
  },
  props: { entry: { type: Object, required: true } },
  emits: ['close'],
  data() {
    return {
      labels,
      fields: Object.entries(labels).map(([key, title]) => ({ key, title })),
      statuses: { accepted: '已采纳', returned: '已退回', pending: '待审核' },
      active: true,
      account: owner(),
      snapshot: {
        id: this.entry.id,
        version: this.entry.updated_at,
        writing: this.entry.display_writing,
        summary: this.entry.summary,
      },
      field: 'summary',
      form: emptyForm(),
      savedForms: {},
      rules: {
        proposed_value: [{ required: true, message: '请填写新内容' }],
        explanation: [{ required: true, message: '请说明修订理由' }],
        source: [{ required: true, message: '请填写依据或来源' }],
      },
      picking: false,
      dialects: [],
      point: null,
      loadingPoints: false,
      loadingHistory: false,
      historyError: false,
      history: [],
      sending: false,
      failed: false,
      notice: '',
    };
  },
  computed: {
    viewer: owner,
    original() { return this.snapshot[this.field]; },
    enabled() { return !!this.point && stationActionEnabled('correction', this.point.id); },
    pointLabel() {
      return this.point ? this.pointName(this.point.id) : '请选择方言点（必填）';
    },
    sameEntry() {
      return this.snapshot.id === this.entry.id && this.snapshot.version === this.entry.updated_at
        && this.snapshot.writing === this.entry.display_writing
        && this.snapshot.summary === this.entry.summary;
    },
  },
  watch: {
    viewer() { this.close(); },
    sameEntry(same) { if (!same) this.close(); },
  },
  mounted() {
    this.sessionValid = captureSessionCheck();
    if (!this.current()) return;
    this.loadPoints();
    this.loadHistory();
  },
  beforeUnmount() {
    this.active = false;
    this.stopObserving?.();
  },
  methods: {
    current() {
      if (this.active && (!this.account || this.account !== owner() || !this.sessionValid())) {
        this.close();
      }
      return this.active && this.sameEntry;
    },
    back() {
      if (this.picking) this.picking = false;
      else this.close();
    },
    close() {
      if (!this.active) return;
      this.active = false;
      this.$emit('close');
    },
    pointName(id) {
      const point = this.dialects.find((row) => row.id === id);
      return point ? dialectBreadcrumb(point, this.dialects) : `方言点 #${id}`;
    },
    choosePoint({ value }) {
      if (this.sending) return;
      this.stopObserving?.();
      this.point = this.dialects.find((row) => row.id === value);
      this.stopObserving = this.point && observeStationActions(value);
      this.notice = '';
    },
    chooseField(key) {
      if (this.sending || this.field === key) return;
      this.savedForms[this.field] = this.form;
      this.field = key;
      this.notice = '';
      this.form = this.savedForms[key] || emptyForm();
      delete this.savedForms[key];
      this.$refs.form.clearValidate();
    },
    async loadPoints() {
      if (this.loadingPoints || !this.current()) return;
      this.loadingPoints = true;
      try {
        const rows = await listAllDialects(this.current, { silent: true });
        if (this.current()) this.dialects = rows;
      } catch {
        if (this.current()) this.dialects = [];
      } finally {
        if (this.current()) this.loadingPoints = false;
      }
    },
    async loadHistory() {
      if (!this.current()) return;
      const revision = (this.historyRevision || 0) + 1;
      this.historyRevision = revision;
      const current = () => this.current() && revision === this.historyRevision;
      this.loadingHistory = true;
      this.historyError = false;
      try {
        const result = await listEntrySuggestions(this.snapshot.id, current);
        if (!Array.isArray(result?.results)) throw new Error();
        if (current()) this.history = result.results;
      } catch {
        if (current()) this.historyError = true;
      } finally {
        if (current()) this.loadingHistory = false;
      }
    },
    async send() {
      if (this.sending || !this.current() || !this.enabled) return;
      this.sending = true;
      this.notice = '';
      this.failed = true;
      const { id, version } = this.snapshot;
      try {
        const valid = await this.$refs.form.validate();
        if (!this.current() || !this.enabled || valid !== true) return;
        const proposal = this.form.proposed_value.trim();
        const explanation = this.form.explanation.trim();
        const source = this.form.source.trim();
        if (!version || typeof this.original !== 'string') {
          this.notice = '缺少词条版本或原文，请刷新词条后重试';
          return;
        }
        if (!proposal || !explanation || !source) {
          this.notice = '请填写新内容、修订说明和依据或来源';
          return;
        }
        if (proposal === this.original.trim()) {
          this.notice = '建议内容与原文相同';
          return;
        }
        const receipt = await submitEntrySuggestion(id, {
          field: this.field,
          entry_version: version,
          original_value: this.original,
          proposed_value: proposal,
          dialect_id: this.point.id,
          explanation,
          source,
        }, this.current);
        if (!this.current()) return;
        if (receipt?.id && receipt.status === 'pending') {
          this.failed = false;
          this.notice = '已提交，等待审核。可在下方查看回执。';
          this.form = emptyForm();
          this.$refs.form.clearValidate();
        } else this.notice = '未收到提交确认，请刷新回执后再试';
        this.loadHistory();
      } catch (error) {
        if (this.current()) {
          refreshStationActionOnDenial(error, 'correction', this.point.id);
          this.notice = error.message || '提交失败，请刷新回执后再试';
        }
      } finally {
        if (this.current()) this.sending = false;
      }
    },
  },
};
</script>

<style scoped>
.suggestion {
  position: fixed;
  z-index: 11000;
  inset: 0;
  display: flex;
  align-items: flex-end;
  justify-content: center;
  background: rgba(0, 0, 0, 0.44);
}
.suggestion__panel {
  width: 100%;
  max-width: 620px;
  padding: 0 var(--space-4) calc(var(--space-4) + env(safe-area-inset-bottom));
  box-sizing: border-box;
  background: var(--surface-color);
  color: var(--text-color);
  border-radius: var(--radius-xl) var(--radius-xl) 0 0;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.suggestion__body { height: 72vh; overscroll-behavior: contain; }
.suggestion__row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  padding: var(--space-3) 0;
}
.suggestion__title {
  flex: 1;
  min-width: 0;
  font-weight: 700;
  font-size: var(--font-size-lg);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.suggestion__card {
  padding: var(--space-3);
  background: var(--surface-subtle-color);
  border-radius: var(--radius-md);
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
  margin-bottom: var(--space-3);
}
.suggestion__value { color: var(--text-color); white-space: pre-wrap; }
.suggestion__error { color: var(--danger-color); }
</style>
