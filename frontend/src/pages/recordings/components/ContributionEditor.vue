<template>
  <view class="stream">
    <BaseLoading
      v-if="!features.ready && !features.failed"
      text="正在核对可用操作…"
    />
    <template v-else-if="owner">
      <view
        v-show="tab === 'correct'"
        class="station-panel"
      >
        <text class="station-title">
          {{ entry ? '词条纠错' : '补充一个词' }}
        </text>
        <view
          v-if="target"
          class="correction-target"
          role="link"
          tabindex="0"
          :aria-label="target.label"
          @tap="viewEntry"
          @keydown.enter.space.prevent="viewEntry"
        >
          <view>
            <view class="station-tools">
              <text class="station-title">
                {{ target.title }}
              </text>
              <text
                v-if="target.accent"
                class="station-note"
              >
                {{ target.accent }}
              </text>
            </view>
            <text
              v-if="target.summary"
              class="correction-target__summary"
            >
              {{ target.summary }}
            </text>
          </view>
          <text aria-hidden="true">
            ›
          </text>
        </view>
        <view
          v-else-if="entry"
          class="station-tools station-note"
          aria-live="polite"
        >
          <text>关联词条 · {{ entryLoading ? '正在读取' : '暂时无法读取，已保留关联' }}</text>
          <BaseButton
            v-if="!entryLoading"
            variant="text"
            size="small"
            icon="refresh"
            title="重新读取词条"
            aria-label="重新读取词条"
            :disabled="posting"
            @click="$emit('retry-entry')"
          />
        </view>
        <BaseButton
          v-if="!entry && features.hasCorrections"
          text="找词纠错"
          size="small"
          variant="ghost"
          @click="lookup"
        />
        <BaseForm
          v-if="canCorrect"
          :data="suggestion"
        >
          <BaseField
            v-model="suggestion.writing"
            name="writing"
            label="方言写法"
            :maxlength="160"
          />
          <slot
            v-if="active && tab === 'correct' && !entry && !posting"
            name="recording-options"
            :owner="owner"
            :writing="suggestion.writing"
            :body="suggestion.body"
          />
          <BaseField
            v-model="suggestion.body"
            name="body"
            label="释义、读音或修改建议"
            type="textarea"
            :maxlength="4000"
          />
          <BaseField
            v-model="suggestion.reason"
            name="reason"
            label="来源或当地说法（选填）"
            :maxlength="400"
            :error="sourceError"
          />
          <view
            v-if="senseId"
            class="station-note"
            role="status"
          >
            {{ senseNote }}
          </view>
          <BaseButton
            text="提交给词典编辑"
            :loading="posting"
            :disabled="!readyToCorrect"
            @click="correct"
          />
        </BaseForm>
        <text v-else>
          当前地区暂未开放这项操作。
        </text>
        <BaseButton
          text="我的补词与纠错"
          variant="ghost"
          size="small"
          @click="history"
        />
      </view>
      <view
        v-if="canWrite"
        v-show="tab === 'write'"
        class="station-panel"
      >
        <BaseForm :data="draft">
          <BaseField
            v-model="draft.title"
            name="title"
            label="标题"
            :maxlength="200"
          />
          <BaseField
            v-model="draft.description"
            name="description"
            label="摘要"
            :maxlength="500"
          />
          <BaseField
            v-model="draft.content"
            name="content"
            type="textarea"
            label="正文"
            :maxlength="50000"
          />
          <ArticleEntrySuggestions
            v-if="active && tab === 'write'"
            :content="draft.content"
            @insert="draft.content = $event"
          />
          <BaseButton
            text="提交审核"
            :loading="posting"
            :disabled="!draft.title.trim() || !draft.content.trim()"
            @click="publish"
          />
        </BaseForm>
      </view>
      <EmptyState
        v-else-if="tab === 'write'"
        title="投稿暂未开放"
      />
    </template>
    <EmptyState
      v-else
      title="请登录后继续"
      action-text="去登录"
      @action="login"
    />
  </view>
</template>
<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseForm from '@/components/BaseForm.vue';
import BaseField from '@/components/BaseField.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import { requireAuth, takeResumedEditor } from '@/services/authGuard';
import { readAppSession } from '@/services/session';
import { observeStationActions, refreshStationActionOnDenial, stationActionEnabled } from '@/services/capabilities';
import { notifySuccess } from '@/services/feedback';
import { goEntryDetail, openPage, ROUTES } from '@/services/navigation';
import { isH5Runtime, isWechatMiniProgram } from '@/services/platform';
import { formatDialectLabel } from '@/utils/dialectDisplay';
import { request } from '@/utils/httpClient';
import ArticleEntrySuggestions from './ArticleEntrySuggestions.vue';

const empty = () => ({
  draft: { title: '', content: '', description: '' },
  suggestion: { writing: '', body: '', reason: '' },
});
const ownerId = () => String(readAppSession().id || '');

export default {
  components: {
    ArticleEntrySuggestions, BaseButton, BaseForm, BaseField, BaseLoading, EmptyState,
  },
  props: {
    tab: { type: String, required: true },
    entry: { type: [String, Number], default: null },
    entryRecord: { type: Object, default: null },
    entryLoading: Boolean,
    senseId: { type: String, default: null },
    features: { type: Object, required: true },
    active: Boolean,
  },
  emits: ['busy', 'retry-entry', 'owner-change'],
  data() {
    return {
      ...empty(), owner: '', posting: false, version: 0,
    };
  },
  computed: {
    account() { return ownerId(); },
    targetSense() {
      if (!this.senseId || String(this.entryRecord?.id) !== String(this.entry)) return null;
      return this.entryRecord.senses?.find((row) => (
        row.status === 'reviewed' && String(row.id) === this.senseId
      ));
    },
    senseNote() {
      if (this.entryLoading) return '正在核对义项…';
      if (!this.targetSense) return '暂时无法核对这个义项，请返回词条重新选择。';
      return `提交时会附上第 ${this.targetSense.sense_number} 义，来源只需填写出处或当地说法。`;
    },
    correctionReason() {
      const source = this.suggestion.reason || '';
      if (!this.targetSense) return source;
      const { id, sense_number: number } = this.targetSense;
      const context = `第 ${number} 义（义项 ${id}）`;
      // The legacy endpoint stores context and source in one field.
      // Existing drafts may already contain the old prefilled context.
      if (source.startsWith(context)) return source;
      return source ? `${context}\n${source}` : context;
    },
    sourceError() {
      const excess = Array.from(this.correctionReason).length - 400;
      return excess > 0 ? `附上义项后超出长度，请将来源缩短 ${excess} 个字。` : '';
    },
    readyToCorrect() {
      return Boolean(this.suggestion.body.trim() && (this.entry || this.suggestion.writing.trim())
        && (!this.senseId || (this.targetSense && !this.entryLoading)) && !this.sourceError);
    },
    target() {
      const row = this.entryRecord;
      if (!this.entry || String(row?.id) !== String(this.entry)) return null;
      const title = row.display_writing?.trim();
      if (!title) return null;
      const accent = formatDialectLabel(row.usage_dialect);
      const gloss = row.summary?.trim() || row.senses?.find((sense) => sense.gloss)?.gloss || '';
      let summary = gloss === title ? '' : gloss;
      if (this.targetSense) {
        summary = `第 ${this.targetSense.sense_number} 义 · ${this.targetSense.gloss}`;
      }
      return {
        title,
        accent,
        summary,
        label: ['查看词条', title, accent, summary].filter(Boolean).join('，'),
      };
    },
    action() {
      if (this.tab === 'write') return 'article_write';
      return this.entry ? 'correction' : 'entry_create';
    },
    canWrite() {
      return (isH5Runtime() || isWechatMiniProgram()) && this.features.hasArticleWrite
        && stationActionEnabled('article_write');
    },
    canCorrect() {
      return this.entry ? this.features.hasCorrections && stationActionEnabled('correction')
        : this.features.hasEntryCreate && stationActionEnabled('entry_create');
    },
  },
  watch: {
    account: { handler: 'restore', flush: 'sync' },
    active: { handler: 'observe', immediate: true },
    tab: 'restore',
    entry(next, previous) {
      // Route parameters are strings, restored drafts can carry the same ID as a number.
      if (String(next) === String(previous)) return;
      this.suggestion = empty().suggestion;
      this.restore();
    },
  },
  mounted() {
    // #ifdef H5
    window.addEventListener('storage', this.restore);
    // #endif
  },
  beforeUnmount() {
    // #ifdef H5
    window.removeEventListener('storage', this.restore);
    // #endif
    this.version += 1;
    this.stopObserving?.();
  },
  methods: {
    observe() {
      this.stopObserving?.();
      this.stopObserving = null;
      this.version += 1;
      this.posting = false;
      this.$emit('busy', false);
      if (!this.active) return;
      this.stopObserving = observeStationActions();
      this.restore();
    },
    restore() {
      const owner = ownerId();
      if (owner !== this.owner) {
        if (this.owner && this.entry) this.$emit('owner-change');
        this.version += 1;
        this.posting = false;
        this.$emit('busy', false);
        Object.assign(this, empty());
        this.owner = owner;
      }
      if (!owner || !this.active) return;
      const context = takeResumedEditor('resume_page', {
        section: this.tab, ...(this.tab === 'correct' ? { entryId: this.entry, senseId: this.senseId } : {}),
      });
      if (context?.submission && this.tab === 'write') this.draft = context.submission;
      if (context?.suggestion && this.tab === 'correct') this.suggestion = context.suggestion;
    },
    intent() {
      if (!this.active || !this.owner || ownerId() !== this.owner) return null;
      return {
        action: 'resume_page',
        context: this.tab === 'write' ? { section: 'write', submission: { ...this.draft } }
          : {
            section: 'correct', entryId: this.entry, senseId: this.senseId, suggestion: { ...this.suggestion },
          },
      };
    },
    login() { requireAuth('resume_page', { section: this.tab, entryId: this.entry, senseId: this.senseId }); },
    viewEntry() {
      if (this.active && this.tab === 'correct' && this.target && this.owner === ownerId()) {
        goEntryDetail(this.entry);
      }
    },
    history() { openPage(ROUTES.records, { tab: 'corrections' }); },
    lookup() { openPage(ROUTES.search, { keywords: this.suggestion.writing.trim() }); },
    async correct() {
      if (this.tab !== 'correct' || !this.canCorrect || !this.readyToCorrect) return;
      await this.send('corrections', {
        ...this.suggestion, entry_id: this.entry, reason: this.correctionReason,
      });
    },
    async publish() {
      if (this.tab !== 'write' || !this.canWrite || !this.draft.title.trim() || !this.draft.content.trim()) return;
      await this.send('articles', { ...this.draft });
    },
    async send(path, payload) {
      const intent = this.intent();
      if (!intent || this.posting || !requireAuth(intent.action, intent.context)) return;
      const { version, owner, action } = this;
      const current = () => this.version === version && ownerId() === owner && this.active;
      this.posting = true;
      this.$emit('busy', true);
      try {
        await request('POST', `/heritage/${path}/`, payload, {
          loading: false, canPresent: current, authIntent: intent,
        });
        if (!current()) return;
        const field = path === 'articles' ? 'draft' : 'suggestion';
        const submitted = path === 'articles' ? payload : intent.context.suggestion;
        if (Object.keys(this[field]).some((key) => submitted[key] !== this[field][key])) {
          notifySuccess('已提交，后续修改仍保留在本页');
          return;
        }
        this[field] = empty()[field];
        notifySuccess('已提交审核');
        if (path === 'articles') openPage(ROUTES.records, { tab: 'articles' });
        else this.history();
      } catch (issue) {
        if (current()) refreshStationActionOnDenial(issue, action);
      } finally {
        if (current()) { this.posting = false; this.$emit('busy', false); }
      }
    },
  },
};
</script>
<style scoped>
@import '@/components/home/stream.css';

.correction-target {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: var(--space-3);
  align-items: center;
  border-block: 1px solid var(--border-color);
  padding: var(--space-2) 0;
  color: var(--accent-color);
  cursor: pointer;
}

.correction-target__summary {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  color: var(--text-color);
}
</style>
