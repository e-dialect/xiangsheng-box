<template>
  <PageShell
    :title="membershipView ? '圈子成员' : circle?.name || '方言圈'"
    content-class="circle-detail-content"
  >
    <BaseLoading
      v-if="loadingCircle"
      text="正在进入方言圈…"
    />
    <EmptyState
      v-else-if="error"
      :title="error"
      description="检查网络后再试，或返回方言圈广场选择其他地区。"
      action-text="重新加载"
      @action="loadCircle"
    />
    <view
      v-else-if="circle"
      class="circle-detail"
    >
      <view
        v-if="!membershipView && circle.navigation?.divisions.length"
        class="circle-divisions"
        role="group"
        aria-label="切换方言圈"
      >
        <BaseButton
          v-for="item in divisions"
          :key="item.id"
          size="small"
          :text="item.name"
          :variant="item.id === circle.id ? 'primary' : 'ghost'"
          :aria-pressed="String(item.id === circle.id)"
          @click="switchCircle(item.id)"
        />
      </view>
      <view class="circle-hero">
        <view class="circle-hero__heading">
          <view class="circle-hero__dialect">
            {{ membershipView ? circle.name : circle.dialect?.name || circle.name }}
          </view>
          <view class="circle-hero__stats">
            <text>{{ circle.recording_count }} 段公开录音</text>
            <text v-if="circle.member_count > 0">
              {{ circle.member_count }} 位成员
            </text>
            <text
              v-if="circle.is_member"
              class="membership-badge"
            >
              已加入
            </text>
          </view>
        </view>
        <view
          v-if="membershipView && circle.description"
          class="circle-hero__description"
        >
          {{ circle.description }}
        </view>
        <view class="circle-hero__links">
          <BaseButton
            v-if="membershipView"
            size="small"
            variant="ghost"
            :disabled="membershipBusy"
            :loading="membershipBusy"
            :text="circle.is_member ? '退出这个圈子' : '加入这个圈子'"
            @click="toggleMembership"
          />
          <template v-else>
            <BaseButton
              v-if="!circle.navigation?.divisions.length"
              size="small"
              variant="ghost"
              text="换个圈"
              @click="openDirectory"
            />
            <BaseButton
              size="small"
              variant="ghost"
              text="首页听这个圈"
              @click="listenHere"
            />
            <BaseButton
              size="small"
              variant="ghost"
              :text="circle.is_member ? '成员设置' : '成员与加入'"
              @click="openMembership"
            />
          </template>
        </view>
      </view>

      <DialectProfile
        v-if="!membershipView && circle.dialect?.id"
        :dialect="circle.dialect"
        compact
      />
      <view
        v-if="!membershipView"
        class="recording-section"
      >
        <view class="recording-section__heading">
          <view class="recording-section__title">
            圈内录音
          </view>
          <BaseButton
            v-if="recordings.length"
            size="small"
            text="录一段"
            @click="recordHere"
          />
        </view>
        <BaseLoading
          v-if="loadingRecordings && !recordings.length"
          text="正在寻找圈内乡音…"
        />
        <EmptyState
          v-else-if="recordingsError"
          :title="recordingsError"
          description="圈子资料已经载入，可以只重新获取公开录音。"
          action-text="重新获取录音"
          @action="loadRecordings()"
        />
        <EmptyState
          v-else-if="!recordings.length"
          title="圈里还没有公开录音"
          description="录下第一段乡音，邀请同乡一起补充词条和地区差异。"
          action-text="录第一段"
          @action="recordHere"
        />
        <view
          v-else
          class="recording-list"
        >
          <EntryRecordingCard
            v-for="recording in recordings"
            ref="recordingCards"
            :key="recording.id"
            circle-row
            concise-context
            :recording="recording"
            :attested="isAttested(recording)"
            @attest="attest"
            @open-entry="goEntryDetail"
            @continue="continueChain"
          />
        </view>
        <view
          v-if="hasMoreRecordings"
          class="recording-pagination"
        >
          <text
            v-if="moreError"
            role="status"
          >
            更多乡音暂时没加载出来，已显示的录音仍可听。
          </text>
          <BaseButton
            variant="ghost"
            :text="moreError ? '重试加载更多乡音' : '听更多乡音'"
            :loading="loadingRecordings"
            @click="loadRecordings(true)"
          />
        </view>
      </view>
    </view>
  </PageShell>
</template>

<script>
import {
  membershipSession, membershipRevision, acquireMembership, publishMembership, reconcileMembership,
  subscribeMembership,
} from '@/services/circleMembership';
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import DialectProfile from '@/components/DialectProfile.vue';
import EmptyState from '@/components/EmptyState.vue';
import EntryRecordingCard from '@/components/EntryRecordingCard.vue';
import PageShell from '@/components/PageShell.vue';
import { returnFromUnavailable } from '@/services/authJourney';
import { requireAuth } from '@/services/authGuard';
import { saveListenScope } from '@/services/listenFeed';
import {
  goEntryDetail, goHome, goRecord, openPage, ROUTES,
} from '@/services/navigation';
import {
  getCircle, joinCircle, leaveCircle, listCircleRecordings,
} from '@/services/guantou';
import { createUsageAttestation, pageResults, primaryEntryLink } from '@/services/entryRecording';
import { CAPABILITIES, ensureCapability } from '@/services/capabilities';
import { notify, notifySuccess } from '@/services/feedback';

export default {
  components: {
    BaseButton, BaseLoading, DialectProfile, EmptyState, EntryRecordingCard, PageShell,
  },
  data() {
    return {
      circle: null,
      membershipView: false,
      membershipAccount: null,
      membershipVersion: membershipRevision(),
      attested: new Set(),
      attesting: new Set(),
      disposed: false,
      circleId: null,
      error: '',
      loadingCircle: true,
      loadingRecordings: false,
      membershipBusy: false,
      recordings: [],
      recordingsError: '',
      recordingPage: 1,
      hasMoreRecordings: false,
      moreError: false,
    };
  },
  computed: {
    divisions() {
      const navigation = this.circle?.navigation;
      if (!navigation) return [];
      const all = navigation.root_id ? [{ id: navigation.root_id, name: '全部' }] : [];
      return all.concat(navigation.divisions.map((area) => ({
        id: area.id, name: area.name.replace(/大片$/u, ''),
      })));
    },
  },
  created() {
    // The membership controls live on a second page. The retained detail must
    // also hear a result arriving after the user has already navigated back.
    this.unsubscribeMembership = subscribeMembership(() => {
      if (!this.circle || this.disposed || this.membershipAccount !== membershipSession()) return;
      this.circle = reconcileMembership(this.circle, this.membershipVersion);
      this.membershipVersion = membershipRevision();
    });
  },
  beforeUnmount() {
    this.disposed = true;
    this.unsubscribeMembership?.();
  },
  onLoad(options = {}) {
    this.membershipView = options.view === 'membership';
    this.membershipAccount = membershipSession();
    this.circleId = Number(options.id);
    this.loadCircle();
  },
  onShow() {
    const account = membershipSession();
    if (this.membershipAccount !== account) {
      this.membershipAccount = account;
      this.attested.clear();
      this.attesting.clear();
      this.stopRecordingPlayback();
      this.circle = null;
      this.recordings = [];
      this.recordingPage = 1;
      this.hasMoreRecordings = false;
      this.loadingRecordings = false;
      this.recordingsError = '';
      this.moreError = false;
      this.loadCircle();
    }
  },
  onHide() {
    this.stopRecordingPlayback();
  },
  onUnload() {
    this.disposed = true;
    this.unsubscribeMembership?.();
    this.stopRecordingPlayback();
  },
  methods: {
    switchCircle(id) {
      if (id === this.circle?.id) return;
      this.stopRecordingPlayback();
      openPage(ROUTES.circleDetail, { id }, { replace: true });
    },
    listenHere() {
      if (this.membershipAccount !== membershipSession() || !this.circle?.dialect) return;
      saveListenScope(this.circle.dialect);
      goHome(true);
    },
    openDirectory() {
      openPage(ROUTES.circleList, { view: 'all' });
    },
    openMembership() {
      openPage(ROUTES.circleDetail, { id: this.circleId, view: 'membership' });
    },
    stopRecordingPlayback() {
      [this.$refs.recordingCards].flat().forEach((card) => {
        card?.stopPlayback();
      });
    },
    async loadCircle() {
      const account = membershipSession();
      const version = membershipRevision();
      this.loadingCircle = true;
      this.error = '';
      try {
        const result = await getCircle(this.circleId);
        if (this.disposed || account !== membershipSession()) return;
        this.circle = reconcileMembership(result, version);
        this.membershipVersion = membershipRevision();
        this.loadingCircle = false;
        if (!this.membershipView) await this.loadRecordings();
      } catch (error) {
        if (this.disposed || account !== membershipSession()) return;
        if (!returnFromUnavailable(error.statusCode)) this.error = error.message || '方言圈加载失败';
      } finally {
        if (!this.disposed && account === membershipSession()) this.loadingCircle = false;
      }
    },
    async loadRecordings(more = false) {
      if (this.loadingRecordings || (more && !this.hasMoreRecordings)) return;
      const account = membershipSession();
      const isCurrent = () => !this.disposed && account === membershipSession();
      const page = more ? this.recordingPage + 1 : 1;
      this.loadingRecordings = true;
      this.recordingsError = '';
      this.moreError = false;
      try {
        const response = await listCircleRecordings(this.circleId, {
          page,
          page_size: 12,
        });
        if (!isCurrent()) return;
        const existing = more ? this.recordings : [];
        const loadedIds = new Set(existing.map((recording) => recording.id));
        this.recordings = [
          ...existing, ...pageResults(response).filter((recording) => !loadedIds.has(recording.id)),
        ];
        this.recordingPage = page;
        this.hasMoreRecordings = Boolean(response.next);
      } catch (error) {
        if (!isCurrent()) return;
        if (more) this.moreError = true;
        else this.recordingsError = error.message || '圈内录音暂时无法读取';
      } finally {
        if (isCurrent()) this.loadingRecordings = false;
      }
    },
    isAttested(recording) {
      const entryId = primaryEntryLink(recording)?.entry?.id;
      return this.attested.has(`${entryId}:${recording.usage_dialect?.id}`);
    },
    async attest({ entryId, dialectId }) {
      if (!entryId || !dialectId) return;
      if (!requireAuth('attest_usage', {
        page: 'circle_detail', circleId: this.circleId, entryId, dialectId,
      })) return;
      if (!ensureCapability(CAPABILITIES.USAGE_ATTESTATION, 'circle_detail')) return;
      const key = `${entryId}:${dialectId}`;
      if (this.attesting.has(key) || this.attested.has(key)) return;
      const account = membershipSession();
      const isCurrent = () => !this.disposed && account === membershipSession();
      this.attesting.add(key);
      try {
        await createUsageAttestation(entryId, dialectId);
        if (isCurrent()) {
          this.attested.add(key);
          notifySuccess('已记下你这里也这么说');
        }
      } catch (error) {
        if (isCurrent()) notify({ title: error?.message || '确认失败，请稍后再试' });
      } finally {
        if (isCurrent()) this.attesting.delete(key);
      }
    },
    async toggleMembership() {
      if (!this.circle) return;
      if (!requireAuth('circle_join', { page: 'circle_detail', circleId: this.circle.id })) return;
      if (this.membershipBusy) return;
      const release = acquireMembership(this.circle.id);
      if (!release) return;
      const account = membershipSession();
      const { id } = this.circle;
      this.membershipBusy = true;
      try {
        const result = this.circle.is_member
          ? await leaveCircle(this.circle.id)
          : await joinCircle(this.circle.id);
        if (!publishMembership(account, id, result) || this.disposed) return;
        this.circle = { ...this.circle, ...result };
      } finally {
        release();
        this.membershipBusy = false;
      }
    },
    recordHere() {
      if (!requireAuth('record_recording', {
        page: 'circle_detail',
        circleId: this.circle.id,
        dialectId: this.circle.dialect.id,
      })) return;
      goRecord({ dialect_id: this.circle.dialect.id, circle_id: this.circle.id });
    },
    goEntryDetail,
    continueChain(entryId) {
      if (!requireAuth('record_recording', {
        page: 'circle_detail', circleId: this.circle.id, entryId, dialectId: this.circle.dialect.id,
      })) return;
      goRecord({
        entry_id: entryId, dialect_id: this.circle.dialect.id, circle_id: this.circle.id,
      });
    },
  },
};
</script>

<style scoped>
.circle-divisions {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(48px, 1fr));
  gap: var(--space-1);
}
.circle-divisions :deep(.base-button) {
  margin: 0;
  min-width: 0;
  padding-inline: 0;
}
.circle-divisions :deep(.t-button) { padding-inline: 3px; }
.circle-hero__links {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  margin-top: var(--space-2);
}

.circle-hero__links :deep(.base-button) {
  margin: 0;
}

.recording-pagination {
  display: grid;
  justify-items: center;
  gap: var(--space-2);
  margin-top: var(--space-3);
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}

:deep(.circle-detail-content) {
  padding: var(--space-3) 28rpx var(--space-5);
}

.circle-detail {
  display: grid;
  gap: var(--space-3);
}

.circle-hero {
  padding: var(--space-3);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--accent-subtle-color);
}

.circle-hero__heading,
.circle-hero__stats,
.recording-section__heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  flex-wrap: wrap;
}

.circle-hero__dialect,
.recording-section__title {
  margin-top: 4rpx;
  color: var(--text-color);
  font-family: STSong, SimSun, serif;
  font-size: var(--font-size-xl);
  font-weight: 900;
}

.circle-hero__description {
  margin-top: var(--space-2);
  color: var(--text-secondary-color);
  line-height: 1.65;
}

.circle-hero__stats {
  justify-content: flex-start;
}

.circle-hero__stats text {
  color: var(--muted-color);
  font-size: 22rpx;
}

.circle-hero__stats .membership-badge {
  color: var(--accent-color);
  font-weight: 700;
}

.recording-section {
  min-width: 0;
  padding: 0 var(--space-2);
}
.recording-section__heading :deep(.base-button) {
  margin: 0;
}

.recording-section > :deep(.base-loading),
.recording-section > :deep(.empty-state) {
  margin-top: var(--space-3);
}

</style>
