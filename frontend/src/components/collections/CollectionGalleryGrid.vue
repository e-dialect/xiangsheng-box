<template>
  <view
    class="gallery-grid"
    :class="rootClasses"
  >
    <EmptyState
      v-if="!concepts.length && showEmpty"
      :title="emptyTitle"
    />
    <view
      v-if="concepts.length"
      class="gallery-grid__items"
      role="list"
    >
      <view
        v-for="item in cards"
        :key="item.concept.id"
        class="gallery-card"
        role="listitem"
      >
        <CulturalMediaFigure
          v-if="item.hasMedia"
          class="gallery-card__cover"
          variant="cover"
          :media="item.concept.media"
          @unavailable="markMediaUnavailable(item.mediaKey)"
        />
        <view
          v-else
          class="gallery-card__poster"
          role="button"
          tabindex="0"
          :aria-label="`查看「${item.concept.label}」的各地说法`"
          @click="$emit('open-concept', item.concept)"
          @keydown.enter.space.stop.prevent="$emit('open-concept', item.concept)"
        >
          <view
            class="gallery-card__poster-top"
            aria-hidden="true"
          >
            <view class="gallery-card__poster-badge">
              <TIcon
                :name="visual.icon"
                size="14px"
                :aria-hidden="true"
              />
              <text class="gallery-card__poster-tag">
                {{ posterTag }}
              </text>
            </view>
            <text class="gallery-card__poster-seal">
              风物
            </text>
          </view>
          <text
            class="gallery-card__poster-glyph"
            :class="{ 'gallery-card__poster-glyph--long': item.longPoster }"
            aria-hidden="true"
          >
            {{ item.posterText }}
          </text>
        </view>

        <view class="gallery-card__body">
          <template v-if="item.leadVariant">
            <view class="gallery-card__headword">
              <RubyWordBlock
                class="gallery-card__ruby"
                :writing="item.leadVariant.headword"
                :spelling="formatSpelling(item.leadVariant.pinyin)"
              />
            </view>
            <view
              v-if="item.leadVariant.place_label || item.leadIpa"
              class="gallery-card__phonetics"
            >
              <text
                v-if="item.leadVariant.place_label"
                class="gallery-card__place"
              >
                {{ item.leadVariant.place_label }}
              </text>
              <text
                v-if="item.leadIpa"
                class="gallery-card__ipa"
              >
                {{ item.leadIpa }}
              </text>
            </view>
            <view class="gallery-card__concept">
              <text class="gallery-card__label">
                {{ item.concept.label }}
              </text>
              <text
                v-if="item.concept.definition"
                class="gallery-card__definition"
              >
                {{ item.concept.definition }}
              </text>
            </view>
          </template>
          <view
            v-else
            class="gallery-card__concept gallery-card__concept--lead"
          >
            <text class="gallery-card__headline">
              {{ item.concept.label }}
            </text>
            <text
              v-if="item.concept.definition"
              class="gallery-card__definition"
            >
              {{ item.concept.definition }}
            </text>
          </view>

          <view
            v-if="item.leadRecordingId"
            class="gallery-card__voice-bar"
          >
            <InlinePhonetic
              ref="leadPlayers"
              class="gallery-card__lead-voice"
              shared
              size="md"
              :recording-id="item.leadRecordingId"
              :label="item.leadVoiceLabel"
            >
              <text class="gallery-card__voice-text">
                {{ item.leadVoiceText }}
              </text>
            </InlinePhonetic>
          </view>

          <view
            v-if="item.moreVariants.length"
            class="gallery-card__more"
            role="group"
            aria-label="其余地区读音试听"
          >
            <view
              v-for="(variant, index) in item.moreVariants"
              :key="`${item.concept.id}-${variant.featured_recording_id || index}`"
              class="gallery-card__chip"
            >
              <view class="gallery-card__chip-info">
                <text
                  v-if="variant.place_label"
                  class="gallery-card__chip-place"
                >
                  {{ variant.place_label }}
                </text>
                <text class="gallery-card__chip-word">
                  {{ variant.headword }}
                </text>
                <text
                  v-if="variant.pinyin"
                  class="gallery-card__chip-pinyin"
                >
                  {{ formatSpelling(variant.pinyin) }}
                </text>
              </view>
              <InlinePhonetic
                v-if="isValidRecording(variant.featured_recording_id)"
                ref="morePlayers"
                icon-only
                shared
                size="sm"
                :recording-id="variant.featured_recording_id"
                :label="voiceLabel(variant)"
              />
            </view>
          </view>
        </view>

        <view class="gallery-card__footer">
          <BaseButton
            size="small"
            variant="ghost"
            text="各地说法"
            @click="$emit('open-concept', item.concept)"
          />
          <BaseButton
            size="small"
            variant="primary"
            text="我来录"
            :loading="Boolean(resolvingRecord[item.concept.id])"
            @click="handleRecord(item.concept)"
          />
        </view>
      </view>
    </view>
    <BaseButton
      v-if="hasMore"
      :text="pageFailed ? '重试加载' : '加载更多'"
      :loading="paging"
      variant="ghost"
      block
      @click="$emit('load-more')"
    />
  </view>
</template>

<script>
import TIcon from '@tdesign/uniapp/icon/icon.vue';
import BaseButton from '@/components/BaseButton.vue';
import EmptyState from '@/components/EmptyState.vue';
import CulturalMediaFigure from '@/components/lexicon/CulturalMediaFigure.vue';
import InlinePhonetic from '@/components/lexicon/InlinePhonetic.vue';
import RubyWordBlock from '@/components/lexicon/RubyWordBlock.vue';
import { wordReadings } from '@/components/lexicon/wordPresentation';
import { notify } from '@/services/feedback';
import { listExpressions } from '@/services/lexicon';
import { validRecordingId } from '@/services/sharedRecording';
import { matchesDialect } from '@/utils/dialectTreeAggregation';
import { formatSpelling } from '@/utils/phoneticFormat';
import { primaryAccent } from '@/utils/readingPreference';
import { resolveTopicVisual } from './topicVisuals';

function positiveEntryId(value) {
  const text = String(value ?? '');
  if (!/^[1-9]\d*$/u.test(text)) return null;
  const parsed = Number(text);
  return Number.isSafeInteger(parsed) ? parsed : text;
}

function bracketIpa(value) {
  const symbols = String(value || '')
    .trim()
    .replace(/^\[([\s\S]*)\]$/u, '$1')
    .replace(/^\/+|\/+$/gu, '')
    .trim();
  return symbols ? `[${symbols}]` : '';
}

export default {
  name: 'CollectionGalleryGrid',
  components: {
    BaseButton,
    CulturalMediaFigure,
    EmptyState,
    InlinePhonetic,
    RubyWordBlock,
    TIcon,
  },
  props: {
    concepts: { type: Array, default: () => [] },
    topic: { type: Object, default: null },
    preset: { type: String, default: '' },
    activePrefix: { type: String, default: '' },
    expressions: { type: Object, default: () => ({}) },
    emptyTitle: { type: String, default: '这个集盒暂未收录概念' },
    showEmpty: { type: Boolean, default: true },
    hasMore: { type: Boolean, default: false },
    paging: { type: Boolean, default: false },
    pageFailed: { type: Boolean, default: false },
  },
  emits: ['open-concept', 'record', 'load-more'],
  data() {
    return {
      failedMedia: {},
      loadedExpressions: {},
      resolvingRecord: {},
      generation: 0,
    };
  },
  computed: {
    visual() {
      return resolveTopicVisual({
        slug: this.topic?.slug || '',
        preset: this.preset,
        title: this.topic?.title || '',
        presentation: this.topic?.presentation || null,
      });
    },
    rootClasses() {
      return this.visual.themed && this.visual.tone
        ? ['gallery-grid--themed', `gallery-grid--tone-${this.visual.tone}`]
        : [];
    },
    posterTag() {
      return this.topic?.title || '风物图鉴';
    },
    cards() {
      return this.concepts.map((concept) => {
        const variants = (concept.preview_variants || []).filter((row) => row?.headword);
        const leadVariant = variants[0] || null;
        const moreVariants = variants.slice(1);
        const mediaUrl = concept.media?.url || '';
        const mediaKey = `${concept.id}:${mediaUrl}`;
        const hasMedia = Boolean(mediaUrl && !this.failedMedia[mediaKey]);
        const rawGlyph = leadVariant?.headword || concept.label || '';
        const chars = Array.from(String(rawGlyph).trim());
        const posterText = chars.length > 6 ? `${chars.slice(0, 5).join('')}…` : chars.join('');
        const leadRecordingId = validRecordingId(leadVariant?.featured_recording_id)
          ? leadVariant.featured_recording_id
          : null;
        return {
          concept,
          leadVariant,
          moreVariants,
          mediaKey,
          hasMedia,
          posterText: posterText || '风物',
          longPoster: chars.length > 2,
          leadIpa: bracketIpa(leadVariant?.ipa),
          leadRecordingId,
          leadVoiceLabel: this.voiceLabel(leadVariant, concept.label),
          leadVoiceText: leadVariant?.place_label
            ? `试听${leadVariant.place_label}乡音`
            : '试听代表乡音',
        };
      });
    },
  },
  watch: {
    'topic.id': {
      handler() {
        this.generation += 1;
        this.loadedExpressions = {};
        this.resolvingRecord = {};
      },
    },
  },
  beforeUnmount() {
    this.generation += 1;
    this.stopPlayback();
  },
  methods: {
    formatSpelling,
    isValidRecording: validRecordingId,
    voiceLabel(variant, fallback = '') {
      return [variant?.place_label, variant?.headword || fallback, variant?.pinyin]
        .filter(Boolean)
        .join(' ');
    },
    markMediaUnavailable(mediaKey) {
      this.failedMedia = { ...this.failedMedia, [mediaKey]: true };
    },
    stopPlayback() {
      [this.$refs.leadPlayers, this.$refs.morePlayers]
        .flat()
        .forEach((player) => player?.stopPlayback?.());
    },
    cachedExpressionRows(conceptId) {
      const external = this.expressions?.[conceptId];
      if (external && !external.loading && !external.error && Array.isArray(external.rows)) {
        return external.rows;
      }
      if (Object.prototype.hasOwnProperty.call(this.loadedExpressions, conceptId)) {
        return this.loadedExpressions[conceptId];
      }
      return null;
    },
    resolveEntryId(concept, rows) {
      const eligible = (rows || []).filter((row) => (
        positiveEntryId(row?.entry_id)
        && (!row.status || row.status === 'reviewed')
        && (!row.entry_status || row.entry_status === 'reviewed')
      ));
      if (!eligible.length) return null;
      const leadVariant = (concept.preview_variants || []).find((row) => row?.headword) || null;
      const sounds = wordReadings(eligible, {}, primaryAccent());
      const scoped = this.activePrefix
        ? sounds.filter((sound) => matchesDialect(sound.dialect, this.activePrefix))
        : sounds;
      const pool = scoped.length ? scoped : sounds;
      const byClip = leadVariant?.featured_recording_id
        ? pool.find((sound) => (sound.recordings || []).some(
          (clip) => String(clip.id) === String(leadVariant.featured_recording_id),
        ))
        : null;
      const leadCode = leadVariant?.dialect?.qualified_code;
      const byLead = !byClip && leadVariant?.headword
        ? pool.find((sound) => (
          sound.writing === leadVariant.headword
          && (!leadCode || matchesDialect(sound.dialect, leadCode))
        ))
        : null;
      const chosen = byClip || byLead || pool[0];
      const soundEntry = positiveEntryId(chosen?.originals?.[0]?.id || chosen?.entry?.id);
      if (soundEntry) return soundEntry;
      if (this.activePrefix) {
        const matchedRow = eligible.find((row) => (
          matchesDialect(row.region, this.activePrefix)
          || (row.pronunciations || []).some(
            (pron) => matchesDialect(pron.region || pron.dialect, this.activePrefix),
          )
        ));
        if (matchedRow) return positiveEntryId(matchedRow.entry_id);
      }
      return positiveEntryId(eligible[0].entry_id);
    },
    async handleRecord(concept) {
      if (!concept?.id || this.resolvingRecord[concept.id]) return;
      let rows = this.cachedExpressionRows(concept.id);
      if (!rows) {
        const currentGen = this.generation;
        this.resolvingRecord = { ...this.resolvingRecord, [concept.id]: true };
        try {
          const response = await listExpressions(concept.id, 1);
          if (currentGen !== this.generation) return;
          rows = response?.results || [];
          this.loadedExpressions = { ...this.loadedExpressions, [concept.id]: rows };
        } catch {
          if (currentGen === this.generation) {
            notify({ title: '词条暂时无法读取，请稍后重试' });
          }
          return;
        } finally {
          if (currentGen === this.generation) {
            const nextState = { ...this.resolvingRecord };
            delete nextState[concept.id];
            this.resolvingRecord = nextState;
          }
        }
      }
      const entryId = this.resolveEntryId(concept, rows);
      if (entryId) this.$emit('record', entryId);
      else this.$emit('open-concept', concept);
    },
  },
};
</script>

<style lang="scss" scoped>
$topic-tones: (sky, earth, flora, fauna, kin, food, craft, time);

.gallery-grid {
  --gallery-tone-ink: var(--accent-color);
  --gallery-tone-bg: var(--accent-subtle-color);
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-3);
  min-width: 0;
}

@each $tone in $topic-tones {
  .gallery-grid--tone-#{$tone} {
    --gallery-tone-ink: var(--topic-tone-#{$tone}-ink);
    --gallery-tone-bg: var(--topic-tone-#{$tone}-bg);
  }
}

.gallery-grid__items {
  display: grid;
  grid-template-columns: repeat(auto-fill, minmax(min(100%, 256px), 1fr));
  gap: var(--space-3);
  min-width: 0;
}

.gallery-card {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  min-width: 0;
  padding: var(--space-2);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
  color: var(--text-color);
  box-shadow: var(--bento-card-shadow);
  overflow-wrap: anywhere;
}

.gallery-card__cover {
  --cultural-media-radius: var(--radius-md);
}

.gallery-card__poster {
  position: relative;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  width: 100%;
  aspect-ratio: 4 / 3;
  box-sizing: border-box;
  padding: var(--space-2) var(--space-3);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  background-color: var(--gallery-tone-bg);
  background-image: var(--grain-paper);
  color: var(--gallery-tone-ink);
  cursor: pointer;
  overflow: hidden;
}

.gallery-card__poster:focus-visible {
  outline: 2px solid var(--accent-color);
  outline-offset: 2px;
}

.gallery-card__poster-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-1);
  min-width: 0;
}

.gallery-card__poster-badge {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  min-width: 0;
  padding: 2px 8px;
  border-radius: var(--radius-pill);
  background: var(--surface-color);
  color: var(--gallery-tone-ink);
  font-size: var(--font-size-xs);
  font-weight: 600;
}

.gallery-card__poster-tag {
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}

.gallery-card__poster-seal {
  flex: none;
  padding: 1px 6px;
  border: 1px solid var(--gallery-tone-ink);
  border-radius: var(--radius-sm);
  font: 700 var(--font-size-xs)/1.35 'Box Rare Han', 'Songti SC', STSong, serif;
  letter-spacing: 0.08em;
}

.gallery-card__poster-glyph {
  margin: auto 0;
  text-align: center;
  color: var(--gallery-tone-ink);
  font: 800 clamp(1.75rem, 6vw, 2.35rem)/1.25 'Box Rare Han', 'Songti SC', STSong, serif;
  letter-spacing: 0.06em;
}

.gallery-card__poster-glyph--long {
  font-size: clamp(1.35rem, 4.8vw, 1.75rem);
  letter-spacing: 0.02em;
}

.gallery-card__body {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  min-width: 0;
  padding: var(--space-1) var(--space-1) 0;
}

.gallery-card__headword {
  min-width: 0;
}

.gallery-card__phonetics {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.gallery-card__place {
  display: inline-flex;
  align-items: center;
  padding: 2px 8px;
  border-radius: var(--radius-pill);
  background: var(--gallery-tone-bg);
  color: var(--gallery-tone-ink);
  font-size: var(--font-size-xs);
  font-weight: 600;
  line-height: 1.4;
}

.gallery-card__ipa {
  color: var(--text-secondary-color);
  font-family: var(--font-mono, ui-monospace, monospace);
  font-size: var(--font-size-xs);
  line-height: 1.4;
}

.gallery-card__concept {
  display: grid;
  gap: 2px;
  min-width: 0;
}

.gallery-card__concept--lead {
  padding-block: var(--space-1);
}

.gallery-card__label {
  color: var(--text-color);
  font-size: var(--font-size-base);
  font-weight: 650;
  line-height: 1.45;
}

.gallery-card__headline {
  color: var(--text-color);
  font: 800 var(--font-size-xl)/1.35 'Box Rare Han', 'Songti SC', STSong, serif;
}

.gallery-card__definition {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
  line-height: 1.55;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}

.gallery-card__voice-bar {
  display: flex;
  align-items: center;
  min-width: 0;
  padding: 6px 10px;
  border-radius: var(--radius-md);
  background: var(--gallery-tone-bg);
}

.gallery-card__lead-voice {
  width: 100%;
  justify-content: space-between;
}

.gallery-card__voice-text {
  color: var(--gallery-tone-ink);
  font-size: var(--font-size-sm);
  font-weight: 600;
}

.gallery-card__more {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px;
  min-width: 0;
}

.gallery-card__chip {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  max-width: 100%;
  min-width: 0;
  padding: 3px 4px 3px 8px;
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
}

.gallery-card__chip :deep(.phonetic) {
  --voice-diameter: 32px;
}

.gallery-card__chip-info {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 4px;
  min-width: 0;
}

.gallery-card__chip-place {
  color: var(--text-secondary-color);
  font-size: var(--font-size-xs);
}

.gallery-card__chip-word {
  color: var(--text-color);
  font-size: var(--font-size-sm);
  font-weight: 600;
}

.gallery-card__chip-pinyin {
  color: var(--muted-color);
  font-family: var(--font-mono, ui-monospace, monospace);
  font-size: var(--font-size-xs);
}

.gallery-card__footer {
  margin-top: auto;
  padding-top: var(--space-2);
  border-top: 1px solid var(--border-color);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}

.gallery-card__footer :deep(.base-button) {
  flex: 1 1 auto;
  margin-inline: 0;
}
</style>
