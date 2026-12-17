<template>
  <AppShell
    title="我的账户"
    active="me"
  >
    <view class="account-page">
      <template v-if="loggedIn">
        <view
          v-if="loading"
          class="state-card"
        >
          正在读取你的乡音档案…
        </view>
        <view
          v-else-if="loadError"
          class="state-card"
        >
          <view>{{ loadError }}</view>
          <BaseButton
            class="state-action"
            block
            @click="getInfo"
          >
            重试
          </BaseButton>
        </view>
        <template v-else>
          <view
            class="hero"
            @click.self="toUserInfoPage"
          >
            <image
              v-if="avatar"
              :src="avatar"
              class="avatar avatar--image pressable"
              mode="aspectFill"
              role="button"
              title="编辑头像"
              aria-label="编辑头像"
              tabindex="0"
              @keydown.enter.space.prevent="toUserInfoPage"
              @tap="toUserInfoPage"
            />
            <view
              v-else
              class="avatar avatar--fallback pressable"
              role="button"
              title="编辑头像"
              aria-label="编辑头像"
              tabindex="0"
              @keydown.enter.space.prevent="toUserInfoPage"
              @tap="toUserInfoPage"
            >
              {{ avatarFallback }}
            </view>
            <view
              class="hero-copy"
              @click.self="toUserInfoPage"
            >
              <view
                class="name pressable"
                @click="toUserInfoPage"
              >
                {{ nickname || '未填写昵称' }}
              </view>
              <view
                v-if="username"
                class="handle pressable"
                @click="toUserInfoPage"
              >
                乡声号 {{ username }}
              </view>
              <view
                v-if="primaryDialect"
                class="accent-link pressable"
                role="button"
                tabindex="0"
                :aria-label="`修改常用口音，当前${locationText}`"
                @click="choosePrimaryDialect"
                @keydown.enter.space.prevent="choosePrimaryDialect"
              >
                <view
                  class="accent-star"
                  aria-hidden="true"
                />
                <text>常用口音 · {{ locationText }}</text>
              </view>
              <BaseButton
                v-else
                class="accent-choice"
                size="small"
                variant="ghost"
                text="选填主方言"
                @click="choosePrimaryDialect"
              />
            </view>
            <view class="profile-actions">
              <BaseButton
                size="small"
                :variant="unreadMailsCount ? 'primary' : 'ghost'"
                :text="unreadMailsCount > 0 ? `消息 ${unreadMailsCount}` : '消息'"
                @click="toMailsPage"
              />
              <BaseButton
                size="small"
                variant="ghost"
                text="编辑资料"
                @click="toUserInfoPage"
              />
              <BaseButton
                variant="ghost"
                size="small"
                text="我的文件"
                @click="toFiles"
              />
            </view>
            <view class="activity-meta">
              <text>{{ followingCount }} 关注 · {{ followerCount }} 粉丝</text>
              <BaseButton
                size="small"
                variant="ghost"
                text="贡献履历"
                aria-label="查看贡献履历"
                @click="toContributionHistory"
              />
            </view>
          </view>

          <!-- #ifdef H5 -->
          <view
            v-if="hasAdmin"
            class="curation-link"
          >
            <BaseButton
              block
              text="管理后台"
              @click="openAdmin"
            />
          </view>
          <!-- #endif -->
          <view
            v-if="curationSummary && !hasAdmin"
            class="curation-link"
          >
            <BaseButton
              block
              :text="curationActionText"
              @click="toCuration"
            />
          </view>

          <AccountActivity
            v-if="showActivity"
            :key="id"
            :owner="id"
            :entries="entriesCount"
            :recordings="recordingsCount"
          />

          <view class="archive-menu">
            <view class="section-kicker menu-kicker">
              收藏与关注
            </view>
            <t-cell
              title="我的集盒"
              arrow
              hover
              custom-style="padding: var(--space-3); background: transparent;"
              aria-label="查看我的集盒"
              role="button"
              tabindex="0"
              @click="goCollections({ mine: true })"
              @keydown.enter="goCollections({ mine: true })"
              @keydown.space.prevent="goCollections({ mine: true })"
            />
            <t-cell
              title="录音草稿"
              note="仅存本机"
              arrow
              hover
              custom-style="padding: var(--space-3); background: transparent;"
              aria-label="查看录音草稿"
              role="button"
              tabindex="0"
              @click="goRecordingDrafts"
              @keydown.enter="goRecordingDrafts"
              @keydown.space.prevent="goRecordingDrafts"
            />
            <t-cell
              title="词条收藏"
              note="仅自己可见"
              arrow
              hover
              custom-style="padding: var(--space-3); background: transparent;"
              aria-label="查看词条收藏"
              role="button"
              tabindex="0"
              @click="toBookmarks"
              @keydown.enter="toBookmarks"
              @keydown.space.prevent="toBookmarks"
            />
            <t-cell
              title="关注方言"
              :note="`${followedDialects.length} 个`"
              arrow
              hover
              :bordered="false"
              custom-style="padding: var(--space-3); background: transparent;"
              :aria-label="`查看关注方言，当前 ${followedDialects.length} 个`"
              role="button"
              tabindex="0"
              @click="toCircleList"
              @keydown.enter="toCircleList"
              @keydown.space.prevent="toCircleList"
            />
          </view>

          <view
            v-if="followedDialects.length"
            class="dialect-follow"
          >
            <view class="section-kicker">
              关注的方言
            </view>
            <view class="chip-row">
              <view
                v-for="dialect in followedDialects"
                :key="dialect.id"
                class="dialect-badge"
              >
                {{ dialectCardLabel(dialect) }}
              </view>
            </view>
          </view>

          <view
            v-if="!caps.hasHeritage"
            class="contribution-stats"
            aria-label="贡献概览"
          >
            <view
              v-for="item in contributionMetrics"
              :key="item.label"
              class="social-stat"
            >
              <text class="number">
                {{ item.value }}
              </text>
              <text class="label">
                {{ item.label }}
              </text>
            </view>
          </view>

          <AccountSettingsMenu
            :username="username"
            :original-account="originalAccount"
            :has-password="hasPassword"
            :email="email"
            :show-wechat="showWechatMenu"
            :wechat-bound="wechatBound"
            :wechat-busy="isBinding"
            @appearance="toAppearance"
            @profile="toUserInfoPage"
            @email="toEmailPage"
            @password="toChangePasswordPage"
            @wechat="onWechatMenuTap"
            @logout="exit"
          />

          <view class="account-section">
            <view class="section-kicker">
              录音与授权
            </view>
            <view class="account-section__copy">
              每段录音可填写引用授权。精确位置仅在你主动授权并提交时保存。
            </view>
            <BaseButton
              class="account-section__action"
              size="small"
              variant="ghost"
              text="录一段并设置授权"
              @click="toCreate"
            />
          </view>

          <view class="account-section">
            <view class="section-kicker">
              产品改进统计
            </view>
            <view class="account-section__copy">
              只统计听、查、录、补证和整理任务是否成功。不记录搜索原词、录音内容、账号编号或设备位置。原始事件最长保留 90 天，之后只留日汇总。
            </view>
          </view>

          <view
            v-if="!curationSummary && !hasAdmin"
            class="account-section"
          >
            <view class="section-kicker">
              申请成为整理员
            </view>
            <view class="account-section__copy">
              熟悉本地写法、读音或资料来源？可申请词条或地区整理权限。授权范围和期限会公开记录。
            </view>
            <BaseButton
              class="account-section__action"
              size="small"
              :text="curationActionText"
              @click="toCuration"
            />
          </view>
        </template>
      </template>

      <template v-else>
        <view class="guest-profile immersive-shell">
          <view class="guest-profile__meta">
            <view class="guest-title">
              我的乡音
            </view>
            <view class="guest-eyebrow">
              还没有登录
            </view>
          </view>
          <view class="guest-copy">
            登录后可以录乡音、收藏词条，随时查看自己的投稿。
          </view>
          <BaseButton
            class="guest-action guest-primary login-button"
            block
            variant="light"
            @click="openLoginFromMine"
          >
            登录或创建账户
          </BaseButton>
        </view>
        <view class="guest-shortcuts">
          <t-cell
            class="guest-shortcut pressable"
            title="听乡音"
            arrow
            hover
            :bordered="false"
            custom-style="min-height: 56px; padding: 10px;"
            aria-label="先去听乡音"
            role="button"
            tabindex="0"
            @click="toHome"
            @keydown.enter.space.prevent="toHome"
          />
          <t-cell
            class="guest-shortcut pressable"
            title="查词条"
            arrow
            hover
            :bordered="false"
            custom-style="min-height: 56px; padding: 10px;"
            aria-label="先去查词条"
            role="button"
            tabindex="0"
            @click="toSearch"
            @keydown.enter.space.prevent="toSearch"
          />
        </view>
      </template>
      <AccountSettingsMenu
        v-if="!loggedIn || loading || loadError"
        appearance-only
        @appearance="toAppearance"
      />
    </view>
  </AppShell>
</template>

<script>
import TCell from '@tdesign/uniapp/cell/cell.vue';
import AppShell from '@/components/AppShell.vue';
import BaseButton from '@/components/BaseButton.vue';
import confirmDialog from '@/components/ConfirmDialog';
import { notify, notifySuccess } from '@/services/feedback';
import { openLoginFromMine } from '@/services/authJourney';
import { getCurationSummary } from '@/services/entryRecording';
import { CAPABILITIES, isCapabilityEnabled } from '@/services/capabilities';
import {
  goCollections,
  goRecordingDrafts,
  goCircleList,
  goContributionHistory,
  goCurationWorkbench,
  goCuratorApplication,
  goHome,
  goMails,
  openPage,
  ROUTES,
  goRecord,
  goSearch,
  goEntryBookmarks,
  goUserEmail,
  goUserInformation,
  goUserPassword,
} from '@/services/navigation';
import { readAppSession, resolveSessionUserId } from '@/services/session';
import { useDialectCapabilities } from '@/services/dialectCapabilities';
import { dialectCardLabel, readingLocation } from '@/utils/dialectTree';
import {
  bindingWechat as bindingWechatService,
  cancelBindingWechat as cancelBindingWechatService,
  clearUserInfo,
  getUserInfo,
} from '@/services/user';
// #ifdef H5
import { BASE_URL } from '@/const/urls';
// #endif
import visibleProfileName from '@/services/users/profileIdentity';
import AccountSettingsMenu from './me/components/AccountSettingsMenu.vue';
import AccountActivity from './me/components/AccountActivity.vue';

export default {
  components: {
    AppShell, BaseButton, TCell, AccountSettingsMenu, AccountActivity,
  },
  setup() { return { caps: useDialectCapabilities() }; },
  data() {
    return {
      id: '',
      profileVersion: 0,
      visible: true,
      avatar: '',
      nickname: '',
      username: '',
      originalAccount: false,
      primaryDialect: null,
      recordingsCount: 0,
      sensesCount: 0,
      entriesCount: 0,
      evidenceCount: 0,
      followerCount: 0,
      followingCount: 0,
      unreadMailsCount: 0,
      followedDialects: [],
      email: '',
      hasPassword: true,
      wechatBound: false,
      canUseWechatAuth: isCapabilityEnabled(CAPABILITIES.WECHAT_AUTH),
      isBinding: false,
      loading: Boolean(uni.getStorageSync('token')),
      loadError: '',
      loggedIn: Boolean(uni.getStorageSync('token')),
      curationSummary: null,
      hasAdmin: false,
    };
  },
  computed: {
    avatarFallback() {
      const displayName = String(this.nickname || '').trim()
        || String(this.username || '').trim();
      return displayName.slice(0, 1) || '乡';
    },
    showActivity() {
      return this.caps.hasHeritage || this.caps.hasRewards;
    },
    locationText() {
      return readingLocation(this.primaryDialect) || dialectCardLabel(this.primaryDialect);
    },
    sessionOwner() {
      return String(readAppSession().id);
    },
    contributionMetrics() {
      return [
        { label: '录音', value: this.recordingsCount },
        { label: '词条', value: this.entriesCount },
        { label: '义项', value: this.sensesCount },
      ];
    },
    showWechatMenu() {
      return this.canUseWechatAuth || this.wechatBound;
    },
    curatorPending() {
      const pending = this.curationSummary?.pending || {};
      const currentKeys = [
        'legacy_candidates', 'entries', 'senses', 'recordings',
        'pronunciations', 'recording_links',
      ];
      if (currentKeys.some((key) => Object.prototype.hasOwnProperty.call(pending, key))) {
        return currentKeys.reduce((total, key) => total + Number(pending[key] || 0), 0);
      }
      return Object.values(pending).reduce(
        (total, value) => total + Number(value || 0),
        0,
      );
    },
    curationActionText() {
      if (!this.curationSummary) return '提交整理员申请';
      return `管理与审核 · ${this.curatorPending ? `${this.curatorPending} 项待办` : '进入工作台'}`;
    },
  },
  watch: {
    sessionOwner() {
      this.id = '';
      this.avatar = '';
      this.nickname = '';
      this.username = '';
      this.primaryDialect = null;
      this.originalAccount = false;
      this.followedDialects = [];
      this.email = '';
      this.unreadMailsCount = 0;
      this.curationSummary = null;
      this.hasAdmin = false;
      this.loadError = '';
      this.profileVersion += 1;
      this.loggedIn = Boolean(this.sessionOwner);
      this.loading = this.loggedIn;
      if (this.visible && this.loggedIn) this.getInfo();
    },
  },
  beforeMount() {
    if (!this.profileVersion) this.getInfo();
  },
  onShow() {
    this.visible = true;
    this.canUseWechatAuth = isCapabilityEnabled(CAPABILITIES.WECHAT_AUTH);
    this.loggedIn = Boolean(readAppSession().id);
    if (this.loggedIn) this.getInfo();
  },
  onHide() { this.visible = false; },
  onUnload() { this.profileVersion += 1; },
  methods: {
    dialectCardLabel,
    toFiles() { openPage(ROUTES.media); },
    toMailsPage() {
      goMails();
    },
    toChangePasswordPage() {
      goUserPassword();
    },
    toEmailPage() {
      goUserEmail();
    },
    toAppearance() {
      openPage(ROUTES.appearanceSettings);
    },
    toUserInfoPage() {
      goUserInformation();
    },
    choosePrimaryDialect() {
      openPage(ROUTES.userInformation, { choose_dialect: 1 });
    },
    openLoginFromMine,
    toSearch() {
      goSearch();
    },
    toHome() {
      goHome();
    },
    toCreate() {
      goRecord();
    },
    goCollections,
    goRecordingDrafts,
    toBookmarks() { goEntryBookmarks(); },
    toCircleList() { goCircleList(); },
    toContributionHistory() {
      goContributionHistory();
    },
    // #ifdef H5
    openAdmin() {
      if (this.hasAdmin) {
        window.open(`${BASE_URL.replace(/\/$/u, '')}/admin/`, '_blank', 'noopener,noreferrer');
      }
    },
    // #endif
    toCuration() {
      if (this.curationSummary) goCurationWorkbench();
      else goCuratorApplication();
    },
    async getInfo() {
      const id = resolveSessionUserId();
      this.profileVersion += 1;
      const version = this.profileVersion;
      const current = () => version === this.profileVersion
        && String(readAppSession().id) === String(id);
      if (!id) {
        this.loading = false;
        if (!uni.getStorageSync('token')) this.loggedIn = false;
        return;
      }
      this.loading = true;
      this.loadError = '';
      this.curationSummary = null;
      this.hasAdmin = false;
      try {
        const userInfo = await getUserInfo(id, true);
        if (!current()) return;
        if (String(userInfo.user.id) !== String(id)) throw new Error('账户已更换，请重新查看');
        this.id = userInfo.user.id;
        // #ifdef H5
        this.hasAdmin = Boolean(userInfo.user.admin_links?.some((item) => item.path === '/admin/'));
        // #endif
        this.avatar = userInfo.user.avatar;
        this.originalAccount = userInfo.user.original_account === true;
        this.username = visibleProfileName(userInfo.user.username);
        this.nickname = visibleProfileName(userInfo.user.nickname) || this.username;
        this.primaryDialect = userInfo.user.primary_dialect;
        this.recordingsCount = userInfo.contribution.recordings_total
          ?? userInfo.contribution.recordings ?? 0;
        this.entriesCount = userInfo.contribution.entries_total
          ?? userInfo.contribution.entries ?? 0;
        this.sensesCount = userInfo.contribution.senses_total
          ?? userInfo.contribution.senses ?? 0;
        this.evidenceCount = userInfo.contribution.evidence ?? 0;
        this.followerCount = userInfo.user.follower_count || 0;
        this.followingCount = userInfo.user.following_count || 0;
        this.followedDialects = userInfo.user.followed_dialects || [];
        this.unreadMailsCount = userInfo.notification
          ? userInfo.notification.statistics.unread
          : 0;
        this.email = userInfo.user.email || '';
        this.wechatBound = Boolean(userInfo.user.wechat);
        this.hasPassword = userInfo.user.has_password !== false;
        if (userInfo.user.can_curate !== false) this.loadCurationSummary(current);
      } catch (error) {
        if (current()) this.loadError = error?.message || '资料加载失败，请检查网络后重试';
      } finally {
        if (current()) this.loading = false;
      }
    },
    async loadCurationSummary(current) {
      try {
        const summary = await getCurationSummary();
        if (current()) this.curationSummary = summary;
      } catch (error) {
        if (current()) this.curationSummary = null;
      }
    },
    async exit() {
      const confirmed = await confirmDialog({
        title: '退出登录？',
        content: '退出后将回到游客模式，本地草稿仍会保留。',
        confirmText: '退出',
        danger: true,
      });
      if (!confirmed) return;
      clearUserInfo();
      goHome(true);
      notifySuccess('登出成功');
    },
    async onWechatMenuTap() {
      const id = resolveSessionUserId();
      if (this.isBinding || !id) return;
      if (this.wechatBound) {
        await this.unbindWechat(id);
        return;
      }
      if (!this.canUseWechatAuth) return;
      await this.bindWechat(id);
    },
    async bindWechat(id) {
      const confirmed = await confirmDialog({
        title: '绑定当前微信？',
        content: '绑定后可用这个微信一键登录。头像请到编辑资料里授权，昵称请到修改昵称里填入。',
        confirmText: '去授权',
      });
      if (!confirmed) return;
      this.isBinding = true;
      try {
        await bindingWechatService(id, false);
        notifySuccess('绑定成功');
        await this.getInfo();
        const goEdit = await confirmDialog({
          title: '要用微信头像吗？',
          content: '去编辑资料可授权微信头像；去修改昵称可填入微信昵称。',
          confirmText: '去编辑资料',
          cancelText: '稍后',
        });
        if (goEdit) goUserInformation();
      } catch (err) {
        await this.handleBindError(id, err);
      } finally {
        this.isBinding = false;
      }
    },
    async handleBindError(id, err) {
      const message = err?.message || '绑定失败，请检查网络后重试';
      if (err?.statusCode === 409 && message.includes('该账户已绑定微信')) {
        const overwrite = await confirmDialog({
          title: '更换绑定的微信？',
          content: '这个账号已经绑过微信。要用现在这个微信替换吗？',
          confirmText: '替换',
        });
        if (!overwrite) return;
        try {
          await bindingWechatService(id, true);
          notifySuccess('绑定成功');
          await this.getInfo();
        } catch (retryError) {
          notify({ title: retryError?.message || '绑定失败，请检查网络后重试' });
        }
        return;
      }
      notify({ title: message });
    },
    async unbindWechat(id) {
      if (!this.email) {
        const goEmail = await confirmDialog({
          title: '还不能解绑',
          content: '解绑前请先绑定邮箱，否则可能无法再登录这个账号。',
          confirmText: '去绑定邮箱',
        });
        if (goEmail) goUserEmail();
        return;
      }
      const confirmed = await confirmDialog({
        title: '解绑微信？',
        content: '解绑后不能再用这个微信登录，邮箱和密码登录不受影响。',
        confirmText: '解绑',
        danger: true,
      });
      if (!confirmed) return;
      this.isBinding = true;
      try {
        await cancelBindingWechatService(id);
        notifySuccess('解绑成功');
        await this.getInfo();
      } catch (err) {
        notify({ title: (err && err.message) || '解绑失败，请检查网络后重试' });
      } finally {
        this.isBinding = false;
      }
    },
  },
};
</script>

<style scoped>
.account-page {
  color: var(--dress-home-bg-color, var(--text-color));
  background: var(--dress-home-bg-background, transparent);
  max-width: 680px;
  min-width: 0;
  margin-inline: auto;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 14px;
}
.state-card, .hero, .archive-menu, .account-section,
.guest-shortcut, .contribution-stats {
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
  overflow: hidden;
}
.hero, .account-section, .state-card { padding: 14px; }
.state-card, .account-section__copy { color: var(--text-secondary-color); line-height: 1.65; }
.state-action, .account-section__action { margin-top: 12px; }
.hero {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  align-items: center;
  gap: 12px;
  background: linear-gradient(145deg, var(--accent-subtle-color), var(--surface-color) 62%);
}
.avatar {
  width: 56px;
  height: 56px;
  border-radius: var(--radius-pill);
  background: var(--surface-color);
  color: var(--dress-avatar-frame-color, var(--accent-color));
  border: var(--dress-avatar-frame-border-width, 1px) solid
    var(--dress-avatar-frame-border-color, var(--border-color));
}
.avatar--fallback {
  display: grid;
  place-items: center;
  font: 800 30px/1 STSong, SimSun, serif;
}
.name, .handle, .accent-link, .dialect-badge, .number { overflow-wrap: anywhere; }
.name { font-size: var(--font-size-xl); font-weight: 800; }
.handle, .activity-meta, .label {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}
.handle { margin-top: 3px; }
.accent-choice { margin-top: 7px; }
.accent-link {
  display: flex;
  align-items: center;
  gap: 6px;
  min-height: 36px;
  font-weight: 600;
  font-size: var(--font-size-sm);
  color: var(--accent-color);
}
.accent-star {
  flex: 0 0 15px;
  height: 15px;
  background: currentColor;
  clip-path: polygon(50% 0, 64% 34%, 100% 38%, 72% 62%, 81% 100%, 50% 79%,
    19% 100%, 28% 62%, 0 38%, 36% 34%);
}
.profile-actions, .activity-meta, .chip-row {
  grid-column: 1 / -1;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px;
}
.profile-actions, .activity-meta { justify-content: space-between; }
.activity-meta { border-top: 1px solid var(--border-color); padding-top: 10px; }
.guest-profile {
  padding: 18px;
  border: 1px solid var(--immersive-border-color);
  border-radius: var(--radius-lg);
  background: radial-gradient(circle at 88% 4%, var(--immersive-glow-color), transparent 34%),
    linear-gradient(150deg, var(--immersive-bg-strong-color), var(--immersive-bg-soft-color) 70%);
  color: var(--on-immersive-color);
}
.guest-profile__meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 6px;
}
.guest-eyebrow { color: var(--immersive-accent-color); font-size: var(--font-size-sm); }
.guest-title { font: 800 calc(var(--font-size-xl) + 6px)/1.3 STSong, SimSun, serif; }
.guest-copy { margin: 10px 0 15px; color: var(--on-immersive-muted-color); line-height: 1.6; }
.guest-shortcuts {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 10px;
}
.dialect-badge {
  display: inline-flex;
  padding: 5px 10px;
  border-radius: var(--radius-pill);
  font-size: var(--font-size-xs);
  background: var(--accent-subtle-color);
  color: var(--accent-color);
}
.section-kicker { margin-bottom: 8px; font-size: var(--font-size-base); font-weight: 700; }
.menu-kicker { margin: 14px 14px 0; }
.account-section__copy { font-size: var(--font-size-sm); }
.pressable { cursor: pointer; }
.pressable:active { opacity: 0.72; }
.pressable:focus-visible { outline: 2px solid var(--accent-color); outline-offset: -2px; }
.contribution-stats {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8px;
  padding: 12px;
}
.social-stat { display: grid; gap: 4px; text-align: center; }
.number { font-size: var(--font-size-xl); font-weight: 800; font-variant-numeric: tabular-nums; }
</style>
