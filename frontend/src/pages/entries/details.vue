<template>
  <PageShell title="词条详情">
    <BaseLoading
      v-if="loading"
      text="正在读取词条…"
    />
    <UnavailableContent
      v-else-if="errorMessage"
      :title="errorMessage"
      object-type="entry"
      :object-id="id"
      @retry="load"
    />
    <view
      v-else-if="entry"
      class="entry-detail"
    >
      <view
        class="entry-hero"
        data-detail-section="meaning"
      >
        <view class="entry-hero__eyebrow">
          词条释义 · {{ statusLabel(entry.status) }}
        </view>
        <DialectLabel
          :dialect="entry.usage_dialect"
          mode="detail"
        />
        <view class="entry-hero__title">
          {{ entryTitle(entry) }}
        </view>
        <view class="entry-hero__summary">
          <view>{{ entry.summary || '大意待补充' }}</view>
          <BaseButton
            v-if="shareMessage"
            class="entry-hero__share"
            size="small"
            variant="ghost"
            :open-type="shareType"
            :text="shareType || canSystemShare ? '分享词条' : '复制词条链接'"
            @click="shareEntry"
          />
        </view>
      </view>

      <view
        class="detail-section detail-section--recordings"
        data-detail-section="recordings"
      >
        <view class="detail-section__heading">
          <view>
            <view class="detail-section__eyebrow">
              真实乡音
            </view>
            <view class="detail-section__title">
              关联录音
            </view>
            <view class="detail-section__copy">
              同一词条可有多个地区读音和多段录音。
            </view>
          </view>
          <view class="recording-count">
            {{ entry.recording_count }} 段
          </view>
        </view>
        <view
          v-if="entry.needs_audio"
          class="needs-audio"
        >
          还没有录音，但它仍是一条有效词条。你可以补上第一段乡音。
        </view>
        <BaseLoading
          v-if="recordingsLoading && !recordingPage"
          text="正在读取乡音…"
        />
        <EmptyState
          v-else-if="!recordingPage && recordingsError"
          :title="recordingsError"
          action-text="重新读取乡音"
          @action="loadRecordings(1)"
        />
        <EmptyState
          v-else-if="!recordings.length"
          title="还没有可听的录音"
          action-text="补第一段录音"
          @action="continueChain()"
        />
        <view
          v-else
          class="recording-list"
        >
          <EntryRecordingCard
            v-for="recording in recordings"
            ref="recordingCards"
            :key="recording.id"
            :recording="recording"
            :attested="attestedDialects.has(recording.usage_dialect?.id)"
            @attest="attest"
            @continue="continueChain(recording.usage_dialect?.id)"
          />
        </view>
        <view
          v-if="recordingPage && recordingsError"
          class="detail-section__pending"
          role="status"
        >
          {{ recordingsError }}
        </view>
        <BaseButton
          v-if="hasMoreRecordings"
          data-testid="load-more-recordings"
          :text="recordingsError ? '重试加载更多乡音' : '听更多乡音'"
          :loading="recordingsLoading"
          :disabled="recordingsLoading"
          variant="ghost"
          @click="loadMoreRecordings"
        />
      </view>

      <view
        v-if="entry.senses?.length || entry.writings?.length"
        class="detail-section"
      >
        <view
          v-if="entry.senses?.length"
          class="meaning-block"
        >
          <view class="detail-section__label">
            分义与用法
          </view>
          <view
            v-for="sense in entry.senses"
            :key="sense.id"
            class="sense-row"
          >
            <text class="sense-row__number">
              {{ sense.sense_number }}
            </text>
            <view>
              <view class="sense-row__gloss">
                {{ sense.gloss }}
              </view>
              <view
                v-if="sense.usage_note"
                class="sense-row__note"
              >
                {{ sense.usage_note }}
              </view>
              <SenseExamples :examples="Array.isArray(sense.examples) ? sense.examples : []" />
              <SenseConcepts :concepts="Array.isArray(sense.concepts) ? sense.concepts : []" />
            </view>
          </view>
        </view>
        <view
          v-if="entry.writings?.length"
          class="writing-block"
        >
          <view class="detail-section__label">
            收录写法
          </view>
          <view class="chip-list">
            <view
              v-for="writing in entry.writings"
              :key="writing.id"
              class="detail-chip"
            >
              {{ writing.writing.text }} · {{ writingTypeLabel(writing.writing.form_type) }}
            </view>
          </view>
        </view>
      </view>

      <view
        class="detail-section"
        data-detail-section="pronunciation"
      >
        <view class="detail-section__heading">
          <view>
            <view class="detail-section__eyebrow">
              地方读法
            </view>
            <view class="detail-section__title">
              地区与读音
            </view>
          </view>
          <DialectLabel
            :dialect="entry.usage_dialect"
            mode="detail"
          />
        </view>
        <view
          v-if="entry.pronunciation_variants?.length"
          class="pronunciation-list"
        >
          <view
            v-for="variant in entry.pronunciation_variants"
            :key="variant.id"
            class="pronunciation-row"
          >
            <view class="pronunciation-row__dialect">
              <DialectLabel
                :dialect="variant.dialect"
                mode="detail"
              />
            </view>
            <PronunciationForms :variant="variant" />
            <BaseButton
              v-if="pinyinToolEnabled && variant.dialect?.qualified_code"
              size="small"
              variant="ghost"
              text="查看拼音方案"
              @click="openPinyinGuide(variant.dialect.qualified_code)"
            />
          </view>
        </view>
        <view
          v-else
          class="detail-section__pending"
        >
          这个地区的读音还没整理出来，可以先听上面的乡音。
        </view>
      </view>

      <view
        class="detail-section detail-section--evidence"
        data-detail-section="evidence"
      >
        <view class="evidence-heading">
          <view>
            <view class="detail-section__eyebrow">
              资料可信度
            </view>
            <view class="detail-section__title">
              整理状态与证据
            </view>
          </view>
          <view class="status-badge">
            {{ statusLabel(entry.status) }}
          </view>
        </view>
        <view
          v-if="entry.identity_note"
          class="entry-identity"
        >
          <text class="entry-identity__label">
            辨识说明
          </text>
          <text>
            {{ entry.identity_note }}
          </text>
        </view>
        <view class="evidence-metrics">
          <view class="evidence-metric">
            <text class="evidence-metric__value">
              {{ entry.recording_count }}
            </text>
            <text>
              录音
            </text>
          </view>
          <view class="evidence-metric">
            <text class="evidence-metric__value">
              {{ entry.attestation_count }}
            </text>
            <text>
              地区确认
            </text>
          </view>
          <view class="evidence-metric">
            <text class="evidence-metric__value">
              {{ entry.evidence_count }}
            </text>
            <text>
              文字证据
            </text>
          </view>
        </view>
        <view class="evidence-note">
          状态表示目前的整理进度；新录音和地区确认会继续补充这个词条。
        </view>
        <BaseButton
          variant="ghost"
          :text="`来源与依据（${entry.evidence_count || 0}）· 整理记录`"
          @click="openReview"
        />
      </view>

      <DiscussionThread
        :key="entry.id"
        :page-active="discussionActive"
        target-type="entry"
        :target-id="entry.id"
        :anchor-comment-id="anchorCommentId"
        :anchor-root-id="anchorRootId"
      />
      <view
        class="detail-actions"
        data-detail-section="actions"
      >
        <view>
          <view class="detail-section__eyebrow">
            参与共建
          </view>
          <view class="detail-section__title">
            把你听到的说法补进来
          </view>
          <view class="detail-section__copy">
            收藏方便以后再找，也可以录下你所在地区的读法。
          </view>
        </view>
        <view class="detail-actions__buttons">
          <CollectionPicker :entry-id="entry.id" />
          <BaseButton
            block
            text="录下我这边的说法"
            @click="continueChain()"
          />
          <BaseButton
            block
            :variant="entry.is_bookmarked ? 'primary' : 'ghost'"
            :disabled="bookmarkBusy"
            :text="bookmarkRetry ? '重试收藏' : (entry.is_bookmarked ? '已收藏' : '收藏词条')"
            :loading="bookmarkBusy"
            @click="toggleBookmark"
          />
        </view>
      </view>
    </view>
  </PageShell>
</template>

<script>
import { publishEntryBookmarkChange, subscribeEntryBookmarks } from '@/services/entryBookmarkChanges';
import entryStatusLabel from '@/utils/entryStatusLabel';
import { productProfile } from '@/services/productProfile';
import { observeSharedOpen } from '@/services/shareObservation';
import PronunciationForms from '@/components/PronunciationForms.vue';
import SenseConcepts from '@/components/SenseConcepts.vue';
import SenseExamples from '@/components/SenseExamples.vue';
import DiscussionThread from '@/components/DiscussionThread.vue';
import CollectionPicker from '@/components/CollectionPicker.vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import UnavailableContent from '@/components/UnavailableContent.vue';
import DialectLabel from '@/components/DialectLabel.vue';
import EntryRecordingCard from '@/components/EntryRecordingCard.vue';
import PageShell from '@/components/PageShell.vue';
import { clearResumedTask, peekResumedTask, requireAuth } from '@/services/authGuard';
import { returnFromUnavailable } from '@/services/authJourney';
import {
  createUsageAttestation,
  bookmarkEntry,
  entryTitle,
  getEntry,
  listRecordings,
  pageResults,
  unbookmarkEntry,
} from '@/services/entryRecording';
import { notify, notifySuccess } from '@/services/feedback';
import { goRecord, openPage, ROUTES } from '@/services/navigation';
import { CAPABILITIES, ensureCapability } from '@/services/capabilities';
import { PRODUCT_EVENTS, trackProductEvent } from '@/services/productAnalytics';
import {
  defaultContentShareMessage, entryShareMessage, qqContentShareMessage, syncContentShareMenu,
} from '@/services/contentShare';
import { canUseNativeMiniProgramShare, isQQMiniProgram } from '@/services/platform';
import {
  canUseSystemShare, hasShareTarget, sharePage, WECHAT_SHARE_IMAGE,
} from '@/services/pageShare';

export default {
  components: {
    SenseExamples,
    PronunciationForms,
    SenseConcepts,
    DiscussionThread,
    CollectionPicker,
    BaseButton,
    BaseLoading,
    DialectLabel,
    EmptyState,
    UnavailableContent,
    EntryRecordingCard,
    PageShell,
  },
  data() {
    return {
      id: null,
      anchorCommentId: null,
      anchorRootId: null,
      entry: null,
      recordings: [],
      recordingPage: 0,
      hasMoreRecordings: false,
      recordingsLoading: false,
      discussionActive: false,
      recordingsError: '',
      loadVersion: 0,
      loading: true,
      errorMessage: '',
      attestedDialects: new Set(),
      bookmarkBusy: false,
      bookmarkRetry: false,
    };
  },
  computed: {
    pinyinToolEnabled() {
      return productProfile.enabled_tools.includes('pinyin');
    },
    shareType() {
      return canUseNativeMiniProgramShare() ? 'share' : '';
    },
    canSystemShare: canUseSystemShare,
    shareMessage() {
      if (!hasShareTarget() || this.loading || this.errorMessage) return null;
      return entryShareMessage(this.entry);
    },
  },
  watch: {
    shareMessage(message) {
      syncContentShareMenu(this, Boolean(message));
    },
  },
  onLoad(options = {}) {
    this.id = Number(options.id) || null;
    this.anchorCommentId = Number(options.comment) || null;
    this.anchorRootId = Number(options.root) || this.anchorCommentId;
    this.load();
  },
  onShow() {
    this.discussionActive = true;
    this.unsubscribeBookmarks?.();
    this.unsubscribeBookmarks = subscribeEntryBookmarks(this.bookmarksChanged);
    syncContentShareMenu(this, false);
    // 先完成页面激活，再刷新详情，避免提前卸载 Uni H5 的尺寸监听节点。
    if (this.id && this.entry) this.$nextTick(this.load);
  },
  beforeUnmount() { this.unsubscribeBookmarks?.(); },
  onUnload() {
    this.unsubscribeBookmarks?.();
    this.stopRecordingPlayback();
    this.loadVersion += 1;
  },
  // #ifdef MP-WEIXIN || MP-QQ
  onShareAppMessage() {
    if (isQQMiniProgram()) return qqContentShareMessage(this.shareMessage, 'entry');
    const { title, path } = this.shareMessage || defaultContentShareMessage();
    return { title, path, imageUrl: WECHAT_SHARE_IMAGE };
  },
  // #endif
  // #ifdef MP-WEIXIN
  onShareTimeline() {
    const { title, query = 'id=' } = this.shareMessage || defaultContentShareMessage();
    return { title, query, imageUrl: WECHAT_SHARE_IMAGE };
  },
  // #endif
  onHide() {
    this.discussionActive = false;
    this.unsubscribeBookmarks?.();
    this.stopRecordingPlayback();
  },
  methods: {
    stopRecordingPlayback() {
      [this.$refs.recordingCards].flat().forEach((card) => {
        card?.stopPlayback();
      });
    },
    entryTitle,
    shareEntry() {
      // #ifdef H5 || APP-PLUS
      return sharePage(this.shareMessage, '词条链接已复制');
      // #endif
    },
    openReview() {
      openPage(ROUTES.entryReview, { entry_id: this.id });
    },
    statusLabel: entryStatusLabel,
    writingTypeLabel(type) {
      return {
        orthographic: '汉字正字',
        popular: '俗写',
        loan: '借字',
        phonetic: '拟音',
        romanization: '罗马字',
        uncertain: '待考写法',
      }[type] || '其他写法';
    },
    async load() {
      if (!this.id) {
        this.loading = false;
        this.errorMessage = '缺少词条编号';
        return;
      }
      this.loadVersion += 1;
      const version = this.loadVersion;
      this.loading = true;
      this.errorMessage = '';
      this.recordings = [];
      this.recordingPage = 0;
      this.recordingsLoading = false;
      this.recordingsError = '';
      this.hasMoreRecordings = false;
      const recordings = this.loadRecordings(1);
      try {
        const entry = await getEntry(this.id);
        if (version !== this.loadVersion) return;
        this.entry = entry;
        observeSharedOpen(entryShareMessage(entry)?.path);
        await this.resumeBookmark();
      } catch (error) {
        if (version === this.loadVersion && !returnFromUnavailable(error.statusCode)) {
          this.errorMessage = '词条暂时无法读取';
        }
      } finally {
        if (version === this.loadVersion) this.loading = false;
      }
      await recordings;
    },
    loadMoreRecordings() {
      if (this.loading || !this.hasMoreRecordings) return undefined;
      return this.loadRecordings(this.recordingPage + 1);
    },
    async loadRecordings(page) {
      if (this.recordingsLoading) return;
      const version = this.loadVersion;
      const entryId = this.id;
      this.recordingsLoading = true;
      this.recordingsError = '';
      try {
        const response = await listRecordings({ entry_id: entryId, page, page_size: 50 });
        if (version !== this.loadVersion || entryId !== this.id) return;
        const existing = page === 1 ? [] : this.recordings;
        const seen = new Set(existing.map((item) => item.id));
        const additions = pageResults(response).filter((item) => {
          if (seen.has(item.id)) return false;
          seen.add(item.id);
          return true;
        });
        this.recordings = [...existing, ...additions];
        this.recordingPage = page;
        this.hasMoreRecordings = Boolean(response?.next);
      } catch (error) {
        if (version === this.loadVersion && entryId === this.id) {
          this.recordingsError = page === 1
            ? '乡音暂时无法读取'
            : '更多乡音暂时没加载出来，已显示的录音仍可播放。请重试。';
        }
      } finally {
        if (version === this.loadVersion && entryId === this.id) this.recordingsLoading = false;
      }
    },
    continueChain(dialectId) {
      if (!requireAuth('record_recording', {
        page: 'entry_detail', entryId: this.id, ...(dialectId ? { dialectId } : {}),
      })) return;
      goRecord({ entry_id: this.id, ...(dialectId ? { dialect_id: dialectId } : {}) });
    },
    async resumeBookmark() {
      const task = peekResumedTask();
      if (task?.action !== 'bookmark_entry' || String(task.context.entryId) !== String(this.id)) return;
      if (this.bookmarkBusy || this.bookmarkRetry) return;
      if (this.entry.is_bookmarked) {
        clearResumedTask();
        return;
      }
      const { id } = this;
      const userId = uni.getStorageSync('id');
      const stillCurrent = () => this.id === id && uni.getStorageSync('id') === userId
        && task.createdAt === peekResumedTask()?.createdAt;
      this.bookmarkBusy = true;
      try {
        const result = await bookmarkEntry(id);
        if (!stillCurrent()) return;
        this.entry.is_bookmarked = result.bookmarked;
        clearResumedTask();
        publishEntryBookmarkChange(id, this);
        notifySuccess({ title: '已收藏词条' });
      } catch (error) {
        if (!stillCurrent() || returnFromUnavailable(error.statusCode)) return;
        this.bookmarkRetry = true;
      } finally {
        this.bookmarkBusy = false;
      }
    },
    bookmarksChanged(id, source) {
      if (this.id === id && (source !== this || this.loading)) this.load();
    },
    async toggleBookmark() {
      if (this.bookmarkBusy || !this.entry) return;
      if (!requireAuth('bookmark_entry', { page: 'entry_detail', entryId: this.id })) return;
      if (this.bookmarkRetry) {
        this.bookmarkRetry = false;
        await this.resumeBookmark();
        return;
      }
      const { id, entry } = this;
      const action = entry.is_bookmarked ? unbookmarkEntry : bookmarkEntry;
      this.bookmarkBusy = true;
      try {
        const result = await action(id);
        const current = this.id === id && this.entry === entry;
        if (current) this.entry.is_bookmarked = result.bookmarked;
        publishEntryBookmarkChange(id, current ? this : null);
        notifySuccess({ title: result.bookmarked ? '已收藏词条' : '已取消收藏' });
      } catch (error) {
        notify({ title: error?.message || '收藏状态更新失败，请重试' });
      } finally {
        this.bookmarkBusy = false;
      }
    },
    openPinyinGuide(dialect) {
      openPage(ROUTES.localTools, { dialect, tool: 'pinyin' });
    },
    async attest({ dialectId }) {
      if (!dialectId) return;
      if (!requireAuth('attest_usage', { page: 'entry_detail', entryId: this.id })) return;
      if (!ensureCapability(CAPABILITIES.USAGE_ATTESTATION, 'entry_detail')) return;
      try {
        await createUsageAttestation(this.id, dialectId);
        this.attestedDialects = new Set([...this.attestedDialects, dialectId]);
        this.entry.attestation_count = Number(this.entry.attestation_count || 0) + 1;
        notifySuccess({ title: '已记下你这里也这么说' });
        trackProductEvent(PRODUCT_EVENTS.EVIDENCE_SUBMIT, {
          surface: 'entry_detail',
          result: 'success',
        });
      } catch (error) {
        trackProductEvent(PRODUCT_EVENTS.EVIDENCE_SUBMIT, {
          surface: 'entry_detail',
          result: 'error',
        });
        uni.showToast({ title: error.message || '确认失败，请稍后再试', icon: 'none' });
      }
    },
  },
};
</script>

<style scoped>
.entry-detail,
.recording-list {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 24rpx;
}

.entry-detail {
  overflow-wrap: anywhere;
}

/* #ifdef H5 */
.recording-list {
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 250px), 1fr));
}
/* #endif */

.entry-hero,
.detail-section,
.detail-actions {
  padding: 28rpx;
  border-radius: var(--radius-lg);
  background: var(--surface-color);
  border: 1rpx solid var(--border-color);
}

.entry-hero {
  background: var(--accent-subtle-color);
  border-color: transparent;
}

.detail-section__heading,
.evidence-heading {
  display: flex;
  justify-content: space-between;
  gap: 16rpx;
  flex-wrap: wrap;
}

.detail-section__copy,
.sense-row__note,
.sense-row__concepts,
.pronunciation-row__ipa,
.evidence-note {
  color: var(--muted-color);
  font-size: 22rpx;
}

.entry-hero__eyebrow,
.detail-section__eyebrow,
.detail-section__label {
  color: var(--accent-color);
  font-size: 21rpx;
  font-weight: 800;
  letter-spacing: 2rpx;
}

.entry-hero__title {
  margin-top: 12rpx;
  font-family: STSong, SimSun, serif;
  font-size: 54rpx;
  font-weight: 900;
  overflow-wrap: anywhere;
}

.entry-hero__summary {
  margin-top: 14rpx;
  color: var(--text-secondary-color);
  font-size: var(--font-size-lg);
  line-height: 1.65;
}

.entry-hero__share {
  margin-top: 16rpx;
}

.meaning-block,
.writing-block {
  margin-top: 26rpx;
  padding-top: 22rpx;
  border-top: 1rpx solid var(--border-color);
}

.needs-audio {
  margin-top: 20rpx;
  padding: 20rpx;
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
  color: var(--text-secondary-color);
  line-height: 1.6;
}

.detail-section__title {
  margin-top: 6rpx;
  font-family: STSong, SimSun, serif;
  font-size: var(--font-size-lg);
  font-weight: 800;
}

.detail-section__heading {
  align-items: flex-start;
}

.sense-row,
.pronunciation-row {
  display: flex;
  gap: 18rpx;
  margin-top: 20rpx;
  padding-top: 20rpx;
  border-top: 1rpx solid var(--border-color);
}

.sense-row__number {
  flex: 0 0 auto;
  color: var(--accent-color);
  font-weight: 900;
}

.sense-row__gloss {
  font-weight: 700;
}

.sense-row__note {
  margin-top: 8rpx;
  line-height: 1.5;
}

.chip-list {
  display: flex;
  gap: 12rpx;
  flex-wrap: wrap;
  margin-top: 18rpx;
}

.detail-chip {
  padding: 10rpx 16rpx;
  border-radius: var(--radius-pill);
  background: var(--surface-subtle-color);
  color: var(--text-secondary-color);
  font-size: 22rpx;
}

.pronunciation-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 2fr);
}

.detail-section__pending,
.entry-identity,
.evidence-note {
  margin-top: 22rpx;
  padding: 20rpx;
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
  color: var(--text-secondary-color);
  line-height: 1.6;
}

.recording-count,
.status-badge {
  align-self: flex-start;
  padding: 7rpx 14rpx;
  border-radius: var(--radius-pill);
  background: var(--accent-subtle-color);
  color: var(--accent-color);
  font-size: 21rpx;
  font-weight: 800;
}

.recording-list,
.detail-section--recordings :deep(.empty-state) {
  margin-top: 22rpx;
}

.detail-section--recordings :deep(.recording-card) {
  background: var(--surface-subtle-color);
}

.evidence-heading {
  align-items: flex-start;
}

.entry-identity {
  display: grid;
  gap: 8rpx;
}

.entry-identity__label {
  color: var(--accent-color);
  font-size: 22rpx;
  font-weight: 800;
}

.evidence-metrics {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12rpx;
  margin-top: 22rpx;
}

.evidence-metric {
  display: grid;
  justify-items: center;
  gap: 4rpx;
  padding: 18rpx 8rpx;
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
  color: var(--muted-color);
  font-size: 20rpx;
  text-align: center;
}

.evidence-metric__value {
  color: var(--text-color);
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
  font-size: var(--font-size-lg);
  font-weight: 800;
}

.detail-actions {
  display: grid;
  gap: 24rpx;
  border-color: var(--accent-color);
}

.detail-actions__buttons {
  display: grid;
  gap: 14rpx;
}
.sense-row > view,
.pronunciation-row > view,
.entry-hero__summary {
  min-width: 0;
  overflow-wrap: anywhere;
}
</style>
