<template>
  <view
    class="recording-card"
    :class="{ 'recording-card--compact': compact }"
  >
    <view
      v-if="!compact"
      class="recording-card__texture"
      aria-hidden="true"
    />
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
        v-if="conciseContext && detailLink"
        class="recording-card__credit"
        role="button"
        tabindex="0"
        :aria-label="`${creditText}，查看录音详情`"
        @tap="goRecordingDetail(recording.id)"
        @keydown.enter.space.prevent="goRecordingDetail(recording.id)"
      >
        {{ creditText }} ›
      </view>
    </view>

    <view
      v-if="!compact"
      class="recording-card__title"
    >
      {{ title }}
    </view>
    <text
      v-if="!conciseContext"
      class="recording-card__gloss-label"
    >
      贡献者原始大意
    </text>
    <view
      v-if="!conciseContext || recording.original_gloss"
      class="recording-card__gloss"
    >
      {{ recording.original_gloss || '贡献者暂未补充大意' }}
    </view>
    <text
      v-if="readingLabel"
      class="recording-card__type"
    >
      投稿文白读 · {{ readingLabel }}
    </text>

    <RecordingContext
      :recording="recording"
      :expanded="!detailLink"
      :concise="conciseContext"
    />

    <view
      v-if="pronunciationText && !compact"
      class="recording-card__pronunciation"
    >
      {{ pronunciationText }}
    </view>

    <view class="recording-card__actions">
      <BaseButton
        :size="compact ? 'small' : 'medium'"
        :icon="playing ? 'stop-circle' : 'play-circle'"
        :text="playing ? '停止播放' : '听录音'"
        :disabled="!hasAudio"
        @click="toggleAudio()"
      />
      <text
        v-if="recording.duration_ms"
        class="recording-card__duration"
      >
        {{ Math.round(recording.duration_ms / 1000) }} 秒
      </text>
      <BaseButton
        v-if="entry && !compact"
        size="small"
        variant="ghost"
        text="看词条"
        @click="$emit('open-entry', entry.id)"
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
      v-if="!conciseContext || !detailLink || compact"
      class="recording-card__author"
    >
      <AvatarFrame
        :src="recording.recorder?.avatar || ''"
        :name="recorderName"
        :size="32"
      />
      <text class="recording-card__author-name">
        {{ recording.speaker_role === 'other' ? `代录投稿 · ${recorderName}` : recorderName }}
      </text>
      <BaseButton
        v-if="detailLink"
        size="small"
        variant="ghost"
        text="录音详情"
        @click="goRecordingDetail(recording.id)"
      />
    </view>

    <view
      v-if="entry && community"
      class="recording-card__community"
    >
      <BaseButton
        size="small"
        variant="ghost"
        :disabled="attested"
        :text="attested ? '已确认本地使用' : '我这里也这么说'"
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
import recordingAudio from '@/services/recordingMedia';
import { goRecordingDetail } from '@/services/navigation';
import { productProfile } from '@/services/productProfile';
import BaseButton from '@/components/BaseButton.vue';
import AvatarFrame from '@/components/AvatarFrame.vue';
import RecordingContext from '@/components/RecordingContext.vue';
import {
  dialectLabel,
  entryTitle,
  primaryEntryLink,
} from '@/services/entryRecording';
import {
  onExternalStop, playManaged, stopManagedAudio,
} from '@/utils/audio';
import { pronunciationSummary } from '@/utils/pronunciationAlignment';
import { recordingReadingLabel } from '@/services/recordingReadingType';
import { readingLocation } from '@/utils/dialectTree';

const TYPE_LABELS = {
  word: '词',
  phrase: '短语',
  example: '例句',
  other: '其他录音',
};

export default {
  name: 'EntryRecordingCard',
  components: { AvatarFrame, BaseButton, RecordingContext },
  props: {
    recording: { type: Object, required: true },
    community: { type: Boolean, default: true },
    compact: { type: Boolean, default: false },
    detailLink: { type: Boolean, default: true },
    conciseContext: { type: Boolean, default: false },
    attested: { type: Boolean, default: false },
  },
  emits: ['attest', 'continue', 'open-entry'],
  data() {
    return {
      playing: false,
      playbackHandle: null,
      playbackFailed: false,
      playbackRequest: 0,
      privateSource: null,
    };
  },
  computed: {
    primaryLink() {
      return primaryEntryLink(this.recording);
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
      return this.entry ? entryTitle(this.entry) : '待整理乡音';
    },
    dialectText() {
      if (this.conciseContext && productProfile.key === 'pxm') {
        const place = readingLocation(this.recording.usage_dialect);
        if (place) return place;
      }
      return dialectLabel(this.recording.usage_dialect);
    },
    typeText() {
      return TYPE_LABELS[this.recording.recording_type] || TYPE_LABELS.other;
    },
    readingLabel() {
      return recordingReadingLabel(this.recording, { showUnknown: !this.detailLink });
    },
    pronunciationText() {
      const variant = this.entry?.pronunciation_variants?.[0];
      return pronunciationSummary(this.entry?.display_writing, variant, productProfile.key === 'pxm');
    },
    audioSource() {
      return String(this.recording.audio_url || '').trim();
    },
    hasAudio() {
      return Boolean(this.recording.media_id || (this.audioSource && this.audioSource !== 'null'));
    },
    playbackMessage() {
      if (!this.hasAudio) return '这段录音暂无可播放的音频。';
      return this.playbackFailed ? '这段录音暂时播不了，可以再点「听录音」重试。' : '';
    },
  },
  watch: {
    recording() {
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
    goRecordingDetail,
    stopPlayback() {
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
          const requireLogin = !this.recording.visibility;
          const token = requireLogin ? uni.getStorageSync('token') : '';
          const audio = await recordingAudio(this.recording.media_id, { requireLogin });
          if (request !== this.playbackRequest || (requireLogin && token !== uni.getStorageSync('token'))) {
            audio.release();
            return;
          }
          this.privateSource = audio;
          source = audio.source;
        }
        this.playbackHandle = playManaged(source, {
          onEnded: this.resetPlayback,
          onError: this.failPlayback,
        });
        this.playing = Boolean(this.playbackHandle);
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

.recording-card__pronunciation {
  margin-top: 14rpx;
  color: var(--accent-color);
  font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
}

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
</style>
