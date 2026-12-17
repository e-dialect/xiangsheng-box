<template>
  <view class="stream">
    <BaseLoading
      v-if="!features.ready && !features.failed"
      text="正在核对可用操作…"
    />
    <template v-else-if="owner">
      <view
        v-if="tab === 'correct'"
        class="station-panel"
      >
        <text class="station-title">
          {{ entry ? '词条纠错' : '补充一个词' }}
        </text>
        <text
          v-if="entry"
          class="station-note"
        >
          关联词条 #{{ entry }}
        </text>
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
          />
          <BaseButton
            text="提交给词典编辑"
            :loading="posting"
            :disabled="!suggestion.body.trim() || (!entry && !suggestion.writing.trim())"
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
        v-else-if="tab === 'write' && canWrite"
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
import { openPage, ROUTES } from '@/services/navigation';
import { isH5Runtime, isWechatMiniProgram } from '@/services/platform';
import { request } from '@/utils/httpClient';

const empty = () => ({
  draft: { title: '', content: '', description: '' },
  suggestion: { writing: '', body: '', reason: '' },
});
const ownerId = () => String(readAppSession().id || '');

export default {
  components: {
    BaseButton, BaseForm, BaseField, BaseLoading, EmptyState,
  },
  props: {
    tab: { type: String, required: true },
    entry: { type: [String, Number], default: null },
    features: { type: Object, required: true },
    active: Boolean,
  },
  emits: ['busy'],
  data() {
    return {
      ...empty(), owner: '', posting: false, version: 0,
    };
  },
  computed: {
    account() { return ownerId(); },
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
    entry() { this.suggestion = empty().suggestion; this.restore(); },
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
        this.version += 1;
        this.posting = false;
        this.$emit('busy', false);
        Object.assign(this, empty());
        this.owner = owner;
      }
      if (!owner || !this.active) return;
      const context = takeResumedEditor('resume_page', {
        section: this.tab, ...(this.tab === 'correct' ? { entryId: this.entry } : {}),
      });
      if (context?.submission && this.tab === 'write') this.draft = context.submission;
      if (context?.suggestion && this.tab === 'correct') this.suggestion = context.suggestion;
    },
    intent() {
      if (!this.active || !this.owner || ownerId() !== this.owner) return null;
      return {
        action: 'resume_page',
        context: this.tab === 'write' ? { section: 'write', submission: { ...this.draft } }
          : { section: 'correct', entryId: this.entry, suggestion: { ...this.suggestion } },
      };
    },
    login() { requireAuth('resume_page', { section: this.tab, entryId: this.entry }); },
    history() { openPage(ROUTES.records, { tab: 'corrections' }); },
    lookup() { openPage(ROUTES.search, { keywords: this.suggestion.writing.trim() }); },
    async correct() {
      if (this.tab !== 'correct' || !this.canCorrect || !this.suggestion.body.trim()
        || (!this.entry && !this.suggestion.writing.trim())) return;
      await this.send('corrections', { ...this.suggestion, entry_id: this.entry });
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
        if (Object.keys(this[field]).some((key) => payload[key] !== this[field][key])) {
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
</style>
