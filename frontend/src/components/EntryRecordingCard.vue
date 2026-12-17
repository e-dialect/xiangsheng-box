<template>
  <view
    class="recording-card"
    :class="{
      'recording-card--compact': compact,
      'recording-card--linked': detailLink,
      'recording-card--row': circleRow,
      'recording-card--listen': listenFeed,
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
      v-if="listenFeed || (title && (!compact || headword))"
      class="recording-card__headline"
    >
      <view
        v-if="title"
        class="recording-card__title"
        :class="{ 'recording-card__title--word': headword }"
        :role="titleAction ? 'link' : undefined"
        :tabindex="titleAction ? 0 : undefined"
        :title="titleAction"
        :aria-label="titleAction"
        @click.stop="openTitle"
        @keydown.enter.space.stop.prevent="openTitle"
      >
        {{ title }}
      </view>
      <text
        v-if="originalTitle"
        class="recording-card__key"
      >
        投稿写法 · {{ originalTitle }}
      </text>
      <InlinePhonetic
        v-if="listenFeed && publicClip"
        ref="inline"
        :label="(title || typeText) + ' · ' + dialectText"
        :recording-id="recording.id"
        :romanization="wordReading ? '' : clipSpelling"
        :icon-only="wordReading || (!clipSpelling && !clipIpa)"
        :ipa="wordReading ? '' : clipIpa"
        @play="markPlaying"
        @stop="playing = false"
        @error="playbackFailed = true"
      />
      <text
        v-if="listenFeed && publicClip && recording.duration_ms"
        class="recording-card__duration"
      >
        {{ Math.max(1, Math.round(recording.duration_ms / 1000)) }} 秒
      </text>
    </view>
    <view
      v-if="!compact"
      class="recording-card__meta"
    >
      <text class="recording-card__dialect">
        {{ dialectText }}
      </text>
      <text
        v-if="!conciseContext || recording.recording_type !== 'word'"
        class="recording-card__type"
      >
        {{ typeText }}
      </text>
      <view
        v-if="conciseContext && detailLink && !circleRow"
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
        v-if="circleRow && (recording.recorder?.nickname || recording.recorder?.username)"
        class="recording-card__byline"
      >
        {{ creditText }}
      </text>
    </view>

    <view
      v-if="(!listenFeed || wordReading) && (pronunciationText || clipIpa)"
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
      <template v-if="clipIpa">
        <text
          v-if="legacyReading"
          class="recording-card__key"
        >
          实际 IPA
        </text>
        <text>{{ clipIpa }}</text>
      </template>
    </view>
    <text
      v-if="!conciseContext && !legacyReading && hasGloss"
      class="recording-card__gloss-label"
    >
      贡献者原始大意
    </text>
    <view
      v-if="hasGloss"
      class="recording-card__gloss"
      :class="{ 'recording-card__gloss--preview': circleRow && !moreOpen }"
    >
      {{ recording.original_gloss }}
    </view>
    <text
      v-if="readingLabel && (!circleRow || moreOpen)"
      class="recording-card__type"
    >
      {{ readingLabel }}
    </text>

    <RecordingContext
      :recording="recording"
      :expanded="!detailLink"
      :concise="conciseContext || legacyReading"
    />

    <view
      v-if="listenFeed && entry && (!headword || community)"
      class="recording-card__actions listen-links"
      @click.stop
      @keydown.stop
    >
      <view
        v-if="!headword"
        class="listen-link"
        role="button"
        tabindex="0"
        :aria-label="`查看词条 ${title}`"
        @tap="$emit('open-entry', entry.id)"
        @keydown.enter.space.stop.prevent="$emit('open-entry', entry.id)"
      >
        看词条 ›
      </view>
      <template v-if="community">
        <view
          class="listen-link listen-link--attest"
          role="button"
          :tabindex="attested ? -1 : 0"
          :aria-disabled="String(attested)"
          @tap="confirmLocal"
          @keydown.enter.space.stop.prevent="confirmLocal"
        >
          {{ attested ? '已确认' : attestLabel }}
        </view>
        <view
          class="listen-link"
          role="button"
          tabindex="0"
          :aria-label="`录下我这边的说法，${title}`"
          @tap="$emit('continue', entry.id)"
          @keydown.enter.space.stop.prevent="$emit('continue', entry.id)"
        >
          我来录
        </view>
      </template>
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
      v-if="!conciseContext || !detailLink || compact || (circleRow && moreOpen)"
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
      v-if="!listenFeed && entry && community && (!circleRow || moreOpen)"
      class="recording-card__community"
      @click.stop
      @keydown.stop
    >
      <BaseButton
        size="small"
        variant="ghost"
        :disabled="attested"
        :text="attested ? '已确认本地使用' : attestLabel"
        @click="$emit('attest', { entryId: entry.id, dialectId: recording.usage_dialect?.id })"
      />
      <BaseButton
        size="small"
        variant="ghost"
        text="录下我这边的说法"
        @click="$emit('continue', entry.id)"
      />
    </view>
  </view>
</template>

<script>
import voiceGlyph from '@/components/voiceGlyph';
import recordingAudio from '@/services/recordingMedia';
import { goRecordingDetail } from '@/services/navigation';
import InlinePhonetic from '@/components/lexicon/InlinePhonetic.vue';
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
import { readingText } from '@/utils/pronunciationAlignment';
import { alternateSpelling } from '@/services/puxianSpelling';
import { recordingReadingLabel } from '@/services/recordingReadingType';

const TYPE_LABELS = {
  word: '词',
  phrase: '短语',
  example: '例句',
  other: '其他录音',
};

export default {
  name: 'EntryRecordingCard',
  components: {
    AvatarFrame, BaseButton, RecordingContext, InlinePhonetic,
  },
  props: {
    recording: { type: Object, required: true },
    community: { type: Boolean, default: true },
    compact: { type: Boolean, default: false },
    detailLink: { type: Boolean, default: true },
    circleRow: { type: Boolean, default: false },
    listenFeed: Boolean,
    conciseContext: { type: Boolean, default: false },
    attested: { type: Boolean, default: false },
  },
  emits: ['attest', 'continue', 'open-entry', 'open-details'],
  data() {
    return {
      moreOpen: false,
      playing: false,
      loadingAudio: false,
      playbackHandle: null,
      playbackFailed: false,
      playbackRequest: 0,
      privateSource: null,
    };
  },
  computed: {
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
    creditText() {
      const author = this.recording.recorder?.nickname || this.recording.recorder?.username;
      if (!author) return '录音详情';
      return this.recording.speaker_role === 'other' ? `${author} 代录` : `${author} 投稿`;
    },
    title() {
      const link = this.primaryLink;
      const original = readingText(this.recording.original_writing);
      if (this.headword) return readingText(this.entry.display_writing);
      if (original) return original;
      return link && !link.status && !['mention', 'competing'].includes(link.role)
        ? readingText(this.entry?.display_writing || this.entry?.written_form) : '';
    },
    originalTitle() {
      const original = readingText(this.recording.original_writing);
      return original && original !== this.title && !this.legacyReading ? original : '';
    },
    titleAction() {
      if (this.headword) return `查看词条 ${this.title}`;
      return this.detailLink ? `查看录音详情 ${this.title}` : undefined;
    },
    dialectText() {
      const dialect = this.recording.usage_dialect;
      return recordingAccent(dialect, this.recording.pronunciation) || dialectLabel(dialect);
    },
    typeText() {
      return TYPE_LABELS[this.recording.recording_type] || TYPE_LABELS.other;
    },
    hasGloss() {
      return this.recording.original_gloss && this.recording.original_gloss !== this.title;
    },
    readingLabel() {
      const showUnknown = !this.detailLink && !this.legacyReading;
      return recordingReadingLabel(this.recording, { showUnknown });
    },
    legacyReading() { return this.recording.pronunciation?.source === 'legacy_recording'; },
    wordReading() { return this.recording.pronunciation?.source === 'entry'; },
    pronunciationText() {
      if (this.legacyReading || this.clipSpelling || this.clipIpa) return this.clipSpelling;
      return readingText(this.recording.original_pronunciation);
    },
    attestLabel() { return this.listenFeed ? '我们这也这么说' : '我这里也这么说'; },
    publicClip() {
      return this.hasAudio && this.recording.id && this.recording.visibility === true
        && this.recording.status === 'published';
    },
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
      if (!this.hasAudio || (this.listenFeed && !this.publicClip)) return '暂无可播放的录音';
      return this.playbackFailed ? '录音暂时无法播放' : '';
    },
  },
  watch: {
    recording(next, previous) {
      if (next?.id !== previous?.id) this.moreOpen = false;
      this.stopPlayback();
      this.playbackFailed = false;
    },
    audioSource() {
      this.stopPlayback();
      this.playbackFailed = false;
    },
  },
  mounted() {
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
    openDetails() {
      if (!this.detailLink || !this.recording.id) return;
      this.$emit('open-details', this.recording.id);
      goRecordingDetail(this.recording.id);
    },
    markPlaying() {
      this.playing = true;
      this.playbackFailed = false;
    },
    confirmLocal() {
      if (!this.attested && this.community && this.entry) {
        this.$emit('attest', { entryId: this.entry.id, dialectId: this.recording.usage_dialect?.id });
      }
    },
    stopPlayback() {
      this.$refs.inline?.stopPlayback?.();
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
.recording-card--listen .recording-card__meta { justify-content: flex-start; }
.recording-card--listen .recording-card__community { margin-top: var(--space-2); }
.recording-card--listen .recording-card__headline { color: var(--on-immersive-color); }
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
.recording-card--listen {
  padding: 13px 15px 6px;
}
.recording-card--listen .recording-card__headline {
  gap: 10px;
  margin-bottom: 5px;
}
.recording-card--listen .recording-card__title {
  font: 800 calc(var(--font-size-xl) + 8px)/1.25 'Box Rare Han', STSong, SimSun, serif;
}
.recording-card--listen :deep(.phonetic--human) {
  min-height: 38px;
  padding-inline: 13px;
  background: var(--immersive-accent-color);
  border-color: transparent;
  color: var(--immersive-bg-color);
  font-weight: 700;
}
.recording-card--listen :deep(.phonetic__ipa),
.recording-card--listen :deep(.phonetic__wave),
.recording-card--listen :deep(.phonetic__icon) { color: var(--immersive-bg-color); }
.recording-card--listen .recording-card__credit { cursor: pointer; }
.recording-card--listen .recording-card__gloss {
  margin-top: 4px;
  display: -webkit-box;
  -webkit-line-clamp: 3;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.recording-card--listen .listen-links {
  margin-top: 7px;
  border-top: 1px solid var(--immersive-border-color);
  justify-content: space-between;
  column-gap: 10px;
  row-gap: 0;
}
.listen-link {
  display: flex;
  align-items: center;
  min-height: 38px;
  font-size: var(--font-size-sm);
  font-weight: 600;
  cursor: pointer;
  color: var(--on-immersive-color);
}
.listen-link--attest { color: var(--immersive-accent-color); }
.listen-link[aria-disabled=true] { color: var(--on-immersive-muted-color); cursor: default; }
.listen-link:focus-visible, .recording-card__credit:focus-visible {
  outline: 2px solid var(--immersive-accent-color);
}
.recording-card--listen.recording-card--playing {
  box-shadow: inset 3px 0 var(--immersive-accent-color);
}
</style>
