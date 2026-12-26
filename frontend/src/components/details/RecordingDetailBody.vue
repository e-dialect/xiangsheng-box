<template>
  <!-- eslint-disable vue/no-multiple-template-root -->
  <!-- #ifdef MP-WEIXIN || MP-XHS -->
  <canvas
    v-if="canMakePoster"
    id="recording-poster-canvas"
    class="voice-poster__canvas"
    type="2d"
  />
  <!-- #endif -->
  <PageShell
    title="一段乡音"
    :scroll-into-view="poster ? 'recording-voice-poster' : ''"
    @scrolltolower="onReachBottom"
  >
    <BaseLoading
      v-if="loading"
      text="正在读取乡音…"
    />
    <UnavailableContent
      v-else-if="error"
      :title="error"
      object-type="recording"
      :object-id="id"
      @retry="load"
    />
    <view
      v-else-if="recording"
      class="box-stack"
    >
      <RecordingTabs
        v-if="!fromShare"
        :recording="recording"
        :feed="feed"
        @choose="switchRecording"
      />
      <RecordingSubmissionStamp
        v-if="submissionStamp"
        :stamp="submissionStamp"
      />
      <view
        v-if="showGuardianReceipt"
        class="box-panel guardian-receipt"
        role="status"
      >
        <view class="guardian-receipt__title">
          乡音守护回执
        </view>
        <view class="guardian-receipt__copy">
          地区整理员在手机端审核通过后，你将收到站内信通知并解锁可扫码听真声的有声卡片
        </view>
        <BaseButton
          v-if="guardianPrimaryEntry"
          size="small"
          variant="primary"
          text="先去词条生成种草词卡"
          @click="goEntryDetail(guardianPrimaryEntry.id)"
        />
      </view>
      <RecordingCuratorBar
        v-if="canShowCuratorBar"
        :key="`curator-${recording.id}-${sessionUserId}`"
        :recording="recording"
        :disabled="busy"
        @updated="load"
      />
      <view class="box-panel">
        <EntryRecordingCard
          ref="player"
          :detail-link="false"
          :listen-feed="fromShare"
          :spotlight="fromShare"
          :community="fromShare && canRecordForTarget"
          signal-surface="recording"
          :recording="recording"
          @open-entry="goEntryDetail"
          @share-closed="protectShare"
          @continue="recordFor"
        />
        <BaseButton
          v-if="!fromShare && recording.has_recorded_place === true"
          size="small"
          variant="ghost"
          icon="location"
          :loading="placeBusy"
          :aria-expanded="String(!!recordedPlaceLabel)"
          :text="recordedPlaceLabel ? '隐藏录音地点' : '查看录音地点'"
          @click="toggleRecordedPlace"
        />
        <view
          v-if="recordedPlaceLabel || speakerRoleLabel"
          class="box-note"
        >
          <text v-if="recordedPlaceLabel">
            录音地点 · {{ recordedPlaceLabel }}
          </text>
          <text v-if="speakerRoleLabel">
            {{ speakerRoleLabel }}
          </text>
        </view>
        <view
          v-if="!recording.media_id || recording.visibility"
          class="box-actions"
        >
          <BaseButton
            v-if="likeKnown"
            :variant="recording.liked ? 'primary' : 'ghost'"
            :icon="recording.liked ? 'thumb-up-filled' : 'thumb-up'"
            :text="String(recording.like_count || 0)"
            :aria-pressed="String(!!recording.liked)"
            :aria-label="likeLabel"
            :title="likeLabel"
            :disabled="busy"
            @click="toggleLike"
          />
          <BaseButton
            v-if="shareMessage"
            variant="ghost"
            :open-type="shareType"
            icon="share"
            shape="circle"
            :title="shareLabel"
            :aria-label="shareLabel"
            :disabled="posterBusy"
            @click="share"
          />
          <!-- #ifdef H5 || MP-WEIXIN || MP-XHS -->
          <BaseButton
            v-if="canMakePoster"
            variant="ghost"
            icon="image"
            shape="circle"
            title="生成有声卡片"
            aria-label="生成有声卡片"
            :loading="posterBusy"
            @click="makePoster(false)"
          />
          <!-- #endif -->
          <RecordingContributorButton :recording="recording" />
        </view>
        <!-- #ifdef H5 || MP-WEIXIN || MP-XHS -->
        <view
          v-if="poster && canMakePoster"
          id="recording-voice-poster"
          class="voice-poster"
          @keydown.esc.stop="closePoster"
        >
          <!-- #ifdef H5 -->
          <img
            class="voice-poster__image"
            :src="poster"
            alt="有声卡片，扫码听这段乡音"
          >
          <!-- #endif -->
          <!-- #ifdef MP-WEIXIN || MP-XHS -->
          <image
            class="voice-poster__image"
            :src="poster"
            mode="widthFix"
            aria-label="有声卡片，扫码听这段乡音"
          />
          <!-- #endif -->
          <view class="box-actions">
            <BaseButton
              text="保存图片"
              :loading="posterBusy"
              @click="makePoster(true)"
            />
            <BaseButton
              variant="ghost"
              text="收起"
              @click="closePoster"
            />
          </view>
        </view>
        <!-- #endif -->
        <CollectionPicker
          v-if="!recording.media_id || recording.visibility"
          :recording="recording"
        />
        <!-- #ifdef H5 -->
        <DetailAdminLink
          v-if="routeActive && adminViewer && String(recording.id) === String(id)"
          kind="recording"
          :item="recording"
          :route="routeParams"
          :viewer="adminViewer"
        />
        <!-- #endif -->
      </view>
      <view
        v-if="showPrivateLocation"
        class="box-panel"
      >
        <RecordingPrivateLocation
          :key="`${recording.id}-${sessionUserId}`"
          :recording-id="recording.id"
          :owner-id="sessionUserId"
        />
      </view>
      <view
        v-if="showModeration"
        class="box-panel box-stack"
      >
        <text v-if="consentReceipt">
          {{ consentReceipt }}
        </text>
        <RecordingPurposes
          v-if="consentReceipt && recording.purpose_receipt"
          :key="recording.id + '-' + sessionUserId"
          :owner="sessionUserId"
          :editable="recording.status !== 'withdrawn' && !busy"
          :recording-id="recording.id"
          :receipt="recording.purpose_receipt"
          @refresh="load"
        />
        <text v-if="recording.speaker_consent_source">
          投稿时的同意来源 · {{ declarationLabel(recording.speaker_consent_source) }}
          {{ recording.speaker_label ? `（${recording.speaker_label}）` : '' }}
        </text>
        <text v-if="recording.review_reason">
          处理说明 · {{ recording.review_reason }}
        </text>
        <BaseForm
          v-if="recording.can_resubmit"
          ref="revisionForm"
          :data="revision"
          :rules="revisionRules"
        >
          <BaseField
            v-model="revision.original_gloss"
            name="original_gloss"
            :disabled="busy"
            label="修改录音大意"
            type="textarea"
            required
          />
          <RecordingReadingType
            v-if="recording.recording_type === 'word'"
            v-model="revision.reading_type"
            :disabled="busy"
          />
          <view class="resubmit-audio">
            <BaseButton
              v-if="!resubmitCaptureOpen && !replacement"
              variant="ghost"
              :disabled="busy"
              text="麦克风重录或更换音频（可选）"
              @click="openResubmitCapture"
            />
            <template v-else>
              <AudioCapture
                :ref="setResubmitCaptureRef"
                :key="resubmitCaptureKey"
                compact
                :audio="replacement || {}"
                :disabled="busy"
                @change="applyReplacementAudio"
                @clear="onResubmitCaptureClear"
                @error="onReplacementAudioError"
              />
              <text
                v-if="replacement && replacement.path"
                class="resubmit-audio__note"
                role="status"
              >
                已准备新录音 · {{ replacement.name || '刚录好的乡音' }}（提交前可点上方按钮试听）
              </text>
              <view class="box-actions">
                <BaseButton
                  v-if="replacement"
                  size="small"
                  variant="ghost"
                  :disabled="busy || isResubmitCaptureBusy()"
                  text="取消更换录音，仅修改文字"
                  @click="clearReplacementAudio"
                />
                <BaseButton
                  v-else
                  size="small"
                  variant="ghost"
                  :disabled="busy"
                  text="收起录音面板"
                  @click="closeResubmitCapture"
                />
              </view>
            </template>
          </view>
          <BaseField name="speaker_consent_source">
            <RecordingSpeakerDeclaration
              :source="revision.speaker_consent_source"
              :speaker-label="revision.speaker_label"
              :disabled="busy"
              @choose="chooseDeclaration"
              @label="revision.speaker_label = $event"
            />
          </BaseField>
          <BaseButton
            :disabled="
              busy
                || isResubmitCaptureBusy()
                || !revision.original_gloss.trim()
                || !revision.speaker_consent_source
            "
            text="同意并重新提交审核"
            @click="resubmit"
          />
        </BaseForm>
        <BaseButton
          v-if="recording.can_withdraw"
          variant="danger-ghost"
          :disabled="busy"
          text="撤回投稿"
          @click="withdraw"
        />
        <BaseForm
          v-if="recording.can_take_down"
          ref="takedownForm"
          :data="takedown"
          :rules="takedownRules"
        >
          <BaseField
            v-model="takedown.reason"
            name="reason"
            :disabled="busy"
            label="下架理由"
            required
          />
          <BaseButton
            variant="danger-ghost"
            :disabled="busy || takedown.reason.trim().length < 4"
            text="下架并退回"
            @click="takeDown"
          />
        </BaseForm>
      </view>
      <view
        v-if="additionalLinks.length || (canRecordForTarget && !fromShare)"
        class="box-actions"
      >
        <BaseButton
          v-for="link in additionalLinks"
          :key="link.id"
          variant="ghost"
          :text="`${entryTitle(link.entry)} · ${linkLabel(link)}`"
          @click="goEntryDetail(link.entry.id)"
        />
        <BaseButton
          v-if="canRecordForTarget && !fromShare"
          size="small"
          variant="ghost"
          text="录下我这边的说法"
          @click="recordFor(recordingTarget.id)"
        />
      </view>
      <DiscussionThread
        v-if="!recording.media_id || recording.visibility"
        ref="discussion"
        :key="id"
        :page-active="discussionActive"
        :dialect-id="recording.usage_dialect?.id"
        :target-id="id"
        :anchor-comment-id="anchorCommentId"
        :anchor-root-id="anchorRootId"
      />
    </view>
    <UsageSignalPicker ref="usagePicker" />
  </PageShell>
</template>
<script>
import { CAPABILITIES, isCapabilityEnabled } from '@/services/capabilities';
import { publicRecordingAvailable, sharedRecording, validRecordingId } from '@/services/sharedRecording';
// #ifdef H5
import recordingPoster from '@/utils/recordingPoster';
// #endif
// #ifdef MP-WEIXIN || MP-XHS
import { buildMiniPoster, canMakeMiniPoster, saveMiniPoster } from '@/utils/miniRecordingPoster';
// #endif
import { observeSharedOpen } from '@/services/shareObservation';
import AudioCapture from '@/components/AudioCapture.vue';
import DiscussionThread from '@/components/DiscussionThread.vue';
import PageShell from '@/components/PageShell.vue';
import RecordingSpeakerDeclaration from '@/components/RecordingSpeakerDeclaration.vue';
import { declarationLabel } from '@/services/recordingSpeaker';
import BaseField from '@/components/BaseField.vue';
import BaseForm from '@/components/BaseForm.vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import UnavailableContent from '@/components/UnavailableContent.vue';
import UsageSignalPicker, { provideUsagePicker } from '@/components/UsageSignalPicker.vue';
import EntryRecordingCard from '@/components/EntryRecordingCard.vue';
import RecordingReadingType from '@/components/RecordingReadingType.vue';
import confirmedHeadword from '@/utils/recordingPresentation';
import { recordingReadingType } from '@/services/recordingReadingType';
import RecordingContributorButton from '@/components/RecordingContributorButton.vue';
import RecordingPurposes from '@/components/details/RecordingPurposes.vue';
import RecordingPrivateLocation from '@/components/RecordingPrivateLocation.vue';
import CollectionPicker from '@/components/CollectionPicker.vue';
import {
  getRecording, entryTitle, primaryEntryLink,
  withdrawRecording, resubmitRecording, createCurationAction,
} from '@/services/entryRecording';
import {
  likeRecording,
} from '@/services/recordingSocial';
import {
  goEntryDetail, goRecord, goRecordingDetail,
} from '@/services/navigation';
import { returnFromUnavailable } from '@/services/authJourney';
import { requireAuth } from '@/services/authGuard';
import { recordingPlaceLabel } from '@/services/recordingLocation';
import { readAppSession, resolveSessionUserId } from '@/services/session';
import { recordingSubmissionStamp, takeRecordingSubmission } from '@/services/recordingSubmissionFeedback';
import { chooseAudioFile, uploadFile } from '@/services/file';
import { releaseDraftAudioUrl } from '@/services/recordingDraftAudio';
import { confirm, notify } from '@/services/feedback';
import { stopAudio } from '@/utils/audio';
import {
  defaultContentShareMessage, qqContentShareMessage, recordingShareMessage, syncContentShareMenu,
} from '@/services/contentShare';
import { canUseNativeMiniProgramShare, isQQMiniProgram } from '@/services/platform';
import {
  canUseSystemShare, hasShareTarget, sharePage, WECHAT_SHARE_IMAGE,
} from '@/services/pageShare';
import {
  carryRecordingTabs, isCurrentPosterRequest, pendingRecordingPoster, takeRecordingPosterRequest,
  takeRecordingTabs,
} from '@/services/recordingTabs';
import { layoutState } from '@/services/layoutState';
import { membershipSession } from '@/services/circleMembership';
import { detailBody } from './detailLifecycle';
// #ifdef H5
import DetailAdminLink, { detailAdminViewer, watchDetailLogin } from './DetailAdminLink.vue';
// #endif
import RecordingCuratorBar from './RecordingCuratorBar.vue';
import RecordingSubmissionStamp from './RecordingSubmissionStamp.vue';
import RecordingTabs from './RecordingTabs.vue';

function safeReleaseAudioUrl(audio) {
  if (
    audio?.path?.startsWith('blob:')
    && typeof URL !== 'undefined'
    && typeof URL.revokeObjectURL === 'function'
  ) {
    releaseDraftAudioUrl(audio);
  }
}

function activeResubmitCaptureOf(vm) {
  return vm?.resubmitCaptureInstance || vm?.$refs?.resubmitCapture || null;
}

function isResubmitCaptureBusyOn(vm) {
  const capture = activeResubmitCaptureOf(vm);
  return Boolean(
    capture?.starting
    || capture?.recording
    || capture?.selectingFile
    || capture?.nativeBusy,
  );
}

function stopResubmitCaptureOn(vm, { clear = false } = {}) {
  if (!vm) return;
  activeResubmitCaptureOf(vm)?.stopActiveSession?.();
  if (clear) {
    safeReleaseAudioUrl(vm.replacement);
    // eslint-disable-next-line no-param-reassign
    vm.replacement = null;
    // eslint-disable-next-line no-param-reassign
    vm.resubmitCaptureOpen = false;
  }
}

export default {
  name: 'RecordingDetailBody',
  components: {
    // #ifdef H5
    DetailAdminLink,
    // #endif
    AudioCapture,
    RecordingCuratorBar,
    UsageSignalPicker,
    RecordingSubmissionStamp,
    RecordingTabs,
    RecordingSpeakerDeclaration,
    RecordingReadingType,
    BaseField,
    BaseForm,
    DiscussionThread,
    PageShell,
    BaseButton,
    BaseLoading,
    UnavailableContent,
    EntryRecordingCard,
    RecordingContributorButton,
    RecordingPrivateLocation,
    RecordingPurposes,
    CollectionPicker,
  },
  mixins: [
    // #ifdef H5
    watchDetailLogin,
    // #endif
    detailBody,
  ],
  provide: provideUsagePicker,
  inject: { paneTarget: { from: 'detailPane', default: null } },
  data: () => ({
    id: null,
    fromShare: false,
    poster: '',
    posterBusy: false,
    requestedPoster: null,
    likeKnown: true,
    posterVersion: 0,
    feed: [],
    anchorCommentId: null,
    anchorRootId: null,
    discussionActive: false,
    justSubmitted: false,
    recording: null,
    // #ifdef H5
    adminViewer: null,
    // #endif
    recordedPlaceLabel: '',
    placeBusy: false,
    loading: true,
    error: '',
    busy: false,
    revision: {
      original_gloss: '', speaker_consent_source: '', speaker_label: '', reading_type: 'unknown',
    },
    revisionRules: {
      original_gloss: [{ validator: (value) => Boolean(value?.trim()), message: '请填写录音大意' }],
      speaker_consent_source: [{ required: true, message: '请选择发声人及其同意方式' }],
    },
    replacement: null,
    resubmitCaptureOpen: false,
    resubmitCaptureInstance: null,
    takedown: { reason: '' },
    takedownRules: {
      reason: [{ validator: (value) => (value?.trim().length || 0) >= 4, message: '请写下至少 4 个字的下架理由' }],
    },
    sessionToken: '',
    sessionUserId: '',
    loadVersion: 0,

  }),
  computed: {
    incomingPoster() { return pendingRecordingPoster.value; },
    submissionStamp() {
      if (!this.justSubmitted || !this.discussionActive) return null;
      return recordingSubmissionStamp(this.recording, readAppSession().id);
    },
    isOwnDraftRecording() {
      const row = this.recording;
      return Boolean(
        !this.fromShare
        && this.discussionActive
        && row
        && row.status === 'draft'
        && !row.visibility
        && this.sessionUserId
        && row.recorder?.id
        && String(row.recorder.id) === String(this.sessionUserId),
      );
    },
    showGuardianReceipt() {
      return Boolean(
        this.isOwnDraftRecording || (this.submissionStamp && this.recording?.status === 'draft'),
      );
    },
    guardianPrimaryEntry() {
      const link = primaryEntryLink(this.recording || {});
      const entry = link?.entry || this.recording?.primary_entry || null;
      if (!entry?.id || entry.visibility === false || entry.status === 'redirected') return null;
      if (entry.visibility === true || entry.status === 'reviewed') return entry;
      return null;
    },
    canShowCuratorBar() {
      const row = this.recording;
      if (!this.discussionActive || this.fromShare || !this.sessionToken || !this.sessionUserId) {
        return false;
      }
      if (!row || row.visibility || row.status !== 'draft') return false;
      if (typeof row.can_review === 'boolean') return row.can_review;
      const isOwn = row.recorder?.id && String(row.recorder.id) === String(this.sessionUserId);
      return !isOwn || Boolean(row.admin_url);
    },
    showPrivateLocation() {
      return Boolean(!this.fromShare && this.discussionActive && this.sessionUserId
        && this.recording?.recorder?.id
        && String(this.recording.recorder.id) === String(this.sessionUserId));
    },
    speakerRoleLabel() {
      return {
        self: '发声人 · 投稿人本人',
        other: '发声人 · 他人发声，由投稿人代录',
      }[this.recording?.speaker_role] || '';
    },
    consentReceipt() {
      const row = this.recording;
      if (!this.discussionActive || this.fromShare || !row?.recorder?.id
        || String(row.recorder.id) !== String(this.sessionUserId)
        || String(readAppSession().id) !== String(this.sessionUserId)
        || this.sessionToken !== uni.getStorageSync('token')) return '';
      if (row.publication_consent_version === null) return '这条录音没有登记公开展示授权版本。';
      if (row.publication_consent_version !== 'public-display-v1') return '';
      if (row.status === 'withdrawn') {
        return '公开展示授权（第 1 版）已撤回。本站已停止公开播放，已保存的副本无法收回。';
      }
      return '公开展示授权（第 1 版）仅用于审核试听和通过后的公开展示，不含研究、训练、声音合成或商业用途。';
    },
    showModeration() {
      const r = this.recording;
      return !this.fromShare && r && (r.can_withdraw || r.can_resubmit || r.can_take_down
        || r.review_reason || r.speaker_consent_source || this.consentReceipt);
    },
    canMakePoster() {
      // #ifdef MP-WEIXIN || MP-XHS
      if (!canMakeMiniPoster()) return false;
      // #endif
      return Boolean(this.shareMessage && publicRecordingAvailable(this.recording, this.id));
    },
    canRecordForTarget() {
      return Boolean(this.recordingTarget && isCapabilityEnabled(CAPABILITIES.RECORDING));
    },
    recordingTarget() {
      const { recording } = this;
      if (recording?.visibility !== true || recording.status === 'rejected') return null;
      const links = (recording.entry_links || []).filter((link) => link.is_current === true);
      const hasCompetingLink = links.some((link) => (
        (link.role === 'competing' && link.status !== 'rejected')
        || (link.role === 'primary' && ['suggested', 'disputed'].includes(link.status))
      ));
      if (hasCompetingLink) return null;
      const primary = links.filter((link) => link.role === 'primary'
        && link.status === 'accepted' && link.entry?.id && link.entry.status !== 'redirected');
      return primary.length === 1 ? primary[0].entry : null;
    },
    additionalLinks() {
      const headword = confirmedHeadword(this.recording);
      return (this.recording?.entry_links || []).filter((link) => link !== headword
        && link.entry?.id && link.is_current !== false && link.status !== 'rejected');
    },
    shareType() {
      return canUseNativeMiniProgramShare() ? 'share' : '';
    },
    canSystemShare: canUseSystemShare,
    shareLabel() { return this.shareType || this.canSystemShare ? '分享乡音' : '复制乡音链接'; },
    likeLabel() {
      return `${this.recording.liked ? '取消点赞' : '点赞'}，${this.recording.like_count || 0} 人赞`;
    },
    shareMessage() {
      if (!hasShareTarget() || this.loading || this.error
        || String(this.recording?.id) !== String(this.id)) return null;
      return recordingShareMessage(this.recording);
    },
    resubmitCaptureKey() {
      return `resubmit-${this.id || ''}-${this.sessionToken || ''}`;
    },
  },
  watch: {
    id(nextId, prevId) {
      if (String(nextId) !== String(prevId)) stopResubmitCaptureOn(this, { clear: true });
    },
    sessionToken(nextToken, prevToken) {
      if (nextToken !== prevToken) stopResubmitCaptureOn(this, { clear: true });
    },
    sessionUserId(nextUser, prevUser) {
      if (String(nextUser) !== String(prevUser)) stopResubmitCaptureOn(this, { clear: true });
    },
    // Navigation keeps the existing detail instance when the selected card is unchanged.
    incomingPoster(request) {
      if (!this.discussionActive || this.fromShare || !this.paneTarget
        || this.paneTarget.token !== layoutState.detailTarget?.token
        || !isCurrentPosterRequest(request, this.id)) return;
      this.requestedPoster = takeRecordingPosterRequest(this.id);
      if (!this.loading) this.previewRequestedPoster();
    },
    shareMessage(message) {
      syncContentShareMenu(this, Boolean(message));
    },
  },
  methods: {
    loadDetail(options = {}) {
      const nextId = validRecordingId(options.id) ? options.id : '';
      if (String(nextId) !== String(this.id)) stopResubmitCaptureOn(this, { clear: true });
      this.id = nextId;
      this.fromShare = options.share_kind === 'recording';
      const request = takeRecordingPosterRequest(this.id);
      this.requestedPoster = this.fromShare ? null : request;
      this.tabState = takeRecordingTabs(this.id);
      this.anchorCommentId = this.fromShare ? null : Number(options.comment) || null;
      this.anchorRootId = this.fromShare ? null : Number(options.root) || this.anchorCommentId;
    },
    showDetail() {
      this.discussionActive = true;
      this.justSubmitted = takeRecordingSubmission(this.id);
      this.sessionUserId = resolveSessionUserId();
      if (this.tabState?.session !== membershipSession()) {
        this.tabState = takeRecordingTabs(this.id);
      }
      this.feed = this.tabState.feed;
      syncContentShareMenu(this, false);
      this.load();
    },
    hideDetail() {
      this.justSubmitted = false;
      this.discussionActive = false;
      this.loadVersion += 1;
      this.requestedPoster = null;
      this.closePoster();
      this.recordedPlaceLabel = '';
      stopResubmitCaptureOn(this, { clear: true });
      this.$refs?.player?.stopPlayback?.();
      stopAudio();
    },
    disposeDetail() {
      stopResubmitCaptureOn(this, { clear: true });
      stopAudio();
    },
    // #ifdef MP-WEIXIN || MP-QQ || MP-XHS
    shareAppMessage() {
      if (isQQMiniProgram()) return qqContentShareMessage(this.shareMessage, 'recording');
      const { title, path } = this.shareMessage || defaultContentShareMessage();
      return { title, path, imageUrl: WECHAT_SHARE_IMAGE };
    },
    // #endif
    // #ifdef MP-WEIXIN || MP-XHS
    shareTimeline() {
      const { title, query = 'id=' } = this.shareMessage || defaultContentShareMessage();
      return { title, query, imageUrl: WECHAT_SHARE_IMAGE };
    },
    // #endif
    onReachBottom() { this.$refs.discussion?.loadNextPage?.(); },
    declarationLabel,
    entryTitle,
    goEntryDetail,
    switchRecording(id) {
      if (this.busy || this.loading || !this.discussionActive
        || this.tabState?.session !== membershipSession()
        || !Number.isSafeInteger(id) || id <= 0 || id === Number(this.id)) return;
      const editor = this.$refs.discussion;
      if (editor?.sendingTop || editor?.sendingReply) return;
      const draft = editor?.discussionEditor?.(false)?.context;
      if (draft?.body && !draft.parentId && Number(draft.recordingId) === Number(this.id)) {
        this.tabState.drafts.set(Number(this.id), draft);
      } else this.tabState.drafts.delete(Number(this.id));
      stopResubmitCaptureOn(this, { clear: true });
      this.$refs?.player?.stopPlayback?.();
      stopAudio();
      carryRecordingTabs(id, this.tabState);
      goRecordingDetail(id, { replace: true, sibling: true });
    },
    restoreTabDraft() {
      const editor = this.$refs.discussion;
      const draft = this.tabState?.drafts.get(Number(this.id));
      if (draft && this.discussionActive && editor?.canWrite && !editor.form.body
        && Number(this.recording?.id) === Number(draft.recordingId)
        && this.tabState.session === membershipSession()) {
        editor.restoreDiscussion(draft);
        editor.commentFocused = false;
        this.tabState.drafts.delete(Number(this.id));
      }
    },
    recordFor(id) {
      if (!requireAuth('record_recording', { entryId: id })) return;
      goRecord({
        entry_id: id,
      });
    },
    linkLabel(link) {
      return {
        primary: '主要词条',
        mention: '句中词',
        competing: '另一种解释',
      }[link.role] || '关联词条';
    },
    auth() {
      return requireAuth('interact_recording', {
        recordingId: this.id,
      });
    },
    async toggleRecordedPlace() {
      if (this.recordedPlaceLabel) {
        this.recordedPlaceLabel = '';
        return;
      }
      const { recording, loadVersion } = this;
      if (!this.discussionActive || this.placeBusy
        || recording?.has_recorded_place !== true) return;
      const current = () => this.discussionActive && this.loadVersion === loadVersion
        && this.recording === recording && this.sessionToken === uni.getStorageSync('token');
      this.placeBusy = true;
      try {
        const row = await getRecording(recording.id, { include_place: true });
        if (!current()) return;
        const place = row?.recorded_place;
        if (String(row?.id) === String(recording.id)
          && ['province', 'city', 'district', 'town'].includes(place?.level)) {
          this.recordedPlaceLabel = recordingPlaceLabel(place);
        }
        if (!this.recordedPlaceLabel) notify({ title: '暂无可查看的录音地点' });
      } catch {
        if (current()) notify({ title: '暂时无法读取录音地点' });
      } finally {
        if (loadVersion === this.loadVersion) this.placeBusy = false;
      }
    },
    previewRequestedPoster() {
      const request = this.requestedPoster;
      this.requestedPoster = null;
      if (!this.discussionActive || this.fromShare || !this.canMakePoster
        || !isCurrentPosterRequest(request, this.id)) return;
      this.closePoster();
      this.makePoster(false, request);
    },
    closePoster() {
      this.posterVersion += 1;
      this.posterBusy = false;
      this.poster = '';
    },
    // #ifdef H5 || APP-PLUS || MP-WEIXIN || MP-XHS
    async verifiedShare(action) {
      if (this.posterBusy || !this.shareMessage || !this.discussionActive) return;
      const { posterVersion, id, sessionToken } = this;
      const current = () => posterVersion === this.posterVersion && this.discussionActive
        && id === this.id && sessionToken === uni.getStorageSync('token') && this.shareMessage;
      this.posterBusy = true;
      try {
        const row = await sharedRecording(id);
        if (!current()) return;
        if (!row) {
          this.protectShare();
          return;
        }
        await action(row, current);
      } catch (error) {
        if (!current()) return;
        this.poster = '';
        if ([403, 404, 410].includes(error.statusCode)) this.protectShare();
        else notify({ title: '暂时无法分享，请重试' });
      } finally {
        if (posterVersion === this.posterVersion) this.posterBusy = false;
      }
    },
    // #endif
    // #ifdef H5 || MP-WEIXIN || MP-XHS
    makePoster(save, request = null) {
      if (!this.canMakePoster) return;
      this.verifiedShare(async (row, isCurrent) => {
        const current = () => isCurrent() && (!request || isCurrentPosterRequest(request, this.id));
        if (!current()) return;
        // #ifdef MP-WEIXIN || MP-XHS
        const filePath = await buildMiniPoster(row, this);
        if (!current()) return;
        this.poster = filePath;
        if (save) {
          const saved = await saveMiniPoster(filePath);
          if (current()) notify({ title: saved ? '图片已保存' : '未保存，请检查系统相册权限后重试' });
        }
        // #endif
        // #ifdef H5
        const image = recordingPoster(row, this.$el);
        this.poster = image;
        if (save) {
          const link = document.createElement('a');
          link.href = image;
          link.download = '乡音卡.png';
          link.click();
        }
        // #endif
      });
    },
    // #endif
    protectShare() {
      this.closePoster();
      this.$refs.player?.stopPlayback?.();
      this.recording = null;
      this.error = '这段乡音已停止分享或暂时无法收听';
    },
    async load() {
      stopResubmitCaptureOn(this, { clear: true });
      this.closePoster();
      this.recordedPlaceLabel = '';
      this.placeBusy = false;
      const token = uni.getStorageSync('token');
      const version = this.loadVersion + 1;
      // #ifdef H5
      const viewer = detailAdminViewer();
      // #endif
      this.loadVersion = version;
      this.sessionToken = token;
      this.recording = null;
      this.loading = true;
      this.error = '';
      try {
        if (!validRecordingId(this.id)) {
          this.protectShare();
          return;
        }
        const recording = await (this.fromShare ? sharedRecording(this.id) : getRecording(this.id));
        if (version !== this.loadVersion || token !== uni.getStorageSync('token')) return;
        if (!recording || String(recording.id) !== String(this.id)) {
          this.protectShare();
          return;
        }
        this.recording = recording;
        this.likeKnown = !this.fromShare || !token || !this.sessionUserId;
        if (!this.likeKnown) this.loadViewerLike(version, token);
        this.revision = {
          original_gloss: recording.original_gloss || '',
          speaker_consent_source: recording.speaker_consent_source || '',
          speaker_label: recording.speaker_label || '',
          reading_type: recordingReadingType(recording.reading_type),
        };
        // #ifdef H5
        this.adminViewer = recording.admin_url ? viewer : null;
        // #endif
        this.replacement = null;
        this.resubmitCaptureOpen = false;
        this.takedown.reason = '';
        observeSharedOpen(recordingShareMessage(recording)?.path);
      } catch (error) {
        if (version !== this.loadVersion) return;
        this.recording = null;
        if (this.fromShare) this.protectShare();
        else if (!returnFromUnavailable(error.statusCode)) this.error = '录音不存在、未公开或暂时无法读取';
      } finally {
        if (version === this.loadVersion) {
          this.loading = false;
          if (!this.recording) this.requestedPoster = null;
          if (this.recording) {
            this.$nextTick(() => {
              if (version !== this.loadVersion) return;
              this.restoreTabDraft();
              // #ifdef H5 || MP-WEIXIN || MP-XHS
              this.previewRequestedPoster();
              // #endif
            });
          }
        }
      }
    },
    // Restore the viewer's own like only after the public landing succeeds.
    // Never combine owner-only metadata or moderation actions into a shared row.
    async loadViewerLike(version, token) {
      const current = () => this.loadVersion === version && this.recording
        && uni.getStorageSync('token') === token;
      try {
        const viewer = await getRecording(this.id);
        if (!current()) return;
        if (!publicRecordingAvailable(viewer, this.id)) {
          this.protectShare();
          return;
        }
        this.recording.liked = viewer.liked === true;
        this.likeKnown = true;
      } catch (error) {
        if (current() && [403, 404, 410].includes(error.statusCode)) this.protectShare();
      }
    },
    chooseDeclaration(value) {
      this.revision.speaker_consent_source = value;
      if (!value || value === 'self') this.revision.speaker_label = '';
    },
    setResubmitCaptureRef(instance) {
      this.resubmitCaptureInstance = instance || null;
    },
    activeResubmitCapture() {
      return activeResubmitCaptureOf(this);
    },
    isResubmitCaptureBusy() {
      return isResubmitCaptureBusyOn(this);
    },
    stopResubmitCapture(options = {}) {
      stopResubmitCaptureOn(this, options);
    },
    openResubmitCapture() {
      if (this.busy) return;
      this.$refs?.player?.stopPlayback?.();
      stopAudio();
      this.resubmitCaptureOpen = true;
    },
    closeResubmitCapture() {
      if (this.busy) return;
      stopResubmitCaptureOn(this, { clear: true });
    },
    applyReplacementAudio(file) {
      if (!file?.path || this.sessionToken !== uni.getStorageSync('token')) {
        safeReleaseAudioUrl(file);
        return;
      }
      if (this.replacement && this.replacement.path !== file.path) {
        safeReleaseAudioUrl(this.replacement);
      }
      this.replacement = file;
      this.resubmitCaptureOpen = true;
      this.revision.reading_type = 'unknown';
      this.chooseDeclaration('');
    },
    onResubmitCaptureClear() {
      if (this.busy) return;
      safeReleaseAudioUrl(this.replacement);
      this.replacement = null;
      this.revision.reading_type = 'unknown';
      this.chooseDeclaration('');
      this.resubmitCaptureOpen = true;
    },
    clearReplacementAudio() {
      if (this.busy) return;
      stopResubmitCaptureOn(this, { clear: true });
    },
    onReplacementAudioError(error) {
      notify({ title: error?.message || '录音失败，请检查麦克风权限后重试' });
    },
    async chooseReplacement() {
      try {
        const file = await chooseAudioFile();
        if (file) this.applyReplacementAudio(file);
      } catch (error) {
        notify({ title: error.message || '无法选择录音' });
      }
    },
    async changeSubmission(action, formName) {
      const { sessionToken, loadVersion } = this;
      const isCurrent = () => loadVersion === this.loadVersion && sessionToken === uni.getStorageSync('token');
      if (this.busy || !isCurrent()) return;
      this.busy = true;
      try {
        if (formName && (await this.$refs[formName]?.validate()) !== true) return;
        if (!isCurrent()) return;
        await action(isCurrent);
        if (!isCurrent()) return;
        this.$refs.player?.stopPlayback?.();
        await this.load();
      } catch (error) {
        notify({ title: error.message || '处理失败，请重试' });
      } finally {
        this.busy = false;
      }
    },
    withdraw() {
      return this.changeSubmission(async (isCurrent) => {
        if (!await confirm({ title: '撤回这段录音？', content: '撤回后本站的录音链接将停止对外提供收听，已经保存的副本无法收回。', danger: true })) return;
        if (isCurrent()) await withdrawRecording(this.id);
      });
    },
    resubmit() {
      if (isResubmitCaptureBusyOn(this)) {
        notify({ title: '请先完成或停止当前录音后再提交' });
        return Promise.resolve();
      }
      return this.changeSubmission(async (isCurrent) => {
        const payload = {
          original_gloss: this.revision.original_gloss.trim(),
          publication_consent: 'public-display-v1',
          speaker_consent_source: this.revision.speaker_consent_source,
          speaker_label: this.revision.speaker_label,
        };
        if (this.recording.recording_type === 'word'
          && (this.revision.reading_type !== 'unknown' || recordingReadingType(this.recording.reading_type) !== 'unknown')) {
          payload.reading_type = this.revision.reading_type;
        }
        if (this.replacement?.path) {
          activeResubmitCaptureOf(this)?.stopActiveSession?.();
          const uploaded = await uploadFile(this.replacement.path, { formData: { purpose: 'recording' } });
          payload.audio_url = uploaded.url;
        }
        if (isCurrent()) await resubmitRecording(this.id, payload);
      }, 'revisionForm');
    },
    takeDown() {
      return this.changeSubmission(() => createCurationAction({
        target_type: 'recording',
        target_id: this.id,
        action_type: 'review',
        changes: { status: 'rejected', revision: this.recording.updated_at },
        reason: this.takedown.reason.trim(),
      }), 'takedownForm');
    },
    async toggleLike() {
      if (this.busy || !this.auth()) return;
      this.busy = true;
      try {
        Object.assign(this.recording, await likeRecording(this.id, !this.recording.liked));
      } catch (error) {
        notify({
          title: '点赞失败，请重试',
        });
      } finally {
        this.busy = false;
      }
    },
    share() {
      // #ifdef H5 || APP-PLUS
      return this.verifiedShare((row) => sharePage(recordingShareMessage(row), '乡音链接已复制'));
      // #endif
    },
  },
};
</script>
<style src="@/styles/collections.scss" lang="scss"></style>
<style scoped>
.voice-poster {
  display: grid;
  justify-items: center;
  gap: var(--space-3);
  padding: var(--space-3) 0;
}
.voice-poster__canvas {
  position: fixed;
  left: -10px;
  top: -10px;
  width: 1px;
  height: 1px;
  opacity: 0;
  pointer-events: none;
}
.voice-poster__image {
  display: block;
  width: min(100%, 360px, 52vh);
  height: auto;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-color);
}
.guardian-receipt {
  display: grid;
  gap: var(--space-2);
  border: 1px solid var(--accent-color);
  background: linear-gradient(155deg, var(--accent-subtle-color), var(--surface-color) 75%);
}
.guardian-receipt__title {
  color: var(--accent-color);
  font-size: var(--font-size-base);
  font-weight: 800;
}
.guardian-receipt__copy {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
  line-height: 1.65;
}
.resubmit-audio {
  display: grid;
  gap: var(--space-2);
  margin: var(--space-2) 0;
}
.resubmit-audio__note {
  color: var(--text-secondary-color);
  font-size: var(--font-size-xs);
  line-height: 1.5;
}
</style>
