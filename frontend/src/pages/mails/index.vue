<template>
  <PageShell
    title="消息"
    :scroll="false"
    content-class="mailbox-content"
    :action-text="headerActionText"
    @action="markAllRead"
  >
    <EmptyState
      v-if="!mailOwner"
      title="登录后查看消息"
      action-text="登录"
      @action="signIn"
    />
    <scroll-view
      v-else
      scroll-y
      class="mailbox-scroll"
      refresher-enabled
      :refresher-triggered="refreshing"
      @refresherrefresh="refresh"
      @scrolltolower="loadMore"
    >
      <view class="mailbox-layout">
        <view
          class="mailbox-boxes"
          role="group"
          aria-label="选择信箱"
        >
          <BaseButton
            v-for="item in boxes"
            :key="item.key"
            size="small"
            :text="item.label"
            :variant="box === item.key ? 'primary' : 'ghost'"
            :aria-pressed="String(box === item.key)"
            @click="selectBox(item.key)"
          />
        </view>
        <view
          v-if="box === 'inbox'"
          class="filters"
          role="tablist"
          aria-label="消息筛选"
        >
          <BaseButton
            v-for="option in filterOptions"
            :key="option.key"
            class="filter"
            role="tab"
            size="small"
            :variant="filter === option.key ? 'primary' : 'ghost'"
            :text="option.label"
            :aria-label="`${option.label}筛选`"
            :aria-selected="filter === option.key"
            :disabled="loading"
            @click="setFilter(option.key)"
          >
            {{ option.label }}
            <text
              v-if="option.key === 'unread' && unreadCount"
              class="filter-count"
            >
              {{ unreadCount }}
            </text>
          </BaseButton>
        </view>

        <view
          v-if="!loading && notifications.length && introTitle"
          class="mailbox-summary"
          role="status"
          aria-live="polite"
        >
          {{ introTitle }}
        </view>
        <BaseLoading
          v-if="loading && !notifications.length"
          text="正在整理消息…"
        />
        <EmptyState
          v-else-if="error && !notifications.length"
          title="消息暂时没有加载出来"
          :description="error"
          action-text="重新加载"
          @action="refresh"
        />
        <EmptyState
          v-else-if="!notifications.length"
          :title="box === 'sent' ? '还没有已发送的站内信'
            : filter === 'all' ? '还没有消息' : `没有${activeFilterLabel}消息`"
          :description="box === 'sent' ? '' : filter === 'all'
            ? '词条补证、地区确认和审核结果会出现在这里。'
            : '新的提醒会继续出现在这里。'"
        />
        <view
          v-else
          class="notification-list"
        >
          <view
            v-for="item in notifications"
            :key="item.id"
            :class="['notification-card', { unread: box === 'inbox' && item.unread }]"
            role="button"
            tabindex="0"
            :aria-label="`${box === 'sent' ? '已发送' : item.unread ? '未读消息' : '消息'}：${item.title}`"
            hover-class="notification-card--pressed"
            @tap="openNotification(item)"
            @keydown.enter.space.prevent="openNotification(item)"
          >
            <view class="notification-leading">
              <image
                v-if="correspondent(item)?.avatar"
                :src="correspondent(item).avatar"
                class="avatar"
                mode="aspectFill"
              />
              <view
                v-else
                class="avatar avatar-fallback"
                aria-hidden="true"
              >
                {{ senderInitial(item) }}
              </view>
              <view
                v-if="box === 'inbox' && item.unread"
                class="unread-dot"
                aria-hidden="true"
              />
            </view>

            <view class="notification-body">
              <view class="notification-meta">
                <view class="notification-heading">
                  <text class="actor">
                    {{ box === 'sent' ? '发给 ' : '' }}{{ correspondent(item)?.nickname || '乡声集盒' }}
                  </text>
                  <text
                    v-if="box === 'inbox' && reviewBadge(item)"
                    :class="['review-badge', `review-badge--${reviewBadge(item).tone}`]"
                  >
                    {{ reviewBadge(item).label }}
                  </text>
                </view>
                <text class="time">
                  {{ item.time }}
                </text>
              </view>
              <view class="title">
                {{ item.title }}
              </view>
              <view
                v-if="summaryText(item)"
                :class="['description', { 'description--expanded': isExpanded(item.id) }]"
              >
                {{ summaryText(item) }}
              </view>
              <view
                v-if="reviewReason(item)"
                :class="['review-reason', { 'review-reason--expanded': isExpanded(item.id) }]"
              >
                <text class="review-reason-label">
                  {{ reasonLabel(item) }}：
                </text>
                <text>{{ reviewReason(item) }}</text>
              </view>
              <view
                v-if="canExpand(item)"
                class="expand-actions"
                @tap.stop
                @click.stop
                @keydown.enter.space.stop
              >
                <BaseButton
                  variant="text"
                  size="extra-small"
                  class="expand-button"
                  :expanded="isExpanded(item.id)"
                  :text="isExpanded(item.id) ? '收起' : '展开全文'"
                  :aria-label="isExpanded(item.id) ? '收起全文' : '展开全文'"
                  @click="toggleExpanded(item.id)"
                />
              </view>
              <view class="notification-next">
                <text>{{ actionText(item) }}</text>
                <text aria-hidden="true">
                  ›
                </text>
              </view>
            </view>
          </view>

          <view
            v-if="error"
            class="load-error"
          >
            <text>{{ error }}</text>
            <BaseButton
              size="small"
              variant="ghost"
              text="重试"
              @click="loadMore"
            />
          </view>
          <BaseLoading
            v-else-if="loadStatus === 'loading'"
            :delay="0"
            layout="horizontal"
            text="正在加载更多…"
          />
          <view
            v-else
            class="pagination-status"
            role="status"
          >
            {{ loadStatus === 'more' ? '上拉继续加载' : '没有更多消息了' }}
          </view>
        </view>
      </view>
    </scroll-view>
  </PageShell>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import PageShell from '@/components/PageShell.vue';
import { requireAuth } from '@/services/authGuard';
import { goMailDetail, openPage, ROUTES } from '@/services/navigation';
import { listNotifications, markNotificationsRead } from '@/services/mail';
import {
  canExpandNotification,
  extractNotificationReview,
  notificationActionCopy,
  notificationSummaryContent,
  opensMail,
  resolveNotificationTarget,
  reviewReasonLabel,
  reviewStatusMeta,
  startMailSequence,
} from './services/mailSequence';
import mailboxSession from './services/mailboxSession';

const FILTER_OPTIONS = Object.freeze([
  { key: 'all', label: '全部' },
  { key: 'unread', label: '未读' },
  { key: 'curation.review', label: '审核' },
  { key: 'reply', label: '回复' },
  { key: 'like', label: '点赞' },
  { key: 'bookmark', label: '收藏' },
]);

const VERB_FILTERS = Object.freeze({
  'curation.review': ['curation.review'],
  review: ['curation.review'],
  reply: ['entry.comment', 'entry.reply', 'recording.comment', 'recording.reply'],
  like: ['recording.like', 'entry.comment_like', 'recording.comment_like'],
  bookmark: ['entry.bookmark'],
});

export default {
  components: {
    BaseButton, BaseLoading, EmptyState, PageShell,
  },
  mixins: [mailboxSession],
  data() {
    return {
      boxes: [{ key: 'inbox', label: '收件箱' }, { key: 'sent', label: '已发送' }],
      box: 'inbox',
      error: '',
      expandedIds: {},
      filter: 'all',
      globalUnreadCount: null,
      loadStatus: 'more',
      loading: false,
      markingAll: false,
      notifications: [],
      page: 1,
      refreshing: false,
      filterOptions: FILTER_OPTIONS,
    };
  },
  computed: {
    activeFilterLabel() {
      const found = this.filterOptions.find((option) => option.key === this.filter);
      return found?.label || '全部';
    },
    loadedUnreadCount() {
      return this.box === 'inbox' ? this.notifications.filter((item) => item.unread).length : 0;
    },
    unreadCount() {
      if (this.box !== 'inbox') return 0;
      if (Number.isInteger(this.globalUnreadCount)) {
        return Math.max(this.globalUnreadCount, this.loadedUnreadCount);
      }
      return this.loadedUnreadCount;
    },
    headerActionText() {
      if (!this.unreadCount) return '';
      return this.markingAll ? '处理中…' : '全部已读';
    },
    introTitle() {
      if (this.box === 'sent') return '';
      if (this.filter !== 'all') {
        if (this.filter !== 'unread' && this.unreadCount > 0 && !this.loadedUnreadCount) {
          return `已加载 ${this.notifications.length} 条${this.activeFilterLabel}消息 · 另有 ${this.unreadCount} 条未读`;
        }
        return `已加载 ${this.notifications.length} 条${this.activeFilterLabel}消息`;
      }
      if (!this.unreadCount) return '';
      return this.unreadCount === this.loadedUnreadCount
        ? `已加载 ${this.unreadCount} 条未读消息`
        : `共有 ${this.unreadCount} 条未读消息`;
    },
  },
  onLoad(options = {}) {
    if (options.box === 'sent') this.box = 'sent';
    const initialFilter = options.filter === 'review' ? 'curation.review' : options.filter;
    if (FILTER_OPTIONS.some((option) => option.key === initialFilter)) {
      this.filter = initialFilter;
    }
  },
  onShow() { this.showMailbox(); },
  onHide() { this.hideMailbox(); },
  onUnload() { this.hideMailbox(); },
  methods: {
    signIn() { requireAuth('resume_page', { section: 'mails', box: this.box }); },
    requestOptions(version) {
      return {
        canPresent: () => this.currentMailRequest(version),
        authIntent: { action: 'resume_page', context: { section: 'mails', box: this.box } },
      };
    },
    correspondent(item) { return this.box === 'sent' ? item?.to : item?.from; },
    senderInitial(item) {
      return String(this.correspondent(item)?.nickname || '乡').trim().slice(0, 1) || '乡';
    },
    reviewBadge(item) {
      return reviewStatusMeta(item);
    },
    reviewReason(item) {
      return extractNotificationReview(item).reason;
    },
    reasonLabel(item) {
      return reviewReasonLabel(item);
    },
    summaryText(item) {
      return notificationSummaryContent(item);
    },
    canExpand(item) {
      return canExpandNotification(item);
    },
    isExpanded(id) {
      return Boolean(this.expandedIds[id]);
    },
    toggleExpanded(id) {
      this.expandedIds = {
        ...this.expandedIds,
        [id]: !this.expandedIds[id],
      };
    },
    actionText(item) {
      const hasTarget = Boolean(resolveNotificationTarget(item?.target, ROUTES));
      return notificationActionCopy(item, this.box, hasTarget);
    },
    selectBox(box) {
      if (this.box === box || !this.currentMailRequest()) return;
      this.box = box;
      this.mailVersion += 1;
      this.clearMail();
      this.loadMail();
    },
    clearMail() {
      this.notifications = [];
      this.expandedIds = {};
      this.globalUnreadCount = null;
      this.loading = false;
      this.refreshing = false;
      this.markingAll = false;
      this.error = '';
      this.loadStatus = 'more';
      this.page = 0;
    },
    loadMail() { return this.refresh(); },
    setFilter(nextFilter) {
      const normalized = nextFilter === 'review' ? 'curation.review' : nextFilter;
      if (this.filter === normalized || this.loading) return;
      this.filter = normalized;
      this.refresh();
    },
    async refresh() {
      if (this.loading || !this.currentMailRequest()) return;
      this.mailVersion += 1;
      const version = this.mailVersion;
      this.markingAll = false;
      this.page = 0;
      this.notifications = [];
      this.expandedIds = {};
      this.error = '';
      this.loadStatus = 'more';
      this.refreshing = true;
      await this.fetchPage(1);
      if (this.currentMailRequest(version)) this.refreshing = false;
    },
    async fetchPage(page) {
      if (!this.currentMailRequest() || this.loading || this.loadStatus === 'noMore') return;
      const version = this.mailVersion;
      this.error = '';
      this.loading = true;
      this.loadStatus = 'loading';
      try {
        const verbs = VERB_FILTERS[this.filter];
        const response = await listNotifications({
          page,
          pageSize: 20,
          ...(this.box === 'sent' ? { from: this.mailOwner, verb: 'system.message' } : {
            ...(this.filter === 'unread' ? { unread: true } : {}),
            ...(verbs ? { verb: verbs.join(',') } : {}),
          }),
        }, this.requestOptions(version));
        if (!this.currentMailRequest(version)) return;
        if (Number.isInteger(response.unread_count) && response.unread_count >= 0) {
          this.globalUnreadCount = response.unread_count;
        } else if (page === 1) {
          this.globalUnreadCount = null;
        }
        const mine = (response.notifications || []).filter((item) => (
          String((this.box === 'sent' ? item.from : item.to)?.id) === this.mailOwner
        ));
        this.notifications = this.notifications.concat(mine);
        this.page = page;
        this.loadStatus = page < response.pages ? 'more' : 'noMore';
      } catch {
        if (!this.currentMailRequest(version)) return;
        this.error = '请稍后重试';
        this.loadStatus = 'more';
      } finally {
        if (this.currentMailRequest(version)) this.loading = false;
      }
    },
    loadMore() {
      if (this.loadStatus === 'more') this.fetchPage(this.page + 1);
    },
    async markAllRead() {
      if (!this.currentMailRequest() || !this.unreadCount || this.markingAll) return;
      const version = this.mailVersion;
      this.markingAll = true;
      try {
        await markNotificationsRead(null, this.requestOptions(version));
        if (!this.currentMailRequest(version)) return;
        this.notifications = this.notifications.map((item) => ({ ...item, unread: false }));
        if (this.filter === 'unread') this.notifications = [];
        this.globalUnreadCount = 0;
        uni.showToast({ title: '消息已全部读过', icon: 'success' });
      } catch {
        // The request layer owns the visible failure feedback. Keep local state unchanged.
      } finally {
        if (this.currentMailRequest(version)) this.markingAll = false;
      }
    },
    async openNotification(selected) {
      if (!this.currentMailRequest()) return;
      const item = this.notifications.find((row) => row.id === selected.id);
      if (!item) return;
      const version = this.mailVersion;
      if (opensMail(item, this.box)) {
        // The details GET marks the opened letter read for its recipient.
        startMailSequence(
          item.id,
          this.notifications,
          this.mailOwner,
          this.box,
          this.filter,
          VERB_FILTERS[this.filter],
        );
        goMailDetail(item.id);
        return;
      }
      if (item.unread) {
        try {
          await markNotificationsRead([item.id], this.requestOptions(version));
          if (!this.currentMailRequest(version)) return;
          this.notifications = this.notifications.map((existing) => (existing.id === item.id
            ? { ...existing, unread: false }
            : existing));
          if (Number.isInteger(this.globalUnreadCount)) {
            this.globalUnreadCount = Math.max(0, this.globalUnreadCount - 1);
          }
        } catch {
          // Reading the message is still useful when the read-state request fails.
        }
      }
      if (!this.currentMailRequest(version)) return;
      const destination = resolveNotificationTarget(item.target, ROUTES);
      if (destination) openPage(destination.path, destination.params);
    },
  },
};
</script>

<style scoped>
:deep(.mailbox-content) {
  height: calc(100vh - 104rpx - env(safe-area-inset-top));
  min-height: 0;
  padding: 0;
}

.mailbox-scroll {
  height: 100%;
}

.mailbox-layout {
  padding: var(--space-3) 28rpx 60rpx;
}

.mailbox-summary {
  color: var(--muted-color);
  font-size: var(--font-size-xs);
}

.mailbox-boxes {
  display: flex;
  gap: var(--space-2);
  margin-bottom: var(--space-3);
}

.filters {
  display: flex;
  gap: var(--space-2);
  margin: var(--space-3) 0;
  overflow-x: auto;
}

.filter {
  flex: 0 0 auto;
  min-width: 112rpx;
  margin: 0;
  white-space: nowrap;
}

.filter-count {
  margin-left: 6rpx;
  font-size: var(--font-size-xs);
}

.notification-list {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
}

.notification-card {
  display: flex;
  gap: var(--space-3);
  padding: var(--space-3);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-color);
  transition: transform 0.15s ease, opacity 0.15s ease;
}

.notification-card.unread {
  border-color: var(--accent-color);
  box-shadow: inset 6rpx 0 0 var(--accent-color);
}

.notification-card--pressed {
  transform: scale(0.99);
  opacity: 0.85;
}

.notification-leading {
  position: relative;
  flex: 0 0 auto;
}

.avatar {
  display: flex;
  width: 72rpx;
  height: 72rpx;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: var(--surface-subtle-color);
}

.avatar-fallback {
  color: var(--accent-color);
  font-family: STSong, SimSun, serif;
  font-size: var(--font-size-lg);
  font-weight: 900;
}

.unread-dot {
  position: absolute;
  top: -2rpx;
  right: -2rpx;
  width: 16rpx;
  height: 16rpx;
  border: 4rpx solid var(--surface-color);
  border-radius: 50%;
  background: var(--danger-color);
}

.notification-body {
  min-width: 0;
  flex: 1;
}

.notification-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
}

.notification-heading {
  display: flex;
  min-width: 0;
  flex: 1;
  align-items: center;
  gap: var(--space-1);
}

.actor {
  min-width: 0;
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
  font-weight: 700;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.review-badge {
  flex: 0 0 auto;
  padding: 2rpx var(--space-2);
  border-radius: var(--radius-pill);
  background: var(--surface-subtle-color);
  color: var(--text-secondary-color);
  font-size: var(--font-size-xs);
  font-weight: 700;
  line-height: 1.5;
}

.review-badge--positive {
  background: var(--topic-tone-earth-bg);
  color: var(--topic-tone-earth-ink);
}

.review-badge--caution {
  background: var(--topic-tone-food-bg);
  color: var(--topic-tone-food-ink);
}

.review-badge--danger {
  background: var(--danger-subtle-color);
  color: var(--danger-color);
}

.time {
  flex: 0 0 auto;
  color: var(--muted-color);
  font-size: var(--font-size-xs);
}

.title {
  margin-top: 6rpx;
  color: var(--text-color);
  font-size: var(--font-size-base);
  font-weight: 800;
  line-height: 1.45;
}

.description {
  display: -webkit-box;
  margin-top: var(--space-1);
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
  line-height: 1.55;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.description--expanded {
  display: block;
  overflow: visible;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  -webkit-line-clamp: unset;
}

.review-reason {
  display: -webkit-box;
  margin-top: var(--space-1);
  padding: var(--space-1) var(--space-2);
  border-radius: var(--radius-sm);
  background: var(--surface-subtle-color);
  color: var(--text-color);
  font-size: var(--font-size-sm);
  line-height: 1.55;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}

.review-reason--expanded {
  display: block;
  overflow: visible;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  -webkit-line-clamp: unset;
}

.review-reason-label {
  color: var(--text-secondary-color);
  font-weight: 700;
}

.expand-actions {
  display: flex;
  justify-content: flex-start;
  margin-top: 4rpx;
}

.notification-next {
  display: flex;
  justify-content: space-between;
  margin-top: var(--space-2);
  padding-top: var(--space-2);
  border-top: 1px solid var(--border-color);
  color: var(--accent-color);
  font-size: var(--font-size-xs);
  font-weight: 700;
}

.load-error {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-3);
  border-radius: var(--radius-md);
  background: var(--danger-subtle-color);
  color: var(--danger-color);
  font-size: var(--font-size-xs);
}

.pagination-status {
  padding: var(--space-2) var(--space-3);
  color: var(--muted-color);
  font-size: var(--font-size-xs);
  text-align: center;
}

@media (prefers-reduced-motion: reduce) {
  .filter,
  .notification-card {
    transition: none;
  }
}
</style>
