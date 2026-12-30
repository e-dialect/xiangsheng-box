<template>
  <PageShell
    title="消息详情"
    content-class="mail-detail-content"
  >
    <EmptyState
      v-if="!mailOwner"
      title="登录后查看消息"
      action-text="登录"
      @action="signIn"
    />
    <EmptyState
      v-else-if="unavailable"
      title="当前账号无法查看这则消息"
      action-text="查看我的消息"
      @action="openInbox"
    />
    <BaseLoading
      v-else-if="loading"
      text="正在读取消息…"
    />
    <EmptyState
      v-else-if="error"
      title="消息暂时没有加载出来"
      :description="error"
      action-text="重新加载"
      @action="retry"
    />
    <view
      v-else-if="email"
      class="message-layout"
    >
      <view class="mail-card">
        <view class="mail-header">
          <image
            v-if="correspondent?.avatar"
            :src="correspondent.avatar"
            class="avatar"
            mode="aspectFill"
          />
          <view
            v-else
            class="avatar avatar-fallback"
            aria-hidden="true"
          >
            {{ senderInitial }}
          </view>
          <view class="sender-info">
            <view class="sender-label">
              {{ sent ? '发给' : '来自' }}
            </view>
            <view class="nickname">
              {{ correspondent?.nickname || '乡声集盒' }}
            </view>
          </view>
          <view
            v-if="neighbors.previous || neighbors.next"
            class="mail-switch"
            role="group"
            aria-label="切换消息"
          >
            <BaseButton
              toolbar
              variant="ghost"
              icon="chevron-left"
              title="上一封"
              aria-label="上一封"
              :disabled="!neighbors.previous"
              @click="switchMail('previous')"
            />
            <BaseButton
              toolbar
              variant="ghost"
              icon="chevron-right"
              title="下一封"
              aria-label="下一封"
              :disabled="!neighbors.next"
              @click="switchMail('next')"
            />
          </view>
        </view>

        <view class="mail-meta">
          <text
            class="status-badge"
            :class="{ read: sent || !email.unread }"
          >
            {{ sent ? '已发送' : email.unread ? '未读消息' : '已读消息' }}
          </text>
          <text
            v-if="!sent && reviewBadge"
            :class="['review-badge', `review-badge--${reviewBadge.tone}`]"
          >
            {{ reviewBadge.label }}
          </text>
          <text class="time">
            {{ email.time }}
          </text>
        </view>

        <view class="mail-title">
          {{ email.title }}
        </view>
        <view class="mail-divider" />
        <view
          v-if="summaryContent || !reviewReason"
          class="mail-text"
        >
          {{ summaryContent || '这则消息没有附加正文。' }}
        </view>
        <view
          v-if="reviewReason"
          class="review-detail-box"
        >
          <view class="review-detail-label">
            {{ reasonLabel }}
          </view>
          <view class="review-detail-reason">
            {{ reviewReason }}
          </view>
        </view>
      </view>

      <view
        v-if="hasTarget"
        class="related-card"
      >
        <view>
          <view class="related-eyebrow">
            相关内容
          </view>
          <view class="related-title">
            {{ targetDescription }}
          </view>
        </view>
        <BaseButton
          size="small"
          :text="targetActionText"
          @click="openTarget"
        />
      </view>

      <view
        v-if="canReply"
        class="reply-card"
      >
        <BaseButton
          block
          :variant="hasTarget ? 'ghost' : 'primary'"
          text="回复这则消息"
          @click="reply"
        />
      </view>
    </view>
  </PageShell>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import PageShell from '@/components/PageShell.vue';
import { getMailDetails } from '@/services/mail';
import { goMailSend, openPage, ROUTES } from '@/services/navigation';
import { requireAuth } from '@/services/authGuard';
import { membershipSession } from '@/services/circleMembership';
import {
  carryMailSequence,
  extractNotificationReview,
  matchesMailbox,
  notificationActionCopy,
  notificationSummaryContent,
  resolveNotificationTarget,
  reviewReasonLabel,
  reviewStatusMeta,
  reviewTargetDescription,
  takeMailSequence,
} from './services/mailSequence';
import mailboxSession from './services/mailboxSession';

const TARGET_COPY = {
  entry: ['这则消息关联到一个词条。', '查看相关词条'],
  recording: ['这则消息关联到一段乡音。', '收听相关乡音'],
  user: ['这则消息关联到一位同乡。', '查看同乡主页'],
};

export default {
  name: 'MailDetailsPage',
  components: {
    BaseButton, BaseLoading, EmptyState, PageShell,
  },
  mixins: [mailboxSession],
  data() {
    return {
      loading: true,
      error: '',
      mailId: 0,
      email: null,
      openedBy: '',
      unavailable: false,
    };
  },
  computed: {
    neighbors() {
      const scope = this.sequence;
      if (!this.email || !scope || this.mailOwner !== scope.owner
        || !matchesMailbox(this.email, scope) || scope.session !== membershipSession()) return {};
      const i = scope.ids.indexOf(this.mailId);
      if (i < 0) return {};
      return { previous: scope.ids[i - 1], next: scope.ids[i + 1] };
    },
    sent() {
      return String(this.email?.from?.id) === this.mailOwner
        && String(this.email?.to?.id) !== this.mailOwner;
    },
    correspondent() { return this.sent ? this.email?.to : this.email?.from; },
    senderInitial() {
      return String(this.correspondent?.nickname || '乡').trim().slice(0, 1) || '乡';
    },
    canReply() {
      return !this.sent && Number(this.email?.from?.id) > 0;
    },
    reviewInfo() {
      return extractNotificationReview(this.email);
    },
    reviewBadge() {
      return reviewStatusMeta(this.email);
    },
    reviewReason() {
      return this.reviewInfo.reason;
    },
    reasonLabel() {
      return reviewReasonLabel(this.email);
    },
    summaryContent() {
      return notificationSummaryContent(this.email);
    },
    resolvedTarget() {
      return resolveNotificationTarget(this.email?.target, ROUTES);
    },
    fallbackTargetUrl() {
      if (ROUTES.entryDetail) return '';
      const rawUrl = this.email?.target?.url;
      return typeof rawUrl === 'string' && /^\/pages\//.test(rawUrl) ? rawUrl : '';
    },
    hasTarget() {
      return Boolean(this.resolvedTarget || this.fallbackTargetUrl);
    },
    targetCopy() {
      const defaultCopy = ['这则消息附带了可继续查看的内容。', '查看相关内容'];
      return TARGET_COPY[this.email?.target?.type] || defaultCopy;
    },
    targetDescription() {
      if (this.reviewInfo.isReview) {
        return reviewTargetDescription(this.email);
      }
      return this.targetCopy[0];
    },
    targetActionText() {
      if (this.reviewInfo.isReview) {
        return notificationActionCopy(this.email, this.sent ? 'sent' : 'inbox', this.hasTarget);
      }
      return this.targetCopy[1];
    },
  },
  onLoad(options) {
    this.mailId = Number(options.id || 0);
    this.sequence = takeMailSequence(this.mailId);
    this.openedBy = this.sequence?.owner || '';
  },
  onShow() { this.showMailbox(); },
  onHide() { this.hideMailbox(); },
  onUnload() { this.hideMailbox(); },
  methods: {
    signIn() { requireAuth('resume_page', { section: 'mailDetail', mailId: this.mailId }); },
    openInbox() { openPage(ROUTES.mails, {}, { replace: true }); },
    switchMail(direction) {
      if (!this.currentMailRequest() || this.loading
        || !['previous', 'next'].includes(direction)
        || this.sequence?.session !== membershipSession()) return;
      const id = this.neighbors[direction];
      if (!id) return;
      const { ids, unread } = this.sequence;
      carryMailSequence(id, {
        ...this.sequence,
        ids: unread ? ids.filter((item) => item !== this.mailId) : ids,
      });
      openPage(ROUTES.mailDetail, { id }, { replace: true, sibling: true });
    },
    clearMail() {
      this.email = null;
      this.loading = false;
      this.error = '';
      this.unavailable = false;
    },
    loadMail() {
      if (!Number.isSafeInteger(this.mailId) || this.mailId < 1
        || (this.sequence && this.sequence.session !== membershipSession())
        || (this.openedBy && this.openedBy !== this.mailOwner)) {
        this.unavailable = true;
        return;
      }
      this.openedBy = this.mailOwner;
      this.load(this.mailId);
    },
    retry() { if (this.currentMailRequest() && !this.loading) this.loadMail(); },
    openTarget() {
      if (!this.currentMailRequest()) return;
      if (this.resolvedTarget) {
        openPage(this.resolvedTarget.path, this.resolvedTarget.params);
      } else if (this.fallbackTargetUrl) {
        openPage(this.fallbackTargetUrl);
      }
    },
    reply() {
      if (!this.currentMailRequest() || !this.canReply) return;
      goMailSend(this.email.from.id, { title: '回复消息' });
    },
    async load(id) {
      const version = this.mailVersion;
      this.loading = true;
      this.error = '';
      try {
        const email = await getMailDetails(id);
        if (!this.currentMailRequest(version)) return;
        if ((this.sequence && this.sequence.session !== membershipSession())
          || String(email?.id) !== String(id)
          || ![email.from?.id, email.to?.id].some((userId) => String(userId) === this.mailOwner)) {
          this.unavailable = true;
          return;
        }
        this.email = email;
      } catch (error) {
        if (!this.currentMailRequest(version)) return;
        if ([401, 403, 404].includes(error.statusCode)) this.unavailable = true;
        else this.error = '请稍后重试';
      } finally {
        if (this.currentMailRequest(version)) this.loading = false;
      }
    },
  },
};
</script>

<style scoped>
:deep(.mail-detail-content) {
  padding: var(--space-3) 28rpx var(--space-5);
}

.message-layout {
  display: flex;
  flex-direction: column;
  gap: var(--space-3);
}

.mail-card,
.related-card,
.reply-card {
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-color);
}

.mail-card {
  padding: var(--space-4);
}

.mail-header {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}

.avatar {
  display: flex;
  width: 76rpx;
  height: 76rpx;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: var(--accent-subtle-color);
}

.avatar-fallback {
  color: var(--accent-color);
  font-family: STSong, SimSun, serif;
  font-size: var(--font-size-lg);
  font-weight: 900;
}

.mail-switch {
  display: flex;
  flex-shrink: 0;
  gap: var(--space-1);
}

.sender-info {
  overflow-wrap: anywhere;
  min-width: 0;
  flex: 1;
}

.sender-label,
.related-eyebrow {
  color: var(--accent-color);
  font-size: var(--font-size-xs);
  font-weight: 700;
  letter-spacing: 0.1em;
}

.nickname {
  margin-top: 2rpx;
  color: var(--text-color);
  font-size: var(--font-size-lg);
  font-weight: 800;
}

.mail-meta {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  margin-top: var(--space-3);
}

.status-badge,
.review-badge {
  padding: 2rpx var(--space-2);
  border-radius: var(--radius-pill);
  font-size: var(--font-size-xs);
  line-height: 1.6;
}

.status-badge {
  background: var(--danger-subtle-color);
  color: var(--danger-color);
}

.status-badge.read {
  background: var(--surface-subtle-color);
  color: var(--muted-color);
}

.review-badge {
  background: var(--surface-subtle-color);
  color: var(--text-secondary-color);
  font-weight: 700;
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
  color: var(--muted-color);
  font-size: var(--font-size-xs);
}

.mail-title {
  margin-top: var(--space-3);
  color: var(--text-color);
  font-family: STSong, SimSun, serif;
  font-size: var(--font-size-xl);
  font-weight: 900;
  line-height: 1.4;
}

.mail-divider {
  width: 72rpx;
  height: 4rpx;
  margin-top: var(--space-3);
  border-radius: var(--radius-pill);
  background: var(--accent-color);
}

.mail-text {
  margin-top: var(--space-3);
  color: var(--text-secondary-color);
  font-size: var(--font-size-base);
  line-height: 1.8;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.review-detail-box {
  margin-top: var(--space-3);
  padding: var(--space-3);
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
}

.review-detail-label {
  color: var(--accent-color);
  font-size: var(--font-size-xs);
  font-weight: 700;
  letter-spacing: 0.08em;
}

.review-detail-reason {
  margin-top: var(--space-1);
  color: var(--text-color);
  font-size: var(--font-size-base);
  line-height: 1.75;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
}

.related-card {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-3);
  padding: var(--space-3);
  background: var(--accent-subtle-color);
}

.related-title {
  margin-top: 4rpx;
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
  line-height: 1.5;
}

.reply-card {
  padding: var(--space-3);
}

</style>
