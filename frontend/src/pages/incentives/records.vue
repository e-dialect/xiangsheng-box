<template>
  <PageShell
    title="我的记录"
    :back-fallback="backFallback"
  >
    <view class="mine-records">
      <view
        class="mine-tabs"
        role="group"
        aria-label="记录类别"
      >
        <BaseButton
          v-for="item in tabs"
          :key="item.key"
          size="small"
          :text="item.label"
          :variant="tab === item.key ? 'primary' : 'ghost'"
          :aria-pressed="String(tab === item.key)"
          @click="select(item.key)"
        />
      </view>
      <EmptyState
        v-if="!owner"
        title="登录后查看自己的记录"
        action-text="登录查看"
        @action="signIn"
      />
      <EmptyState
        v-else-if="disabledReason"
        :title="disabledReason"
      />
      <BaseLoading
        v-else-if="loading && !page"
        text="正在读取记录…"
      />
      <EmptyState
        v-else-if="failed && !page"
        title="暂时无法读取记录"
        action-text="重试"
        @action="load(1)"
      />
      <template v-else>
        <EmptyState
          v-if="!rows.length"
          :title="currentTab.empty"
        />
        <view
          v-for="row in rows"
          :key="row.id"
          class="mine-record"
          :class="{
            'mine-record--clickable': Boolean(row.recordingLink),
            'mine-record--rejected': row.rejectedRecording,
          }"
          @click="row.recordingLink && openRecord(row.recordingLink)"
        >
          <text class="mine-record__title">
            {{ row.title || currentTab.label }}
          </text>
          <text
            v-if="row.status || row.date"
            class="mine-record__meta"
          >
            {{ [statusLabel(row.status), row.date].filter(Boolean).join(' · ') }}
          </text>
          <text
            v-if="row.reviewReason"
            class="mine-record__reason"
            user-select
          >
            退回原因 · {{ row.reviewReason }}
          </text>
          <text
            v-if="row.detail"
            class="mine-record__detail"
            user-select
          >
            {{ expanded[row.id] || !row.preview ? row.detail : row.preview }}
          </text>
          <view
            v-if="row.preview || visibleLinks(row).length"
            class="mine-record__actions"
            @click.stop
          >
            <BaseButton
              v-if="row.preview"
              size="small"
              variant="ghost"
              :text="expanded[row.id] ? '收起内容' : '展开内容'"
              :aria-expanded="String(Boolean(expanded[row.id]))"
              @click="expanded[row.id] = !expanded[row.id]"
            />
            <BaseButton
              v-for="link in visibleLinks(row)"
              :key="link.route"
              size="small"
              :variant="link.variant || 'ghost'"
              :text="link.label"
              @click="openRecord(link)"
            />
          </view>
        </view>
        <BaseButton
          v-if="more"
          size="small"
          block
          variant="ghost"
          :text="failed ? '重试加载更多记录' : '更多记录'"
          :disabled="loading"
          :loading="loading"
          @click="load(page + 1)"
        />
      </template>
    </view>
  </PageShell>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import { useDialectCapabilities } from '@/services/dialectCapabilities';
import PageShell from '@/components/PageShell.vue';
import { readAppSession } from '@/services/session';
import { heritage, signedIn } from '@/services/heritage';
import { observeStationActions, refreshStationActionOnDenial, stationActionEnabled } from '@/services/capabilities';
import { syncContentShareMenu } from '@/services/contentShare';
import { openPage, ROUTES } from '@/services/navigation';

function recordOwner() {
  return String(readAppSession().id || '');
}

const tabs = [
  { key: 'liked', label: '赞过的文章', empty: '还没有赞过的文章' },
  { key: 'articles', label: '我的文章', empty: '还没有发表过文章' },
  { key: 'comments', label: '我的评论', empty: '还没有评论记录' },
  { key: 'recordings', label: '我的录音', empty: '还没有录音记录' },
  { key: 'words', label: '我的词条', empty: '还没有词条记录' },
  { key: 'corrections', label: '补词与纠错', empty: '还没有提交过补词或纠错' },
  { key: 'private', label: '未公开记录', empty: '没有未公开记录' },
];

function detailPreview(detail) {
  const lines = detail.split('\n', 3).join('\n');
  const excerpt = Array.from(lines).slice(0, 120).join('');
  return excerpt.length < detail.length ? `${excerpt}…` : '';
}

function positiveId(value) {
  return Number.isSafeInteger(value) && value > 0;
}

export default {
  components: {
    BaseButton, BaseLoading, EmptyState, PageShell,
  },
  setup() { return { features: useDialectCapabilities() }; },
  data() {
    return {
      tab: 'liked',
      owner: '',
      backFallback: ROUTES.mine,
      visible: false,
      prompted: false,
      rows: [],
      expanded: {},
      loading: false,
      failed: false,
      more: false,
      page: 0,
      version: 0,
    };
  },
  computed: {
    tabs() { return tabs.filter(({ key }) => !this.tabUnavailable(key)); },
    accountId() { return readAppSession().id; },
    currentTab() { return tabs.find(({ key }) => key === this.tab); },
    canReadArticles() { return this.features.hasArticleRead && stationActionEnabled('article_read'); },
    disabledReason() { return this.tabUnavailable(this.tab); },
  },
  watch: {
    accountId() {
      if (this.visible && this.owner !== recordOwner()) this.refreshOwner();
    },
    disabledReason(reason) {
      if (reason) this.clearRecords();
      else if (!this.page && !this.loading) this.load(1);
    },
  },
  onLoad(options = {}) {
    if (tabs.some(({ key }) => key === options.tab)) this.tab = options.tab;
  },
  onShow() {
    this.visible = true;
    syncContentShareMenu(this, false);
    this.stopObserving?.();
    this.stopObserving = observeStationActions();
    // #ifdef H5
    window.addEventListener('storage', this.storageChanged);
    // #endif
    this.refreshOwner();
    if (!this.owner && !this.prompted) this.signIn();
  },
  onHide() { this.leave(); },
  onUnload() { this.leave(); },
  methods: {
    tabUnavailable(key) {
      if (!this.features.ready && !this.features.failed) return '正在核对可用记录…';
      if (key === 'corrections') {
        return this.features.hasCorrections ? '' : '补词与纠错暂未开放';
      }
      if (['liked', 'articles', 'comments'].includes(key)) {
        if (!this.canReadArticles) return '文章暂未开放';
        if (key === 'comments' && (!this.features.hasCommentRead || !stationActionEnabled('comment_read'))) {
          return '评论暂未开放';
        }
        return '';
      }
      return this.features.hasHeritage ? '' : '此方言暂无相关记录';
    },
    signIn() {
      this.prompted = true;
      if (signedIn(this.tab === 'corrections' ? 'corrections' : 'heritageMine')) this.refreshOwner();
    },
    storageChanged(event) {
      if ((!event.key || event.key === 'id' || event.key === 'token')
        && this.owner !== recordOwner()) this.refreshOwner();
    },
    refreshOwner() {
      this.clearRecords();
      this.owner = recordOwner();
      if (this.owner) {
        this.prompted = false;
        this.load(1);
      }
    },
    leave() {
      this.visible = false;
      this.stopObserving?.();
      this.stopObserving = null;
      // #ifdef H5
      window.removeEventListener('storage', this.storageChanged);
      // #endif
      this.clearRecords();
      this.owner = '';
    },
    clearRecords() {
      this.version += 1;
      this.rows = [];
      this.expanded = {};
      this.loading = false;
      this.failed = false;
      this.page = 0;
      this.more = false;
    },
    select(tab) {
      if (tab === this.tab) return;
      this.tab = tab;
      this.clearRecords();
      this.load(1);
    },
    statusLabel(status) {
      return this.tab === 'corrections' && status === '采纳'
        ? '反馈已采纳，词条需要另行编辑发布' : status;
    },
    rowData(item) {
      const detail = this.tab === 'corrections'
        ? [item.body, item.reason].filter(Boolean).join('\n') : String(item.detail || '');
      const reviewReason = String(item.review_reason || '').trim();
      const statusText = String(item.status || '').trim();
      const rejectedRecording = positiveId(item.recording_id)
        && (Boolean(reviewReason) || ['不采用', '已退回', '本次未采用', 'rejected'].includes(statusText));
      const links = [];
      let recordingLink = null;
      if (positiveId(item.article_id)) {
        links.push({
          route: ROUTES.articleDetail,
          label: this.tab === 'comments' ? '查看文章评论' : '查看文章',
          params: this.tab === 'comments'
            ? { id: item.article_id, mode: 'comments' } : { id: item.article_id },
        });
      }
      if (positiveId(item.entry_id)) {
        links.push({ route: ROUTES.entryDetail, label: '查看词条', params: { id: item.entry_id } });
      }
      if (positiveId(item.recording_id)) {
        recordingLink = {
          route: ROUTES.recordingDetail,
          label: rejectedRecording ? '去重录修改' : '听录音',
          variant: rejectedRecording ? 'primary' : 'ghost',
          params: { id: item.recording_id },
        };
        links.push(recordingLink);
      }
      return {
        id: item.id,
        title: this.tab === 'corrections' ? item.writing || '词条纠错' : item.title,
        status: item.status,
        date: item.date?.slice(0, 10),
        detail,
        preview: detailPreview(detail),
        reviewReason,
        rejectedRecording,
        recordingLink,
        links,
      };
    },
    visibleLinks(row) {
      return this.canReadArticles ? row.links
        : row.links.filter((link) => link.route !== ROUTES.articleDetail);
    },
    openRecord(link) {
      if (!this.visible || this.disabledReason) return;
      if (this.owner !== recordOwner()) {
        this.refreshOwner();
        return;
      }
      if (link.route !== ROUTES.articleDetail || this.canReadArticles) {
        openPage(link.route, link.params);
      }
    },
    async load(page) {
      if (!this.visible || !this.owner || this.disabledReason || this.loading) return;
      if (this.owner !== recordOwner()) {
        this.refreshOwner();
        return;
      }
      this.version += 1;
      const { version, tab } = this;
      this.loading = true;
      this.failed = false;
      try {
        const correcting = tab === 'corrections';
        const result = await heritage(correcting ? 'corrections' : 'mine', correcting ? { page } : { tab, page }, 'GET', {
          action: 'resume_page', context: { section: 'heritageMine', tab },
        });
        if (version !== this.version || this.disabledReason) return;
        if (this.owner !== recordOwner()) {
          this.refreshOwner();
          return;
        }
        const rows = new Map(this.rows.map((row) => [row.id, row]));
        result.results.forEach((row) => { rows.set(row.id, this.rowData(row)); });
        this.rows = [...rows.values()];
        this.page = page;
        this.more = Boolean(result.next);
      } catch (error) {
        if (version !== this.version) return;
        if (this.owner !== recordOwner()) {
          this.refreshOwner();
          return;
        }
        if (error?.statusCode === 401) {
          this.clearRecords();
          this.failed = true;
          return;
        }
        if (['liked', 'articles', 'comments'].includes(tab)) {
          const action = tab === 'comments' ? 'comment_read' : 'article_read';
          if (refreshStationActionOnDenial(error, action)) return;
        }
        this.failed = true;
      } finally {
        if (this.version === version) this.loading = false;
      }
    },
  },
};
</script>

<style scoped>
.mine-records {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 12px;
  max-width: 46rem;
  margin-inline: auto;
}
.mine-tabs, .mine-record__actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}
.mine-tabs { padding-block: 4px 10px; }
.mine-record {
  display: grid;
  gap: 8px;
  padding: 16px;
  border-radius: var(--radius-md);
  background: var(--surface-color);
  border: 1px solid var(--border-color);
  overflow-wrap: anywhere;
}
.mine-record--clickable { cursor: pointer; }
.mine-record--rejected {
  border-color: var(--danger-color);
  background: linear-gradient(155deg, var(--danger-subtle-color), var(--surface-color) 72%);
}
.mine-record__title { font-size: 18px; font-weight: 700; color: var(--text-color); }
.mine-record__meta { font-size: 13px; color: var(--text-secondary-color); }
.mine-record__reason {
  padding: var(--space-2) var(--space-3);
  border-radius: var(--radius-sm);
  background: var(--danger-subtle-color);
  color: var(--danger-color);
  font-size: var(--font-size-sm);
  font-weight: 600;
  line-height: 1.55;
}
.mine-record__detail { font-size: 16px; line-height: 1.65; white-space: pre-wrap; }
.mine-records :deep(.base-button) { margin: 0; }
</style>
