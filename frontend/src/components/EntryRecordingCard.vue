<template>
  <view
    class="recording-card"
    :class="{
      'recording-card--compact': compact,
      'recording-card--linked': detailLink,
      'recording-card--row': circleRow,
      'recording-card--listen': listenFeed,
      'recording-card--spotlight': spotlight,
      'recording-card--playing': listenFeed && playing,
    }"
    @click="openDetails"
  >
    <view
      v-if="!compact && !circleRow"
      class="recording-card__texture"
      aria-hidden="true"
    />
    <view
      v-if="showHeadline"
      class="recording-card__headline"
      :class="{ 'recording-card__headline--share': showPosterAction }"
    >
      <view
        v-if="listenFeed ? (feedTitle || pronunciationText) : title"
        class="recording-card__title"
        :class="{ 'recording-card__title--word': headword && !listenFeed }"
        :role="titleAction ? 'link' : undefined"
        :tabindex="titleAction ? 0 : undefined"
        :title="titleAction"
        :aria-label="titleAction"
        :aria-describedby="readingDescription"
        @click.stop="openTitle"
        @keydown.enter.space.stop.prevent="openTitle"
      >
        <RubyWordBlock
          v-if="listenFeed"
          :id="readingDescription"
          :writing="feedTitle"
          :spelling="pronunciationText"
          :marks="feedMarks"
          :sandhi="feedStratum === 'sandhi'"
          :compact="compact"
          :unaligned="!title"
        />
        <template v-else>
          {{ title }}
        </template>
      </view>
      <view
        v-if="listenFeed && (formattedIpa || feedStratum)"
        class="recording-card__reading"
      >
        <view
          v-if="formattedIpa"
          class="recording-card__ipa"
          role="button"
          tabindex="0"
          :aria-label="'复制音标 ' + formattedIpa"
          :title="formattedIpa"
          @click.stop="copyIpa"
          @keydown.enter.space.stop.prevent="copyIpa"
        >
          {{ formattedIpa }}
        </view>
        <ReadingStratumBadge
          v-if="feedStratum"
          :stratum="feedStratum"
        />
      </view>
      <!-- #ifdef H5 || MP-WEIXIN || MP-XHS -->
      <view
        v-if="showPosterAction"
        class="recording-card__share"
        @click.stop
        @keydown.stop
      >
        <BaseButton
          toolbar
          size="small"
          variant="ghost"
          icon="image"
          aria-label="生成有声卡片"
          title="生成有声卡片"
          @click="openPoster"
        />
      </view>
      <!-- #endif -->
      <text
        v-if="originalTitle"
        class="recording-card__key"
      >
        投稿写法 · {{ originalTitle }}
      </text>
    </view>
    <view
      v-if="listenFeed && hasGloss"
      class="recording-card__gloss"
    >
      {{ recording.original_gloss }}
    </view>
    <view
      v-if="!compact"
      class="recording-card__meta"
    >
      <text class="recording-card__dialect">
        {{ dialectText }}
      </text>
      <text
        v-if="(!listenFeed && !conciseContext) || recording.recording_type !== 'word'"
        class="recording-card__type"
      >
        {{ typeText }}
      </text>
      <view
        v-if="(listenFeed || conciseContext) && detailLink && !circleRow"
        class="recording-card__credit"
        role="button"
        tabindex="0"
        :aria-label="`${creditText}，查看录音详情`"
        @click.stop="openDetails"
        @keydown.enter.space.stop.prevent="openDetails"
      >
        {{ creditText }} ›
      </view>
      <text
        v-if="summarizeRights && (rightsStatement || spotlight)"
        class="recording-card__rights"
        :title="rightsStatement || rightsSummary"
        :aria-label="rightsStatement || rightsSummary"
      >
        {{ rightsSummary }}
      </text>
      <text
        v-if="circleRow && (recording.recorder?.nickname || recording.recorder?.username)"
        class="recording-card__byline"
      >
        {{ creditText }}
      </text>
    </view>

    <view
      v-if="!listenFeed && (pronunciationText || clipIpa)"
      class="recording-card__pronunciation"
    >
      <text
        v-if="wordReading"
        class="recording-card__key"
      >
        词条音
      </text>
      <template v-if="pronunciationText">
        <text
          v-if="legacyReading"
          class="recording-card__key"
        >
          逐字拼音
        </text>
        <text>{{ pronunciationText }}</text>
      </template>
      <text v-if="formattedIpa">
        {{ formattedIpa }}
      </text>
    </view>
    <text
      v-if="!listenFeed && !conciseContext && !legacyReading && hasGloss"
      class="recording-card__gloss-label"
    >
      贡献者原始大意
    </text>
    <view
      v-if="!listenFeed && hasGloss"
      class="recording-card__gloss"
      :class="{ 'recording-card__gloss--preview': circleRow && !moreOpen }"
    >
      {{ recording.original_gloss }}
    </view>
    <view
      v-if="!listenFeed && readingLabel && (!circleRow || moreOpen)"
      class="recording-card__type"
    >
      <ReadingStratumBadge
        v-if="hasReadingMark"
        :stratum="readingLabel"
      />
      <text v-else>
        {{ readingLabel }}
      </text>
    </view>

    <view
      v-if="listenFeed"
      class="recording-card__console"
      :class="{
        'recording-card__console--hidden': !clipAvailable && !playbackMessage,
      }"
      @click.stop
      @keydown.stop
    >
      <view
        v-if="publicClip"
        class="recording-card__transport"
        :class="{ 'recording-card__console--hidden': !clipAvailable }"
      >
        <InlinePhonetic
          ref="inline"
          icon-only
          waveform
          :label="(title || typeText) + ' · ' + dialectText"
          :recording-id="recording.id"
          :start-at="position"
          :shared="spotlight"
          @availability="clipAvailable = $event"
          @play="markPlaying"
          @stop="stopClip"
          @progress="displayProgress"
          @error="clipError"
        />
        <RecordingTimeline
          v-if="clipAvailable"
          :duration="clipDuration"
          :peaks="peaks"
          :position="position"
          :playing="playing"
          @seek="seekClip"
        />
      </view>
      <text
        v-if="playbackMessage"
        class="recording-card__playback-message"
        role="status"
        aria-live="polite"
      >
        {{ playbackMessage }}
      </text>
    </view>
    <RecordingContext
      v-if="!summarizeRights"
      :recording="recording"
      :expanded="!detailLink"
      :concise="(spotlight && !!rightsStatement)
        || (detailLink && (listenFeed || conciseContext || legacyReading))"
    />

    <view
      v-if="listenFeed && entry"
      class="recording-card__actions listen-links"
      @click.stop
      @keydown.stop
    >
      <UsageSignalAction
        :target="signal"
        :surface="spotlight ? 'recording' : 'listen'"
      >
        <view
          v-if="community"
          class="listen-link"
          role="button"
          tabindex="0"
          :aria-label="`录下我这边的说法，${title}`"
          @click.stop="$emit('continue', entry.id)"
          @keydown.enter.space.stop.prevent="$emit('continue', entry.id)"
        >
          我来录
        </view>
        <view
          class="listen-link"
          role="link"
          tabindex="0"
          :aria-label="`查看词条 ${entry.display_writing || title}`"
          @click.stop="$emit('open-entry', entry.id)"
          @keydown.enter.space.stop.prevent="$emit('open-entry', entry.id)"
        >
          看词条 ›
        </view>
      </UsageSignalAction>
    </view>
    <view
      v-else-if="!listenFeed"
      class="recording-card__actions"
      @click.stop
      @keydown.stop
    >
      <BaseButton
        v-if="hasAudio"
        :size="compact || circleRow ? 'small' : 'medium'"
        shape="circle"
        :icon="playbackIcon"
        :aria-label="playbackLabel"
        :title="playbackLabel"
        :aria-busy="loadingAudio ? 'true' : undefined"
        :aria-pressed="String(playing)"
        @click="toggleAudio()"
      />
      <text
        v-if="recording.duration_ms && (!circleRow || moreOpen)"
        class="recording-card__duration"
      >
        {{ Math.round(recording.duration_ms / 1000) }} 秒
      </text>
      <BaseButton
        v-if="entry && !headword && !compact"
        size="small"
        variant="ghost"
        text="看词条"
        @click="$emit('open-entry', entry.id)"
      />
      <BaseButton
        v-if="circleRow"
        size="small"
        variant="ghost"
        :text="moreOpen ? '收起' : '更多'"
        :aria-expanded="moreOpen"
        :aria-label="(moreOpen ? '收起' : '更多') + '：' + title"
        @click="moreOpen = !moreOpen"
      />
    </view>
    <view
      v-if="!listenFeed"
      class="recording-card__playback-status"
      role="status"
      aria-live="polite"
    >
      <text
        v-if="playbackMessage"
        class="recording-card__playback-message"
      >
        {{ playbackMessage }}
      </text>
    </view>

    <view
      v-if="!listenFeed && (!conciseContext || !detailLink || compact || (circleRow && moreOpen))"
      class="recording-card__author"
    >
      <AvatarFrame
        v-if="!circleRow"
        :src="recording.recorder?.avatar || ''"
        :name="recorderName"
        :size="32"
      />
      <text
        v-if="!circleRow"
        class="recording-card__author-name"
      >
        {{ recording.speaker_role === 'other' ? `代录投稿 · ${recorderName}` : recorderName }}
      </text>
      <view
        v-if="detailLink"
        @click.stop
      >
        <BaseButton
          size="small"
          variant="ghost"
          text="录音详情"
          @click="openDetails"
        />
      </view>
    </view>

    <view
      v-if="!listenFeed && entry && (community || signal) && (!circleRow || moreOpen)"
      class="recording-card__community"
      @click.stop
      @keydown.stop
    >
      <UsageSignalAction
        v-if="signal"
        :surface="signalSurface"
        :target="signal"
      />
      <BaseButton
        v-if="!signalSurface && community"
        size="small"
        variant="ghost"
        :disabled="attested"
        :text="attested ? '已确认本地使用' : '我这里也这么说'"
        @click="$emit('attest', { entryId: entry.id, dialectId: recording.usage_dialect?.id })"
      />
      <BaseButton
        v-if="community"
        size="small"
        variant="ghost"
        text="录下我这边的说法"
        @click="$emit('continue', entry.id)"
      />
    </view>
  </view>
</template>

<script>
import UsageSignalAction from '@/components/UsageSignalAction.vue';
import { signalTarget } from '@/services/usageSignals';
import { CAPABILITIES, isCapabilityEnabled } from '@/services/capabilities';
import voiceGlyph from '@/components/voiceGlyph';
import recordingAudio from '@/services/recordingMedia';
import { goRecordingDetail } from '@/services/navigation';
import InlinePhonetic from '@/components/lexicon/InlinePhonetic.vue';
import RubyWordBlock from '@/components/lexicon/RubyWordBlock.vue';
import ReadingStratumBadge from '@/components/lexicon/ReadingStratumBadge.vue';
import RecordingTimeline from '@/components/RecordingTimeline.vue';
import { publicRecordingAvailable } from '@/services/audioPlayer';
import { recordingShareClosed } from '@/services/sharedRecording';
import { requestRecordingPoster } from '@/services/recordingTabs';
// #ifdef MP-WEIXIN || MP-XHS
import { canMakeMiniPoster } from '@/utils/miniRecordingPoster';
// #endif
import { setClipboard } from '@/utils/clipboard';
import { formatDialectLabel } from '@/utils/dialectDisplay';
import { rubyCharacters } from '@/utils/rubyAligner';
import wordRegister from '@/utils/wordRegister';
import { readingStratumOf } from '@/utils/entryPhoneticGrouper';
import { waveformPeaks } from '@/utils/audioPeaks';
import { formatIpa as displayIpa } from '@/utils/phoneticFormat';
import BaseButton from '@/components/BaseButton.vue';
import AvatarFrame from '@/components/AvatarFrame.vue';
import RecordingContext from '@/components/RecordingContext.vue';
import {
  dialectLabel,
  primaryEntryLink,
} from '@/services/entryRecording';
import {
  onExternalStop, playManaged, stopManagedAudio,
} from '@/utils/audio';
import confirmedHeadword, { recordingAccent } from '@/utils/recordingPresentation';
import { mappedDialectLabel } from '@/utils/dialectPublicNames';
import { formatIpa, readingText } from '@/utils/pronunciationAlignment';
import { alternateSpelling } from '@/services/puxianSpelling';
import { RECORDING_READING_TYPES, recordingReadingLabel } from '@/services/recordingReadingType';

const TYPE_LABELS = {
  word: '词',
  phrase: '短语',
  example: '例句',
  other: '其他录音',
};

let readingSequence = 0;

export default {
  name: 'EntryRecordingCard',
  components: {
    UsageSignalAction,
    AvatarFrame,
    BaseButton,
    RecordingContext,
    InlinePhonetic,
    RubyWordBlock,
    RecordingTimeline,
    ReadingStratumBadge,
  },
  props: {
    recording: { type: Object, required: true },
    community: { type: Boolean, default: true },
    spotlight: { type: Boolean, default: false },
    compact: { type: Boolean, default: false },
    detailLink: { type: Boolean, default: true },
    circleRow: { type: Boolean, default: false },
    listenFeed: Boolean,
    signalSurface: { type: String, default: '' },
    signalEntryId: { type: [Number, String], default: null },
    conciseContext: { type: Boolean, default: false },
    attested: { type: Boolean, default: false },
  },
  emits: ['attest', 'continue', 'open-entry', 'open-details', 'share-closed'],
  data() {
    readingSequence += 1;
    return {
      moreOpen: false,
      peaks: [],
      playing: false,
      loadingAudio: false,
      playbackHandle: null,
      playbackFailed: false,
      clipAvailable: null,
      position: 0,
      measuredDuration: 0,
      playbackRequest: 0,
      privateSource: null,
      readingId: `recording-card-reading-${readingSequence}`,
    };
  },
  computed: {
    showHeadline() {
      if (!this.listenFeed) return this.title && (!this.compact || this.headword);
      return this.feedTitle || this.pronunciationText || this.formattedIpa
        || this.feedStratum || this.showPosterAction;
    },
    showPosterAction() {
      // #ifdef MP-WEIXIN || MP-XHS
      if (!canMakeMiniPoster()) return false;
      // #endif
      return this.listenFeed && this.detailLink && !this.recording.is_test
        && publicRecordingAvailable(this.recording, this.recording.id);
    },
    headword() { return confirmedHeadword(this.recording); },
    primaryLink() {
      return this.headword || primaryEntryLink(this.recording);
    },
    entry() {
      return this.primaryLink?.entry || null;
    },
    recorderName() {
      return this.recording.recorder?.nickname
        || this.recording.recorder?.username
        || '乡音贡献者';
    },
    summarizeRights() {
      return this.listenFeed && this.detailLink && !this.compact && this.recording.id
        && this.recording.status === 'published' && this.recording.visibility === true;
    },
    rightsStatement() { return readingText(this.recording.rights_statement); },
    rightsSummary() {
      // Never infer reuse permission from public playback or clip visibility.
      if (!this.rightsStatement) return '授权未注明';
      if (this.rightsStatement === '公开引用需另外征得同意') return '引用须另获同意';
      return this.rightsStatement.length <= 10 ? this.rightsStatement : '用途见详情';
    },
    creditText() {
      const author = this.recording.recorder?.nickname || this.recording.recorder?.username;
      if (!author) return '录音详情';
      if (this.recording.speaker_role === 'other') return `${author} 代录`;
      return this.listenFeed ? author : `${author} 投稿`;
    },
    title() {
      const link = this.primaryLink;
      const original = readingText(this.recording.original_writing);
      if (this.headword) return readingText(this.entry.display_writing);
      if (original) return original;
      return link && !link.status && !['mention', 'competing'].includes(link.role)
        ? readingText(this.entry?.display_writing || this.entry?.written_form) : '';
    },
    feedTitle() { return this.title || readingText(this.recording.original_gloss); },
    feedVariant() {
      if (!this.listenFeed || !this.wordReading || this.recording.recording_type !== 'word') return null;
      const clip = this.recording.pronunciation;
      if (clip.status === 'disputed' || this.boundVariant?.status === 'disputed') return null;
      return { ...this.boundVariant, ...clip };
    },
    feedMarks() {
      if (!this.title || !this.feedVariant) return [];
      return wordRegister(this.title, this.feedVariant, rubyCharacters(this.title))?.marks || [];
    },
    feedStratum() {
      // A whole-word label is not per-character evidence, even for a single glyph.
      if (!this.listenFeed || this.feedMarks.length || this.recording.recording_type !== 'word') return '';
      const kind = readingStratumOf(this.recording) || readingStratumOf(this.feedVariant || {});
      return kind === 'other' ? '' : kind;
    },
    originalTitle() {
      const original = readingText(this.recording.original_writing);
      return original && original !== this.title && !this.legacyReading ? original : '';
    },
    titleAction() {
      if (this.headword) return `查看词条 ${this.title}`;
      return this.detailLink ? `查看录音详情 ${this.title}` : undefined;
    },
    readingDescription() {
      if (!this.listenFeed || !this.titleAction) return undefined;
      return this.pronunciationText || this.feedMarks.length ? this.readingId : undefined;
    },
    dialectText() {
      const dialect = this.recording.usage_dialect;
      const label = mappedDialectLabel(dialect);
      if (label) return label;
      if (this.listenFeed && dialect) return formatDialectLabel(this.recording);
      return recordingAccent(dialect, this.recording.pronunciation) || dialectLabel(dialect);
    },
    typeText() {
      if (this.listenFeed && this.recording.recording_type === 'phrase') return '日常短语';
      return TYPE_LABELS[this.recording.recording_type] || TYPE_LABELS.other;
    },
    hasGloss() {
      const gloss = readingText(this.recording.original_gloss);
      return gloss && gloss !== (this.listenFeed ? this.feedTitle : this.title);
    },
    hasReadingMark() {
      return this.readingLabel && this.readingLabel !== RECORDING_READING_TYPES.unknown;
    },
    readingLabel() {
      const showUnknown = !this.detailLink && !this.legacyReading && !this.spotlight;
      return recordingReadingLabel(this.recording, { showUnknown });
    },
    legacyReading() { return this.recording.pronunciation?.source === 'legacy_recording'; },
    wordReading() { return this.recording.pronunciation?.source === 'entry'; },
    pronunciationText() {
      if (this.legacyReading || this.clipSpelling || this.clipIpa) return this.clipSpelling;
      return readingText(this.recording.original_pronunciation);
    },
    signal() {
      const target = this.signalSurface && signalTarget(this.recording, this.signalEntryId);
      return target && isCapabilityEnabled(CAPABILITIES.USAGE_ATTESTATION) ? target : null;
    },
    publicClip() {
      return /^[1-9]\d*$/u.test(this.recording.id)
        && publicRecordingAvailable(this.recording, this.recording.id);
    },
    clipDuration() {
      const seconds = this.measuredDuration || Number(this.recording.duration_ms) / 1000;
      return Number.isFinite(seconds) && seconds > 0 ? seconds : 0;
    },
    formattedIpa() { return this.listenFeed ? displayIpa(this.clipIpa) : formatIpa(this.clipIpa); },
    // A link to a headword does not specify which of its variants was spoken.
    boundVariant() {
      const { recording, primaryLink } = this;
      const ids = new Set([
        recording.pronunciation?.id,
        recording.pronunciation_id,
        recording.pronunciation_variant_id,
        primaryLink?.pronunciation_id,
        primaryLink?.pronunciation_variant_id,
      ].filter((id) => Number(id) > 0).map(String));
      if (ids.size !== 1) return null;
      return this.entry?.pronunciation_variants?.find(({ id }) => ids.has(String(id))) || null;
    },
    clipSpelling() {
      const clip = this.recording.pronunciation;
      if (this.legacyReading) return readingText(clip.pinyin || clip.base_romanization);
      const writing = this.entry?.display_writing;
      const variant = clip ? {
        ...this.boundVariant,
        ...clip,
        dialect: clip.dialect || this.recording.usage_dialect || this.boundVariant?.dialect,
      } : this.boundVariant;
      const alternative = alternateSpelling(writing, variant);
      return alternative?.text || readingText(clip?.pinyin)
        || readingText(clip?.plan_romanization) || readingText(clip?.base_romanization)
        || readingText(clip?.romanization)
        || readingText(this.boundVariant?.plan_romanization)
        || readingText(this.boundVariant?.surface_romanization)
        || readingText(this.boundVariant?.base_romanization);
    },
    clipIpa() {
      const clip = this.recording.pronunciation;
      return readingText(clip ? clip.ipa : this.boundVariant?.ipa);
    },
    audioSource() {
      return String(this.recording.audio_url || '').trim();
    },
    hasAudio() {
      return Boolean(this.recording.media_id || (this.audioSource && this.audioSource !== 'null'));
    },
    playbackIcon() {
      if (!this.hasAudio) return voiceGlyph('disabled');
      if (this.loadingAudio) return voiceGlyph('loading');
      if (this.playbackFailed) return voiceGlyph('failed');
      return voiceGlyph(this.playing ? 'playing' : 'idle');
    },
    playbackLabel() {
      if (!this.hasAudio) return '暂无录音';
      const action = this.playing ? '停止' : '播放';
      const label = this.loadingAudio ? '取消加载' : action;
      return `${label}真人录音 · ${this.title || this.typeText} · ${this.dialectText}`;
    },
    playbackMessage() {
      if (this.playbackFailed) return '录音暂时无法播放';
      const unavailable = !this.publicClip || this.clipAvailable === false;
      if (!this.hasAudio || (this.listenFeed && unavailable)) {
        return '暂无可播放的录音';
      }
      return '';
    },
  },
  watch: {
    recording(next, previous) {
      if (next?.id !== previous?.id) this.moreOpen = false;
      this.measuredDuration = 0;
      this.stopPlayback();
      this.playbackFailed = false;
    },
    audioSource() {
      this.stopPlayback();
      this.playbackFailed = false;
    },
  },
  mounted() {
    // #ifdef H5
    if (this.spotlight) {
      this.$nextTick(() => {
        const play = this.$el?.querySelector?.('.phonetic__icon');
        if (!play?.isConnected) return;
        play.focus({ preventScroll: true });
        const rect = play.getBoundingClientRect();
        if (rect.top < 0 || rect.bottom > window.innerHeight - 80) {
          play.scrollIntoView({ block: 'center' });
        }
      });
    }
    // #endif
    this.unsubscribeAudio = onExternalStop((handle) => {
      if (handle !== this.playbackHandle) return;
      this.resetPlayback();
    });
  },
  beforeUnmount() {
    this.stopPlayback();
    this.unsubscribeAudio?.();
  },
  methods: {
    openTitle() {
      if (this.headword) this.$emit('open-entry', this.headword.entry.id);
      else this.openDetails();
    },
    openPoster() {
      if (!this.showPosterAction) return;
      requestRecordingPoster(this.recording.id);
      this.openDetails();
    },
    openDetails() {
      if (!this.detailLink || !this.recording.id) return;
      this.$emit('open-details', this.recording.id);
      goRecordingDetail(this.recording.id);
    },
    markPlaying() {
      this.playing = true;
      this.playbackFailed = false;
    },
    copyIpa() { setClipboard(this.clipIpa); },
    stopClip() {
      this.peaks = [];
      this.playing = false;
      this.position = 0;
    },
    seekClip(seconds) {
      // An idle selection is passed as the next audio context's start time.
      if (!this.playing || this.$refs.inline?.seek(seconds)) this.position = seconds;
    },
    displayProgress({ currentTime, duration, waveform_peaks: peaks }) {
      if (!this.playing) return;
      if (peaks && !this.peaks.length) this.peaks = waveformPeaks(peaks);
      if (Number.isFinite(duration) && duration > 0) this.measuredDuration = duration;
      if (Number.isFinite(currentTime)) {
        this.position = Math.min(Math.max(0, currentTime), this.clipDuration);
      }
    },
    clipError(error) {
      this.peaks = [];
      this.playbackFailed = true;
      if (this.spotlight && recordingShareClosed(error)) this.$emit('share-closed');
    },
    stopPlayback() {
      this.$refs.inline?.stopPlayback?.();
      this.stopClip();
      const handle = this.playbackHandle;
      this.resetPlayback();
      if (handle) stopManagedAudio(handle);
    },
    resetPlayback() {
      this.playbackRequest += 1;
      this.privateSource?.release();
      this.privateSource = null;
      this.playing = false;
      this.playbackHandle = null;
      this.loadingAudio = false;
    },
    failPlayback() {
      this.resetPlayback();
      this.playbackFailed = true;
    },
    async toggleAudio() {
      if (this.playing) {
        this.stopPlayback();
        return;
      }
      if (!this.hasAudio) return;
      this.playbackFailed = false;
      this.playbackRequest += 1;
      const request = this.playbackRequest;
      try {
        let source = this.audioSource;
        if (this.recording.media_id) {
          this.playing = true;
          this.loadingAudio = true;
          const requireLogin = !this.recording.visibility;
          const token = requireLogin ? uni.getStorageSync('token') : '';
          const audio = await recordingAudio(this.recording.media_id, { requireLogin });
          if (request !== this.playbackRequest || (requireLogin && token !== uni.getStorageSync('token'))) {
            audio.release();
            if (request === this.playbackRequest) this.resetPlayback();
            return;
          }
          this.loadingAudio = false;
          this.privateSource = audio;
          source = audio.source;
        }
        this.playbackHandle = playManaged(source, {
          onEnded: this.resetPlayback,
          onError: this.failPlayback,
        });
        if (!this.playbackHandle) {
          if (request === this.playbackRequest) this.failPlayback();
          return;
        }
        this.playing = true;
      } catch (error) {
        if (request === this.playbackRequest) this.failPlayback();
      }
    },
  },
};
</script>

<style scoped>
.recording-card.recording-card--compact {
  padding: 0;
  border: 0;
  box-shadow: none;
  background: transparent;
}
.recording-card {
  position: relative;
  isolation: isolate;
  overflow: hidden;
  padding: var(--dress-card-padding, 30rpx);
  border-radius: var(--dress-card-border-radius, var(--radius-lg));
  background: var(--dress-card-background, var(--surface-color));
  border:
    var(--dress-card-border-width, 1rpx)
    solid var(--dress-card-border-color, var(--border-color));
  box-shadow: var(--dress-card-shadow, none);
}

.recording-card--linked { cursor: pointer; }
.recording-card__headline {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  margin-bottom: var(--space-2);
}
.recording-card__headline .recording-card__title { margin: 0; min-width: 0; }
.recording-card__texture {
  position: absolute;
  z-index: -1;
  inset: 0;
  pointer-events: none;
  border-radius: inherit;
  opacity: var(--dress-card-texture-opacity, var(--dress-grain-opacity, 0));
  background-image: var(--dress-card-texture-image, var(--dress-grain-image, none));
  background-size: var(--dress-card-texture-size, var(--dress-grain-size, 46rpx 46rpx));
}

.recording-card__credit {
  margin-left: auto;
  min-width: 0;
  max-width: 60%;
  overflow-wrap: anywhere;
  padding-block: var(--space-1);
  color: var(--on-immersive-muted-color);
  font-size: var(--font-size-xs);
}

.recording-card__author {
  margin-top: var(--space-3);
  flex-wrap: wrap;
  display: flex;
  align-items: center;
  gap: 12rpx;
  color: var(--muted-color);
  font-size: 22rpx;
}

.recording-card__author-name {
  min-width: 0;
  max-width: 60%;
  overflow: hidden;
  font-weight: 700;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.recording-card__duration {
  flex: 0 0 auto;
}

.recording-card__meta,
.recording-card__actions,
.recording-card__community {
  display: flex;
  align-items: center;
  gap: 14rpx;
}

.recording-card__meta {
  margin-top: 0;
  flex-wrap: wrap;
  justify-content: space-between;
  color: var(--muted-color);
  font-size: 22rpx;
}

.recording-card__dialect {
  padding: var(--dress-card-tag-padding, 6rpx 14rpx);
  border:
    var(--dress-card-tag-border-width, 0px)
    solid var(--dress-card-tag-border-color, transparent);
  border-radius: var(--dress-card-tag-border-radius, var(--radius-pill));
  background: var(--dress-card-tag-background, var(--accent-subtle-color));
  color: var(--dress-card-tag-color, var(--accent-color));
}

.recording-card__title {
  margin-top: 18rpx;
  color: var(--text-color);
  font-size: 42rpx;
  font-weight: 800;
  overflow-wrap: anywhere;
}

.recording-card__gloss {
  margin-top: 12rpx;
  color: var(--text-secondary-color);
  font-size: var(--font-size-lg);
  line-height: 1.6;
}

.recording-card__title--word {
  cursor: pointer;
  text-decoration: underline;
  text-decoration-color: var(--border-color);
  text-underline-offset: .17em;
}
.recording-card__title--word:hover { text-decoration-color: currentColor; }
.recording-card__title:focus-visible { outline: 2px solid currentColor; outline-offset: 3px; }
.recording-card__pronunciation {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: 4px 9px;
  margin-top: var(--space-2);
  color: var(--accent-color);
  overflow-wrap: anywhere;
  line-height: 1.5;
}
.recording-card__key {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}
.recording-card--listen .recording-card__key { color: var(--on-immersive-muted-color); }

.recording-card__actions {
  flex-wrap: wrap;
  margin-top: var(--space-3);
}

.recording-card__playback-message {
  display: block;
  margin-top: var(--space-2);
  color: var(--text-color);
  font-size: var(--font-size-sm);
}

.recording-card__community {
  margin-top: 18rpx;
  padding-top: 18rpx;
  border-top: 1rpx solid var(--border-color);
  flex-wrap: wrap;
}
.recording-card__status {
  display: inline-block;
  margin-top: var(--space-2);
  padding: var(--space-1) var(--space-2);
  border-radius: var(--radius-sm);
  background: var(--surface-subtle-color);
  color: var(--text-secondary-color);
  font-size: var(--font-size-xs);
}
.recording-card__duration {
  color: var(--muted-color);
  font-size: var(--font-size-sm);
}
.recording-card__actions :deep(.base-button) {
  min-height: 44px;
}
.recording-card__community :deep(.base-button) {
  white-space: normal;
  height: auto;
  min-height: 88rpx;
}
.recording-card__gloss {
  overflow-wrap: anywhere;
}
.recording-card__gloss-label {
  display: block;
  margin-top: var(--space-2);
  color: var(--muted-color);
  font-size: var(--font-size-xs);
}

.recording-card.recording-card--row {
  padding: var(--space-3) 0;
  border: 0;
  border-bottom: 1px solid var(--border-color);
  border-radius: 0;
  background: transparent;
  box-shadow: none;
}
.recording-card__byline {
  min-width: 0;
  margin-left: auto;
  overflow: hidden;
  white-space: nowrap;
  text-overflow: ellipsis;
  max-width: 48%;
  color: var(--muted-color);
}
.recording-card--row .recording-card__meta,
.recording-card--row .recording-card__actions {
  justify-content: flex-start;
  gap: var(--space-2);
}
.recording-card--row .recording-card__dialect {
  max-width: 100%;
  overflow-wrap: anywhere;
}
.recording-card--row .recording-card__title {
  margin-top: var(--space-1);
  font-size: var(--font-size-xl);
  line-height: 1.3;
}
.recording-card--row .recording-card__gloss {
  margin-top: var(--space-1);
  font-size: var(--font-size-base);
  line-height: 1.45;
}
.recording-card__gloss--preview {
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.recording-card--row .recording-card__actions {
  margin-top: var(--space-2);
}
.recording-card--row :deep(.base-button) {
  margin: 0;
}
.recording-card__share {
  position: absolute;
  inset-inline-end: 4px;
  top: 4px;
  --toolbar-ink: var(--on-immersive-muted-color);
}
.recording-card__share :deep(.base-button--toolbar) {
  width: 44px;
  height: 44px;
  color: var(--toolbar-ink);
}
.recording-card__share :deep(.t-icon) { font-size: 28px; }
.recording-card--listen {
  min-width: 0;
  padding: 10px 14px 1px;
  --ruby-text-color: var(--on-immersive-color);
  --ruby-muted-color: var(--on-immersive-muted-color);
  --ruby-writing-size: clamp(30px, calc(var(--font-size-xl) * 1.75), 36px);
  --ruby-syllable-size: var(--font-size-base);
  --voice-foreground: var(--immersive-bg-color);
  --voice-background: var(--immersive-accent-color);
  --voice-diameter: 36px;
}
.recording-card--listen .recording-card__headline {
  color: var(--on-immersive-color);
  align-items: center;
  gap: 2px 10px;
  margin-bottom: 0;
}
.recording-card__headline--share {
  min-height: 36px;
  padding-inline-end: 40px;
}
.recording-card--listen .recording-card__title {
  max-width: 100%;
  font-size: var(--font-size-base);
  font-weight: 400;
}
.recording-card--listen .recording-card__meta {
  justify-content: flex-start;
  gap: 2px 7px;
  font-size: var(--font-size-xs);
  color: var(--on-immersive-muted-color);
  overflow-wrap: anywhere;
}
.recording-card--listen .recording-card__meta .recording-card__dialect {
  background: var(--surface-subtle-color);
  color: var(--text-secondary-color);
  border-color: var(--border-color);
  padding: 2px 6px;
  font-size: inherit;
}
.recording-card--listen .recording-card__type::before,
.recording-card--listen .recording-card__credit::before,
.recording-card__rights::before {
  content: '·';
  margin-inline-end: 7px;
}
.recording-card--listen .recording-card__credit { cursor: pointer; margin-left: 0; }
.recording-card__rights {
  color: var(--on-immersive-muted-color);
  font-size: var(--font-size-xs);
}
.recording-card__console {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 14px;
  margin-top: 5px;
  padding: 1px 10px;
  border-radius: 12px;
  background: var(--immersive-surface-strong-color, var(--surface-subtle-color));
  cursor: default;
}
.recording-card__transport {
  display: flex;
  align-items: center;
  gap: 12px;
  flex: 1;
  min-width: 0;
}
.recording-card__console--hidden { display: none; }
.recording-card__console .recording-card__playback-message {
  margin: 0;
  color: var(--on-immersive-muted-color);
  font-size: var(--font-size-sm);
}
.recording-card__reading {
  display: flex;
  align-items: center;
  gap: 5px;
  min-width: 0;
  max-width: 100%;
  align-self: center;
}
.recording-card__ipa {
  min-width: 0;
  padding-block: 5px;
  color: var(--on-immersive-muted-color);
  font: var(--font-size-sm)/1.45 var(--font-mono, ui-monospace, monospace);
  white-space: normal;
  overflow-wrap: anywhere;
  cursor: copy;
}
.recording-card__ipa:focus-visible { outline: 2px solid var(--immersive-accent-color); }
.recording-card--listen .recording-card__gloss {
  margin-top: 3px;
  line-height: 1.4;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.recording-card--listen .listen-links {
  margin-top: 4px;
  border-top: 1px solid var(--immersive-border-color);
  justify-content: space-between;
  column-gap: 10px;
  row-gap: 0;
}
.listen-link {
  display: flex;
  align-items: center;
  min-height: 44px;
  min-width: 44px;
  font-size: var(--font-size-sm);
  font-weight: 600;
  cursor: pointer;
  color: var(--on-immersive-color);
}
.listen-link:focus-visible, .recording-card__credit:focus-visible {
  outline: 2px solid var(--immersive-accent-color);
}
.recording-card--listen.recording-card--playing {
  box-shadow: inset 3px 0 var(--immersive-accent-color);
}
.recording-card--spotlight {
  --on-immersive-color: var(--text-color);
  --on-immersive-muted-color: var(--text-secondary-color);
  --immersive-surface-strong-color: var(--accent-subtle-color);
  --immersive-accent-color: var(--accent-color);
  --immersive-bg-color: var(--on-accent-color);
  --immersive-wave-color: var(--border-color);
  --immersive-wave-active-color: var(--accent-color);
  --immersive-border-color: var(--border-color);
  --voice-diameter: 60px;
  border: none;
  border-radius: 0;
  box-shadow: none;
  background: transparent;
  padding: var(--space-2) 0 0;
}
.recording-card--spotlight .recording-card__gloss {
  display: block;
  overflow: visible;
}
.recording-card--spotlight .recording-card__console { flex-wrap: wrap; }
@media (prefers-reduced-motion: no-preference) {
  .recording-card--spotlight:not(.recording-card--playing) :deep(.phonetic__icon) {
    animation: invite-listen 1.5s ease-out 2;
  }
}
@keyframes invite-listen {
  from { box-shadow: 0 0 0 0 var(--accent-color); }
  to { box-shadow: 0 0 0 9px transparent; }
}
</style>
