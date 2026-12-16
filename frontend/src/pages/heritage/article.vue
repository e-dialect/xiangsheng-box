<template>
  <PageShell
    :title="discussion ? '读者留言' : '地方文章'"
    :back-fallback="backFallback"
  >
    <view class="station-paper article-paper">
      <EmptyState
        v-if="!canReadArticle"
        title="文章暂未开放"
      />
      <EmptyState
        v-else-if="error"
        title="文章未公开或暂时无法读取"
        action-text="重试"
        @action="refresh"
      />
      <BaseLoading
        v-else-if="!article"
        text="正在读取文章…"
      />
      <template v-else-if="!discussion">
        <view class="station-panel article-reading">
          <text class="article-reading__title">
            {{ article.title }}
          </text>
          <text class="station-note">
            {{ [article.author, article.published?.slice(0, 10)].filter(Boolean).join(' · ') }}
          </text>
          <text
            class="station-copy article-reading__copy"
            user-select
          >
            {{ article.content }}
          </text>
          <view class="station-tools article-reading__actions">
            <BaseButton
              :text="likeText(article)"
              size="small"
              variant="ghost"
              :disabled="working"
              @click="like(article)"
            />
            <BaseButton
              v-if="canReadComments"
              text="查看留言"
              size="small"
              @click="openArticle(true)"
            />
          </view>
        </view>
      </template>
      <template v-else>
        <view class="station-tools article-discussion__heading">
          <text class="station-title">
            {{ article.title }}
          </text>
          <BaseButton
            text="阅读全文"
            size="small"
            variant="ghost"
            @click="openArticle(false)"
          />
        </view>
        <EmptyState
          v-if="!canReadComments"
          title="留言暂未开放"
        />
        <template v-if="canReadComments">
          <view
            v-if="canWrite"
            class="station-panel"
          >
            <BaseForm :data="draft">
              <BaseField
                v-model="draft.body"
                name="body"
                type="textarea"
                :maxlength="2000"
                :label="reply ? '回复 ' + reply.author : '写下你的看法'"
              />
              <view class="station-tools">
                <BaseButton
                  v-if="reply"
                  text="取消回复"
                  variant="ghost"
                  @click="reply = null"
                />
                <BaseButton
                  :disabled="!draft.body.trim()"
                  text="发表留言"
                  :loading="working"
                  @click="post"
                />
              </view>
            </BaseForm>
          </view>
          <EmptyState
            v-if="commentError"
            title="暂时无法显示留言"
            action-text="重试"
            @action="load(1)"
          />
          <EmptyState
            v-else-if="!loading && !items.length"
            title="还没有留言"
          />
          <view
            v-for="comment in items"
            :key="comment.id"
            class="station-panel"
          >
            <text class="station-note">
              #{{ comment.id }} · {{ comment.author }}
              {{ comment.parent_id ? '回复 #' + comment.parent_id : '' }}
            </text>
            <text class="station-copy">
              {{ comment.body }}
            </text>
            <view class="station-tools">
              <BaseButton
                v-if="canWrite"
                text="回复"
                size="small"
                variant="ghost"
                @click="chooseReply(comment)"
              />
              <BaseButton
                size="small"
                :text="likeText(comment)"
                :disabled="working"
                variant="ghost"
                @click="like(comment, true)"
              />
            </view>
          </view>
          <BaseButton
            v-if="more"
            variant="ghost"
            text="更多留言"
            :loading="loading"
            @click="load(page + 1)"
          />
        </template>
      </template>
    </view>
  </PageShell>
</template>
<script>
import { showWechatShareMenu } from '@/services/pageShare';
import PageShell from '@/components/PageShell.vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseForm from '@/components/BaseForm.vue';
import BaseField from '@/components/BaseField.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import { requireAuth, takeResumedEditor } from '@/services/authGuard';
import {
  observeStationActions, refreshStationActionOnDenial, stationActionEnabled,
} from '@/services/capabilities';
import { isH5Runtime, isWechatMiniProgram } from '@/services/platform';
import { openPage, pageUrl, ROUTES } from '@/services/navigation';
import { heritage, heritageDraftOwner, signedIn } from '@/services/heritage';

export default {
  components: {
    PageShell, BaseButton, BaseLoading, BaseForm, BaseField, EmptyState,
  },
  data() {
    return {
      article: null,
      discussion: false,
      articleLoading: false,
      articleRequestId: 0,
      id: 0,
      error: false,
      commentError: false,
      draft: { body: '' },
      draftOwner: heritageDraftOwner(),
      reply: null,
      working: false,
      items: [],
      more: false,
      loading: false,
      commentRequestId: 0,
      page: 0,
    };
  },
  computed: {
    backFallback() {
      if (this.discussion && Number.isSafeInteger(this.id) && this.id > 0) {
        return pageUrl(ROUTES.heritageArticle, { id: this.id });
      }
      return pageUrl(ROUTES.heritage, { section: 'articles' });
    },
    canReadArticle() { return stationActionEnabled('article_read'); },
    canReadComments() { return this.canReadArticle && stationActionEnabled('comment_read'); },
    canWrite() {
      return this.discussion && (isWechatMiniProgram() || isH5Runtime())
        && this.canReadArticle && stationActionEnabled('comment_write');
    },
    path() { return `articles/${this.id}`; },
  },
  watch: {
    canReadArticle(allowed) {
      if (allowed) {
        this.refresh();
      } else {
        this.article = null;
        this.articleRequestId += 1;
        this.articleLoading = false;
      }
    },
    canReadComments(allowed) {
      if (allowed) {
        if (this.article && this.discussion) this.load(1);
      } else {
        this.commentRequestId += 1;
        this.items = [];
        this.more = false;
        this.page = 0;
        this.loading = false;
      }
    },
  },
  onLoad({ id, mode } = {}) {
    this.id = Number(id);
    this.discussion = mode === 'comments';
    this.refresh();
  },
  onShow() {
    if (isWechatMiniProgram() && typeof uni.showShareMenu === 'function') showWechatShareMenu();
    this.stopObservingActions?.();
    this.stopObservingActions = observeStationActions();
    this.restoreCommentDraft();
  },
  onHide() { this.stopObserving(); },
  onUnload() { this.stopObserving(); },
  methods: {
    clearCommentDraft() {
      this.draft.body = '';
      this.reply = null;
    },
    restoreCommentDraft() {
      const owner = heritageDraftOwner();
      if (owner !== this.draftOwner) this.clearCommentDraft();
      this.draftOwner = owner;
      if (!this.discussion || !owner) return;
      const context = takeResumedEditor('resume_page', { section: 'comments', articleId: this.id });
      if (!context) return;
      this.draft.body = context.body || '';
      this.reply = context.reply || null;
    },
    openArticle(discussion) {
      return openPage(ROUTES.heritageArticle, { id: this.id, mode: discussion ? 'comments' : '' });
    },
    stopObserving() {
      this.stopObservingActions?.();
      this.stopObservingActions = null;
    },
    likeText(row) { return `${row.liked ? '已赞' : '赞'} · ${row.likes}`; },
    async refresh() {
      if (this.articleLoading || !stationActionEnabled('article_read')) return;
      this.articleRequestId += 1;
      const requestId = this.articleRequestId;
      this.articleLoading = true;
      this.error = false;
      try {
        const article = await heritage(this.path);
        if (requestId !== this.articleRequestId || !stationActionEnabled('article_read')) return;
        this.article = article;
        if (this.discussion) await this.load(1);
      } catch (error) {
        if (requestId === this.articleRequestId
          && !refreshStationActionOnDenial(error, 'article_read')) this.error = true;
      } finally {
        if (requestId === this.articleRequestId) this.articleLoading = false;
      }
    },
    async load(page) {
      if (this.loading || !this.discussion || !this.canReadComments) return;
      this.commentRequestId += 1;
      const requestId = this.commentRequestId;
      this.loading = true;
      this.commentError = false;
      try {
        const result = await heritage(`${this.path}/comments`, { page });
        if (requestId !== this.commentRequestId || !this.canReadComments) return;
        this.items = page === 1 ? result.results : this.items.concat(result.results);
        this.page = page;
        this.more = Boolean(result.next);
      } catch (error) {
        if (requestId === this.commentRequestId
          && !refreshStationActionOnDenial(error, 'comment_read')) this.commentError = true;
      } finally {
        if (requestId === this.commentRequestId) this.loading = false;
      }
    },
    async like(row, comment = false) {
      const action = comment ? 'comment_read' : 'article_read';
      if (this.working || !this.canReadArticle
        || !stationActionEnabled(action) || !signedIn()) return;
      this.working = true;
      const path = comment ? `${this.path}/comments/${row.id}` : this.path;
      try {
        Object.assign(row, await heritage(`${path}/like`, {}, row.liked ? 'DELETE' : 'PUT'));
      } catch (error) {
        refreshStationActionOnDenial(error, action);
      } finally { this.working = false; }
    },
    chooseReply(comment) {
      if (this.canWrite && stationActionEnabled('comment_write')) this.reply = comment;
    },
    async post() {
      if (this.working || !this.draft.body.trim() || !this.canWrite
        || !stationActionEnabled('comment_write')) return;
      if (this.draftOwner !== heritageDraftOwner()) {
        this.restoreCommentDraft();
        return;
      }
      const { body } = this.draft;
      const reply = this.reply ? { id: this.reply.id, author: this.reply.author } : null;
      const context = {
        section: 'comments', articleId: this.id, body, reply,
      };
      if (!requireAuth('resume_page', context)) {
        this.clearCommentDraft();
        return;
      }
      const owner = this.draftOwner;
      this.working = true;
      try {
        await heritage(`${this.path}/comments`, { body, parent_id: reply?.id }, 'POST', {
          action: 'resume_page', context,
        });
        if (owner !== heritageDraftOwner()) return;
        this.clearCommentDraft();
        await this.load(1);
      } catch (error) {
        refreshStationActionOnDenial(error, 'comment_write');
      } finally { this.working = false; }
    },
  },
};
</script>
<style scoped>
@import './shared.css';

.article-paper {
  width: 100%;
  max-width: 44rem;
  margin-inline: auto;
}

.article-reading {
  gap: var(--space-2);
  padding: var(--space-4);
}

.article-reading__title {
  font-family: 'Box Rare Han', STSong, SimSun, serif;
  font-size: var(--font-size-xl);
  font-weight: 800;
  line-height: 1.35;
}

.article-reading__copy {
  margin-block: var(--space-2);
  line-height: 1.9;
}

.article-reading__actions,
.article-discussion__heading {
  padding-top: var(--space-2);
}
</style>
