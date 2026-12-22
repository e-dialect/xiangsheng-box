<template>
  <PageShell title="贡献履历">
    <BaseLoading
      v-if="loading"
      text="正在整理你的贡献记录…"
    />
    <EmptyState
      v-else-if="error"
      title="贡献履历暂时没有加载出来"
      :description="error"
      action-text="重新加载"
      @action="load"
    />
    <template v-else>
      <view
        class="metric-strip"
        aria-label="贡献概览"
      >
        <view
          v-for="item in metrics"
          :key="item.key"
          class="metric-item"
        >
          <view class="metric-number">
            {{ item.value }}
          </view>
          <view class="metric-label">
            {{ item.label }}
          </view>
        </view>
      </view>

      <view class="archive-section">
        <BaseButton
          size="small"
          text="查看录音投稿状态"
          :loading="submissionsLoading"
          @click="loadSubmissions(1)"
        />
        <template v-if="submissions !== null">
          <text
            v-if="submissions.length"
            class="box-note"
          >
            打开一条投稿可查看公开展示授权记录。支持撤回的录音可在详情页撤回。
          </text>
          <text v-if="!submissions.length && !submissionsError">
            暂无录音投稿
          </text>
          <BaseButton
            v-for="row in submissions"
            :key="row.id"
            variant="ghost"
            :text="`${recordingStatusLabel(row)} · ${row.original_gloss}`"
            @click="goRecordingDetail(row.id)"
          />
          <BaseButton
            v-if="submissionsNext"
            variant="ghost"
            text="更多投稿"
            :disabled="submissionsLoading"
            @click="loadSubmissions(submissionsPage + 1)"
          />
        </template>
        <text v-if="submissionsError">
          {{ submissionsError }}
        </text>
      </view>
      <view class="archive-section">
        <view class="section-heading">
          <view>
            <view class="section-title">
              地区足迹
            </view>
          </view>
          <view class="section-count">
            {{ history.dialect_footprint?.length || 0 }} 处
          </view>
        </view>
        <view
          v-if="!history.dialect_footprint?.length"
          class="inline-empty"
        >
          录音或确认本地用法后，这里会显示你参与过的地区。
        </view>
        <view
          v-for="item in history.dialect_footprint"
          :key="item.dialect.id"
          class="footprint-row"
        >
          <view class="footprint-copy">
            <view
              class="footprint-mark"
              aria-hidden="true"
            />
            <DialectLabel
              :dialect="item.dialect"
              mode="card"
            />
          </view>
          <text class="row-value">
            {{ item.contribution_count }} 次参与
          </text>
        </view>
      </view>

      <view class="archive-section activity-section">
        <view class="section-heading">
          <view>
            <view class="section-title">
              最近参与
            </view>
          </view>
          <view class="section-count">
            {{ history.recent_activity?.length || 0 }} 条
          </view>
        </view>
        <EmptyState
          v-if="!history.recent_activity?.length"
          title="还没有贡献记录"
          description="你可以先录下一段会说的乡音，写法和音标都可以以后补。"
          action-text="去录乡音"
          @action="goRecord"
        />
        <view
          v-for="event in history.recent_activity"
          :key="`${event.kind}-${event.target_id}-${event.created_at}`"
          class="activity-row"
          :class="{ 'activity-row--linked': linked(event) }"
          @click="linked(event) && goRecordingDetail(event.target_id)"
        >
          <view
            class="activity-mark"
            aria-hidden="true"
          >
            {{ kindMark(event.kind) }}
          </view>
          <view class="activity-copy">
            <view class="activity-meta">
              <view class="activity-kind">
                {{ kindLabel(event.kind) }}
              </view>
              <view class="activity-date">
                {{ dateLabel(event.created_at) }}
              </view>
            </view>
            <view class="activity-label">
              {{ event.label }}
            </view>
            <view
              v-if="linked(event)"
              @click.stop
            >
              <BaseButton
                size="small"
                variant="ghost"
                text="查看录音详情"
                @click="goRecordingDetail(event.target_id)"
              />
            </view>
          </view>
        </view>
      </view>
    </template>
  </PageShell>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import DialectLabel from '@/components/DialectLabel.vue';
import EmptyState from '@/components/EmptyState.vue';
import PageShell from '@/components/PageShell.vue';
import { recordingStatusLabel } from '@/services/contributionStatus';
import { getMyContributionHistory, listRecordings } from '@/services/entryRecording';
import { goRecord, goRecordingDetail } from '@/services/navigation';
import { readAppSession } from '@/services/session';

export default {
  components: {
    BaseButton,
    BaseLoading,
    DialectLabel,
    EmptyState,
    PageShell,
  },
  data() {
    return {
      history: {},
      loading: true,
      error: '',
      submissions: null,
      submissionsLoading: false,
      submissionsPage: 0,
      submissionsVersion: 0,
      historyVersion: 0,
      reloadOnShow: false,
      submissionsNext: false,
      submissionsError: '',
    };
  },
  computed: {
    metrics() {
      const summary = this.history.summary || {};
      return [
        { key: 'recordings', label: '录音', value: summary.recordings || 0 },
        { key: 'evidence', label: '补证', value: summary.evidence || 0 },
        { key: 'revisions', label: '修订', value: summary.revisions || 0 },
        { key: 'dialects', label: '地区足迹', value: summary.dialects || 0 },
      ];
    },
  },
  onLoad() { this.load(); },
  onShow() {
    if (this.reloadOnShow) this.load();
    this.reloadOnShow = false;
  },
  onHide() {
    this.reloadOnShow = true;
    this.historyVersion += 1;
    this.history = {};
    this.submissionsVersion += 1;
    this.submissionsLoading = false;
    this.submissions = null;
    this.submissionsNext = false;
  },
  methods: {
    goRecordingDetail,
    goRecord,
    recordingStatusLabel,
    async loadSubmissions(page) {
      if (this.submissionsLoading) return;
      const version = this.submissionsVersion;
      const token = uni.getStorageSync('token');
      this.submissionsLoading = true;
      this.submissionsError = '';
      try {
        const data = await listRecordings({ mine: true, page });
        if (version !== this.submissionsVersion || token !== uni.getStorageSync('token')) return;
        this.submissions = page === 1 ? data.results : [...this.submissions, ...data.results];
        this.submissionsPage = page;
        this.submissionsNext = Boolean(data.next);
      } catch (error) {
        if (version === this.submissionsVersion) this.submissionsError = '录音投稿读取失败，请重试';
      } finally {
        if (version === this.submissionsVersion) this.submissionsLoading = false;
      }
    },
    linked(event) {
      return ['recording', 'usage_signal'].includes(event.kind) && Boolean(event.target_id);
    },
    kindLabel(kind) {
      return ({
        recording: '录音', evidence: '补证', revision: '修订', attestation: '地区确认', usage_signal: '乡音反馈',
      })[kind] || '贡献';
    },
    kindMark(kind) {
      return ({
        recording: '音', evidence: '证', revision: '修', attestation: '认', usage_signal: '听',
      })[kind] || '记';
    },
    dateLabel(value) { return value ? String(value).slice(0, 10) : '日期待补'; },
    async load() {
      this.historyVersion += 1;
      const version = this.historyVersion;
      // Startup can renew the same account from a stored string ID to a number.
      const viewerId = () => String(readAppSession().id || '');
      const viewer = viewerId();
      const valid = () => version === this.historyVersion && viewer === viewerId();
      this.loading = true;
      this.error = '';
      this.history = {};
      try {
        const result = await getMyContributionHistory();
        if (valid()) this.history = result || {};
      } catch (error) {
        if (valid()) this.error = error?.message || '请检查网络或登录状态后重试';
      } finally {
        if (valid()) this.loading = false;
      }
    },
  },
};
</script>

<style scoped>
.activity-row--linked { cursor: pointer; }
.metric-strip {
  display: grid;
  grid-template-columns: repeat(4, minmax(0, 1fr));
  margin-top: var(--space-3);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-color);
  overflow: hidden;
}

.metric-item {
  min-width: 0;
  padding: var(--space-3) var(--space-1);
  border-right: 1px solid var(--border-color);
  text-align: center;
}

.metric-item:last-child {
  border-right: 0;
}

.metric-number {
  color: var(--text-color);
  font-size: var(--font-size-xl);
  font-weight: 800;
}

.metric-label,
.row-value,
.section-count,
.activity-date {
  color: var(--muted-color);
  font-size: var(--font-size-xs);
}

.metric-label {
  margin-top: var(--space-1);
}

.archive-section {
  margin-top: var(--space-3);
  padding: var(--space-4);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-color);
}

.section-heading,
.activity-meta,
.footprint-row,
.footprint-copy {
  display: flex;
  align-items: center;
}

.section-heading,
.activity-meta,
.footprint-row {
  justify-content: space-between;
  gap: var(--space-2);
}

.section-title {
  margin-top: var(--space-1);
  color: var(--text-color);
  font-size: var(--font-size-lg);
  font-weight: 800;
}

.section-count {
  flex: 0 0 auto;
}

.inline-empty {
  margin-top: var(--space-3);
  padding: var(--space-4) var(--space-3);
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
  color: var(--muted-color);
  font-size: var(--font-size-sm);
  line-height: 1.65;
  text-align: center;
}

.footprint-row {
  padding: var(--space-3) 0;
  border-bottom: 1px solid var(--border-color);
}

.section-heading + .footprint-row {
  margin-top: var(--space-2);
}

.footprint-row:last-child {
  padding-bottom: 0;
  border-bottom: 0;
}

.footprint-copy {
  min-width: 0;
  gap: var(--space-2);
  color: var(--text-color);
  font-weight: 700;
}

.footprint-mark {
  width: 12rpx;
  height: 12rpx;
  flex: 0 0 auto;
  border-radius: 50%;
  background: var(--accent-color);
}

.activity-row {
  display: flex;
  align-items: flex-start;
  gap: var(--space-3);
  padding: var(--space-3) 0;
  border-bottom: 1px solid var(--border-color);
}

.section-heading + .activity-row {
  margin-top: var(--space-2);
}

.activity-row:last-child {
  padding-bottom: 0;
  border-bottom: 0;
}

.activity-mark {
  display: flex;
  width: 56rpx;
  height: 56rpx;
  flex: 0 0 auto;
  align-items: center;
  justify-content: center;
  border-radius: 50%;
  background: var(--accent-subtle-color);
  color: var(--accent-color);
  font-size: var(--font-size-xs);
  font-weight: 800;
}

.activity-copy {
  min-width: 0;
  flex: 1;
}

.activity-kind {
  letter-spacing: 0;
}

.activity-date {
  flex: 0 0 auto;
}

.activity-label {
  margin-top: var(--space-1);
  color: var(--text-color);
  line-height: 1.55;
  overflow-wrap: anywhere;
}
</style>
