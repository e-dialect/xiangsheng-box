<template>
  <PageShell
    :title="pageTitle"
    :back-fallback="ROUTES.home"
  >
    <BaseLoading
      v-if="loading"
      text="正在读取用户档案…"
    />
    <EmptyState
      v-else-if="loadError"
      :title="loadError"
      :description="id ? '检查网络后再试，已打开的用户编号会保留。' : '请从主页、方言圈或消息重新进入用户档案。'"
      :action-text="id ? '重新加载' : '返回听乡音'"
      @action="handleLoadError"
    />
    <template v-else>
      <view
        class="profile-overview"
        data-profile-section="overview"
      >
        <view class="hero">
          <image
            v-if="userInfo.user.avatar"
            class="avatar"
            :src="userInfo.user.avatar"
            mode="aspectFill"
          />
          <view
            v-else
            class="avatar avatar--fallback"
            aria-hidden="true"
          >
            {{ profileInitial }}
          </view>
          <view class="hero-copy">
            <view class="profile-eyebrow">
              乡友档案
            </view>
            <view class="name">
              {{ publicName || '未命名乡友' }}
            </view>
            <view
              v-if="publicUsername || !userInfo.user.username"
              class="handle"
            >
              乡声号 {{ publicUsername || '未设置' }}
            </view>
            <view class="bio">
              {{ bioText }}
            </view>
            <view class="meta-row">
              <view
                v-if="userInfo.user.primary_dialect"
                class="dialect-badge"
              >
                {{ locationText }}
              </view>
              <view
                v-else
                class="meta"
              >
                未填写方言点
              </view>
            </view>
          </view>
        </view>

        <view class="social-stats">
          <view class="social-stat">
            <view class="number">
              {{ displayRecordingsCount }}
            </view>
            <view class="label">
              录音
            </view>
          </view>
          <view class="social-stat">
            <view class="number">
              {{ userInfo.user.following_count }}
            </view>
            <view class="label">
              关注
            </view>
          </view>
          <view class="social-stat">
            <view class="number">
              {{ userInfo.user.follower_count }}
            </view>
            <view class="label">
              粉丝
            </view>
          </view>
        </view>
      </view>

      <view
        v-if="isSelf"
        class="profile-actions"
      >
        <view class="action-slot">
          <BaseButton
            variant="ghost"
            size="small"
            block
            @click="goUserInformation"
          >
            编辑资料
          </BaseButton>
        </view>
        <view class="action-slot">
          <BaseButton
            variant="ghost"
            size="small"
            block
            @click="goMails"
          >
            消息
          </BaseButton>
        </view>
        <view class="action-slot">
          <BaseButton
            size="small"
            block
            @click="goRecord"
          >
            录乡音
          </BaseButton>
        </view>
      </view>
      <view
        v-else
        class="profile-actions"
      >
        <view class="action-slot">
          <BaseButton
            block
            size="small"
            :variant="userInfo.user.is_following ? 'ghost' : 'primary'"
            :disabled="followingBusy"
            :loading="followingBusy"
            @click="toggleFollow"
          >
            {{ userInfo.user.is_following ? '已关注' : '关注' }}
          </BaseButton>
        </view>
        <view class="action-slot">
          <BaseButton
            variant="ghost"
            size="small"
            block
            @click="openMail"
          >
            私信
          </BaseButton>
        </view>
      </view>

      <view
        class="works"
        data-profile-section="contributions"
      >
        <view
          class="works-tabs"
          role="tablist"
          aria-label="公开贡献类型"
        >
          <view
            class="works-tab pressable"
            :class="{ active: worksTab === 'recordings' }"
            role="tab"
            tabindex="0"
            :aria-selected="worksTab === 'recordings' ? 'true' : 'false'"
            @tap="selectWorksTab('recordings')"
            @keydown.enter.space.stop.prevent="selectWorksTab('recordings')"
          >
            录音 {{ displayRecordingsCount }}
          </view>
          <view
            class="works-tab pressable"
            :class="{ active: worksTab === 'entries' }"
            role="tab"
            tabindex="0"
            :aria-selected="worksTab === 'entries' ? 'true' : 'false'"
            @tap="selectWorksTab('entries')"
            @keydown.enter.space.stop.prevent="selectWorksTab('entries')"
          >
            词条 {{ isSelf ? displayEntriesCount : '' }}
          </view>
          <view
            class="works-tab pressable"
            :class="{ active: worksTab === 'senses' }"
            role="tab"
            tabindex="0"
            :aria-selected="worksTab === 'senses' ? 'true' : 'false'"
            @tap="selectWorksTab('senses')"
            @keydown.enter.space.stop.prevent="selectWorksTab('senses')"
          >
            义项 {{ displaySensesCount }}
          </view>
        </view>
        <view
          v-if="isSelf || (!showPublicRecordings && worksTab !== 'entries')"
          class="works-empty"
        >
          <view class="works-empty-title">
            {{ worksPanelTitle }}
          </view>
          <view class="works-empty-copy">
            {{ worksPanelCopy }}
          </view>
          <BaseButton
            v-if="isSelf && worksCount === 0 && worksTab === 'recordings'"
            class="works-empty-action"
            block
            @click="goRecord"
          >
            去录乡音
          </BaseButton>
          <BaseButton
            v-else-if="isSelf"
            class="works-empty-action"
            variant="ghost"
            block
            @click="goContributionHistory"
          >
            查看贡献履历
          </BaseButton>
          <BaseButton
            v-else
            class="works-empty-action"
            variant="ghost"
            block
            @click="goHome"
          >
            先去听乡音
          </BaseButton>
        </view>
        <view
          v-if="showPublicRecordings"
          class="profile-recordings"
        >
          <BaseLoading
            v-if="recordingsLoading && !recordings.length"
            text="正在读取公开录音…"
          />
          <EmptyState
            v-else-if="recordingsError"
            title="暂时无法读取公开录音"
            action-text="重新加载录音"
            @action="loadPublicRecordings()"
          />
          <EmptyState
            v-else-if="!recordings.length"
            title="暂时没有可听的公开录音"
          />
          <EntryRecordingCard
            v-for="recording in recordings"
            :key="recording.id"
            :recording="recording"
            :community="false"
            @open-entry="goEntryDetail"
          />
          <text
            v-if="recordingsMoreError"
            role="status"
          >
            更多乡音暂时没加载出来，已显示的录音仍可听。
          </text>
          <BaseButton
            v-if="hasMoreRecordings"
            variant="ghost"
            :loading="recordingsLoading"
            :text="recordingsMoreError ? '重试加载更多乡音' : '听更多乡音'"
            @click="loadPublicRecordings(true)"
          />
        </view>
        <view
          v-if="worksTab === 'entries'"
          class="profile-recordings"
        >
          <BaseLoading
            v-if="entriesLoading && !publicEntries.length"
            text="正在读取公开词条…"
          />
          <EmptyState
            v-else-if="entriesError && !publicEntries.length"
            title="暂时无法读取公开词条"
            action-text="重新加载词条"
            @action="loadPublicEntries()"
          />
          <EmptyState
            v-else-if="!publicEntries.length"
            title="还没有可查看的公开词条"
          />
          <view
            v-for="entry in publicEntries"
            :key="entry.id"
            class="profile-entry"
            @click.self="goEntryDetail(entry.id)"
          >
            <BaseButton
              variant="ghost"
              :text="entryTitle(entry)"
              :aria-label="`查看词条：${entryTitle(entry)}`"
              @click="goEntryDetail(entry.id)"
            />
            <text
              v-if="entry.summary && entry.summary !== entryTitle(entry)"
              @click="goEntryDetail(entry.id)"
            >
              {{ entry.summary }}
            </text>
            <text
              v-if="entry.usage_dialect"
              class="profile-entry__dialect"
              @click="goEntryDetail(entry.id)"
            >
              {{ dialectCardLabel(entry.usage_dialect) }}
            </text>
          </view>
          <text
            v-if="entriesError && publicEntries.length"
            role="status"
          >
            更多词条暂时没加载出来，已显示的词条仍可查看。
          </text>
          <BaseButton
            v-if="hasMoreEntries"
            variant="ghost"
            :loading="entriesLoading"
            :text="entriesError ? '重试加载更多词条' : '查看更多词条'"
            @click="loadPublicEntries(true)"
          />
        </view>
      </view>
    </template>
  </PageShell>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import EntryRecordingCard from '@/components/EntryRecordingCard.vue';
import PageShell from '@/components/PageShell.vue';
import { returnFromUnavailable } from '@/services/authJourney';
import { requireAuth } from '@/services/authGuard';
import {
  entryTitle, listPublicCreatorEntries, listRecordings, pageResults,
} from '@/services/entryRecording';
import { followUser, unfollowUser } from '@/services/following';
import {
  goContributionHistory,
  goEntryDetail,
  goHome,
  goMailSend,
  goMails,
  goRecord,
  goUserInformation,
  ROUTES,
} from '@/services/navigation';
import { getUserInfo } from '@/services/user';
import { dialectCardLabel } from '@/utils/dialectTree';
import { stopAudio } from '@/utils/audio';
import visibleProfileName from '@/services/users/profileIdentity';

export default {
  components: {
    BaseButton, BaseLoading, EmptyState, EntryRecordingCard, PageShell,
  },
  data() {
    return {
      ROUTES,
      id: 0,
      profileViewerId: String(uni.getStorageSync('id') || ''),
      loading: true,
      loadError: '',
      userInfo: {
        user: {
          avatar: '',
          nickname: '',
          username: '',
          primary_dialect: null,
          follower_count: 0,
          following_count: 0,
          is_following: false,
        },
        contribution: {
          recordings: 0,
          senses: 0,
          entries: 0,
        },
      },
      followingBusy: false,
      worksTab: 'recordings',
      recordings: [],
      recordingsLoading: false,
      recordingsError: false,
      recordingsMoreError: false,
      recordingPage: 1,
      hasMoreRecordings: false,
      publicEntries: [],
      entriesLoading: false,
      entriesError: false,
      entryPage: 0,
      hasMoreEntries: false,
    };
  },
  computed: {
    publicUsername() {
      return visibleProfileName(this.userInfo.user.username);
    },
    publicName() {
      return visibleProfileName(this.userInfo.user.nickname) || this.publicUsername;
    },
    locationText() {
      return dialectCardLabel(this.userInfo.user.primary_dialect);
    },
    pageTitle() {
      return this.publicName || '用户档案';
    },
    bioText() {
      if (!this.userInfo.user.primary_dialect) return '在这里记录自己的乡音';
      const dialect = this.locationText;
      return `在「${dialect}」记录乡音`;
    },
    profileInitial() {
      return this.publicName.slice(0, 1) || '乡';
    },
    isSelf() {
      const mine = Number(this.profileViewerId);
      const theirs = Number(this.id);
      return Boolean(mine) && mine === theirs;
    },
    displayRecordingsCount() {
      return this.contributionCount('recordings');
    },
    displaySensesCount() {
      return this.contributionCount('senses');
    },
    displayEntriesCount() {
      return this.contributionCount('entries');
    },
    worksCount() {
      return this.contributionCount(this.worksTab);
    },
    showPublicRecordings() {
      return this.worksTab === 'recordings' && this.userInfo.contribution?.recordings > 0;
    },
    worksPanelTitle() {
      if (this.worksCount > 0) {
        if (this.worksTab === 'entries') return `参与 ${this.worksCount} 个词条`;
        if (this.worksTab === 'senses') return `补充 ${this.worksCount} 个义项`;
        return `留下 ${this.worksCount} 段录音`;
      }
      if (this.worksTab === 'entries') {
        return this.isSelf ? '还没有参与词条整理' : '还没有公开词条贡献';
      }
      if (this.worksTab === 'senses') {
        return this.isSelf ? '还没有提交义项' : '还没有公开义项';
      }
      return this.isSelf ? '还没有录音' : '还没有公开录音';
    },
    worksPanelCopy() {
      if (this.worksCount > 0) {
        return this.isSelf
          ? '完整记录在贡献履历中，可按录音、补证、修订和地区足迹查看。'
          : '这里只展示公开贡献数量；具体词条和录音可从听、查页面发现。';
      }
      if (this.worksTab === 'entries') {
        return this.isSelf
          ? '词条承载同一个词及其读音身份；不会写字也可以先录音。'
          : 'TA 还没有公开词条贡献。先去听乡音，或者稍后再来看看。';
      }
      if (this.worksTab === 'senses') {
        return this.isSelf
          ? '义项记录同一词条下相关的编号义、用法和例句。'
          : 'TA 还没有公开义项。先去听推荐，或者稍后再来看看。';
      }
      return this.isSelf
        ? '每段录音独立保存地区、大意和授权，并可关联多个词条。'
        : 'TA 还没有公开录音。先去听推荐，或者稍后再来看看。';
    },
  },
  async onLoad(options) {
    const id = String(options?.id || '');
    this.id = /^[1-9][0-9]*$/.test(id) && Number.isSafeInteger(Number(id)) ? id : '';
    await this.getInfo();
  },
  async onShow() {
    if (this.id && this.profileViewerId !== String(uni.getStorageSync('id') || '')) {
      await this.getInfo(false);
    }
  },
  onHide() {
    stopAudio();
  },
  onUnload() {
    stopAudio();
  },
  methods: {
    goUserInformation,
    goRecord,
    goMails,
    goHome,
    goEntryDetail,
    dialectCardLabel,
    entryTitle,
    goContributionHistory,
    handleLoadError() {
      if (this.id) {
        this.getInfo();
        return;
      }
      goHome(true);
    },
    selectWorksTab(tab) {
      this.worksTab = tab;
      if (tab === 'entries' && !this.entryPage && !this.entriesError) this.loadPublicEntries();
      if (this.showPublicRecordings && !this.recordings.length && !this.recordingsError) {
        this.loadPublicRecordings();
      }
    },
    openMail() {
      if (!requireAuth('dm', { page: 'user_detail', userId: this.id })) return;
      goMailSend(this.id);
    },
    contributionCount(kind) {
      const contribution = this.userInfo.contribution || {};
      if (this.isSelf) {
        return contribution[`${kind}_total`] ?? contribution[kind] ?? 0;
      }
      return contribution[kind] ?? 0;
    },
    async getInfo(loadRecordings = true) {
      if (!this.id) {
        this.loading = false;
        this.loadError = '缺少用户编号，请从主页或搜索再打开一次';
        return;
      }
      const viewerId = String(uni.getStorageSync('id') || '');
      this.profileViewerId = viewerId;
      this.loading = true;
      this.loadError = '';
      try {
        const profile = await getUserInfo(this.id, true);
        if (this.profileViewerId !== viewerId) return;
        this.userInfo = profile;
      } catch (error) {
        if (this.profileViewerId !== viewerId) return;
        if (returnFromUnavailable(error.statusCode)) return;
        this.loadError = error?.message || '用户档案加载失败，请检查网络后重试';
      } finally {
        if (this.profileViewerId === viewerId) this.loading = false;
      }
      if (loadRecordings && !this.loadError && this.showPublicRecordings) {
        await this.loadPublicRecordings();
      }
    },
    async loadPublicRecordings(more = false) {
      if (this.recordingsLoading || (more && !this.hasMoreRecordings)) return;
      const page = more ? this.recordingPage + 1 : 1;
      this.recordingsLoading = true;
      this.recordingsError = false;
      this.recordingsMoreError = false;
      try {
        const response = await listRecordings({ recorder_id: this.id, page });
        const existing = more ? this.recordings : [];
        const loadedIds = new Set(existing.map((recording) => recording.id));
        this.recordings = [
          ...existing, ...pageResults(response).filter((recording) => !loadedIds.has(recording.id)),
        ];
        this.recordingPage = page;
        this.hasMoreRecordings = Boolean(response.next);
      } catch {
        if (more) this.recordingsMoreError = true;
        else this.recordingsError = true;
      } finally {
        this.recordingsLoading = false;
      }
    },
    async loadPublicEntries(more = false) {
      if (this.entriesLoading || (more && !this.hasMoreEntries)) return;
      const page = more ? this.entryPage + 1 : 1;
      this.entriesLoading = true;
      this.entriesError = false;
      try {
        const response = await listPublicCreatorEntries(this.id, page);
        const existing = more ? this.publicEntries : [];
        const loadedIds = new Set(existing.map((entry) => entry.id));
        this.publicEntries = [
          ...existing, ...pageResults(response).filter((entry) => !loadedIds.has(entry.id)),
        ];
        this.entryPage = page;
        this.hasMoreEntries = Boolean(response.next);
      } catch {
        this.entriesError = true;
      } finally {
        this.entriesLoading = false;
      }
    },
    async toggleFollow() {
      if (this.loading || this.loadError) return;
      if (!requireAuth('follow', { page: 'user_detail', userId: this.id })) return;
      if (this.followingBusy) return;
      this.followingBusy = true;
      const wasFollowing = this.userInfo.user.is_following;
      try {
        if (wasFollowing) {
          await unfollowUser(this.id);
        } else {
          await followUser(this.id);
        }
        this.userInfo.user.is_following = !wasFollowing;
        this.userInfo.user.follower_count = Math.max(
          0,
          Number(this.userInfo.user.follower_count || 0) + (wasFollowing ? -1 : 1),
        );
      } catch {
        return;
      } finally {
        this.followingBusy = false;
      }
    },
  },
};
</script>

<style scoped>
.profile-recordings {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-3);
}

.profile-entry {
  cursor: pointer;
  display: grid;
  justify-items: start;
  gap: var(--space-2);
  padding: var(--space-3);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  overflow-wrap: anywhere;
}

.profile-entry__dialect {
  color: var(--muted-color);
  font-size: var(--font-size-sm);
}

.profile-overview {
  padding: var(--space-4);
  border-radius: var(--radius-lg);
  background: var(--accent-subtle-color);
}

.hero {
  display: flex;
  align-items: center;
  gap: var(--space-3);
}

.hero-copy {
  min-width: 0;
  flex: 1;
}

.avatar {
  width: 168rpx;
  height: 168rpx;
  border-radius: var(--radius-pill);
  background: var(--surface-subtle-color);
  flex-shrink: 0;
}

.avatar--fallback {
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--surface-color);
  color: var(--accent-color);
  font-family: STSong, SimSun, serif;
  font-size: 62rpx;
  font-weight: 900;
}

.profile-eyebrow {
  color: var(--accent-color);
  font-size: var(--font-size-xs);
  font-weight: 800;
  letter-spacing: 2rpx;
}

.name {
  margin-top: 4rpx;
  font-family: STSong, SimSun, serif;
  font-size: var(--font-size-xl);
  font-weight: 800;
}

.handle,
.bio,
.meta {
  margin-top: var(--space-1);
  color: var(--muted-color);
  font-size: var(--font-size-sm);
}

.bio {
  line-height: 1.5;
}

.meta-row {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
  margin-top: var(--space-2);
}

.dialect-badge,
.title-badge {
  display: inline-flex;
  padding: var(--space-1) var(--space-2);
  border-radius: var(--radius-pill);
  font-size: var(--font-size-xs);
}

.dialect-badge {
  background: var(--accent-subtle-color);
  color: var(--accent-color);
}

.title-badge {
  background: var(--surface-subtle-color);
  color: var(--text-secondary-color);
}

.social-stats {
  display: flex;
  margin-top: var(--space-3);
  padding-top: var(--space-3);
  border-top: 1px solid var(--border-color);
}

.social-stat {
  flex: 1;
  text-align: center;
}

.number {
  font-size: var(--font-size-xl);
  font-weight: 800;
}

.label {
  margin-top: var(--space-1);
  color: var(--muted-color);
  font-size: var(--font-size-xs);
}

.profile-actions {
  display: flex;
  gap: var(--space-2);
  margin-top: var(--space-3);
}

.action-slot {
  flex: 1;
  min-width: 0;
}

.works {
  margin-top: var(--space-4);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-color);
  overflow: hidden;
}

.works-tabs {
  display: flex;
  border-bottom: 1px solid var(--border-color);
}

.works-tab {
  flex: 1;
  padding: var(--space-3) 0;
  text-align: center;
  color: var(--muted-color);
  font-size: var(--font-size-sm);
}

.works-tab.active {
  color: var(--text-color);
  font-weight: 700;
  box-shadow: inset 0 -4rpx 0 var(--accent-color);
}

.works-empty {
  padding: var(--space-5) var(--space-3);
  text-align: center;
}

.works-empty-title {
  font-weight: 700;
}

.works-empty-copy {
  margin-top: var(--space-2);
  color: var(--muted-color);
  font-size: var(--font-size-sm);
  line-height: 1.6;
}

.works-empty-action {
  margin-top: var(--space-3);
}

.pressable {
  transition: opacity 200ms ease, transform 200ms ease;
}

.pressable:active {
  opacity: 0.72;
  transform: scale(0.98);
}

@media (prefers-reduced-motion: reduce) {
  .pressable {
    transition: none;
  }

  .pressable:active {
    transform: none;
  }
}
</style>
