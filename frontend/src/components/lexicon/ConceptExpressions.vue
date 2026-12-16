<template>
  <view class="expression-groups">
    <view
      v-for="(word, index) in words"
      :id="idPrefix + '-word-' + word.key"
      :key="word.key"
      class="expression-writing"
    >
      <BaseButton
        class="expression-writing__toggle"
        block
        variant="ghost"
        shape="rectangle"
        :aria-label="previewLabel(word)"
        @click="openWord(word)"
      >
        <view
          class="expression-writing__line"
          :class="{ 'expression-writing__line--long': word.long }"
        >
          <ReadingHeadword
            v-if="word.primary.planView"
            :writing="word.writing"
            :entry="word.primary.preview"
            :variant="word.primary.pronunciations[0]"
            compact
            hide-source
            in-accent-section
          />
          <view v-else>
            <view
              v-if="word.primary.spelling"
              class="expression-writing__sound"
            >
              {{ word.primary.spelling }}
            </view>
            <view class="expression-writing__text">
              {{ word.writing }}
            </view>
          </view>
          <view class="expression-writing__definition">
            <view class="expression-writing__region">
              {{ word.primary.location }}
              <text
                v-if="word.hasAudio && !inlineListening"
                class="expression-writing__listen"
              >
                可听录音
              </text>
            </view>
            <view
              v-if="showGloss(word.primary.gloss)"
              class="expression-writing__gloss expression-sense__gloss"
            >
              {{ word.primary.gloss }}
            </view>
            <view
              v-if="word.others"
              class="expression-writing__others"
            >
              也见于{{ word.others }}
            </view>
          </view>
          <text
            class="expression-chevron"
            aria-hidden="true"
          />
        </view>
      </BaseButton>
      <view
        v-if="inlineListening && (word.hasAudio || (index === 0 && word.primary.pronunciations[0]))"
        class="expression-writing__audio"
      >
        <AccentRecordings
          v-if="word.hasAudio"
          ref="recordingPlayers"
          compact
          :label="word.primary.location + '，' + word.writing"
          :recordings="word.places[0].recordings"
        />
        <CitySpeechExample
          v-else
          ref="speechPlayers"
          :variant="word.primary.pronunciations[0]"
          :writing="word.writing"
        />
      </view>
    </view>
  </view>
</template>

<script>
import CitySpeechExample from '@/components/CitySpeechExample.vue';
import BaseButton from '@/components/BaseButton.vue';
import { goEntryDetail } from '@/services/navigation';
import { openWrittenForm } from '@/services/lexicon';
import { primaryAccent } from '@/utils/readingPreference';
import AccentRecordings from './AccentRecordings.vue';
import ReadingHeadword from './ReadingHeadword.vue';
import { groupExpressions, groupByWriting } from './conceptExpressionGroups';

export default {
  components: {
    AccentRecordings, BaseButton, CitySpeechExample, ReadingHeadword,
  },
  props: {
    inlineListening: { type: Boolean, default: false },
    expressions: { type: Array, default: () => [] },
    conceptId: { type: [Number, String], default: null },
    conceptLabel: { type: String, default: '' },
    idPrefix: { type: String, default: 'expression' },
    showRecordings: { type: Boolean, default: true },
  },
  computed: {
    groups() { return groupExpressions(this.expressions, primaryAccent()); },
    words() {
      return groupByWriting(this.groups, this.showRecordings, primaryAccent());
    },
  },
  methods: {
    stopPlayback() {
      [this.$refs.recordingPlayers, this.$refs.speechPlayers].flat().forEach((player) => {
        player?.stopPlayback?.();
      });
    },
    showGloss(gloss) {
      return gloss && gloss.trim().replace(/。$/u, '') !== this.conceptLabel.trim();
    },
    previewLabel(word) {
      const { spelling, location, gloss } = word.primary;
      return [word.writing, spelling, location, word.others, gloss, word.hasAudio ? '可听录音' : '',
        '查看词条'].filter(Boolean).join(' · ');
    },
    openWord(word) {
      const { writing, id, pronunciations } = word.primary;
      if (!writing?.trim()) return goEntryDetail(id);
      return openWrittenForm(writing, {
        entry: id,
        reading: pronunciations[0]?.id,
        concept: this.conceptId,
        point: !pronunciations.length ? word.primary.region?.id : undefined,
      });
    },
  },
};
</script>

<style scoped>
.expression-groups, .expression-writing {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  min-width: 0;
}
.expression-writing + .expression-writing {
  border-top: 1px solid var(--border-color);
}
.expression-writing__toggle {
  --td-button-border-width: 0px;
  --td-button-border-radius: var(--radius-md);
  --td-button-primary-outline-border-color: transparent;
  --td-button-primary-outline-active-border-color: transparent;
  min-height: 44px;
  height: auto;
  margin: 0;
  padding: 0;
  background: transparent;
  border: 0;
  box-shadow: none;
  color: var(--text-color);
  white-space: normal;
  overflow-wrap: anywhere;
}
.expression-writing__toggle :deep(.t-button__content) {
  width: 100%;
  min-width: 0;
}
.expression-writing__line {
  display: grid;
  grid-template-columns: minmax(96px, 38%) minmax(0, 1fr) 12px;
  gap: 8px;
  align-items: center;
  width: 100%;
  box-sizing: border-box;
  padding: 13px 8px 13px 6px;
  color: var(--text-color);
  line-height: 1.45;
  text-align: left;
}
.expression-writing__line--long {
  grid-template-columns: minmax(0, 1fr) 12px;
}
.expression-writing__line--long .expression-writing__definition {
  grid-column: 1;
}
.expression-writing__line--long .expression-chevron {
  grid-area: 1 / 2 / 3;
}
.expression-writing__line :deep(.headword__pairs) {
  gap: 6px 10px;
}
.expression-writing__text {
  font-size: 25px;
  font-family: 'Box Rare Han', 'Songti SC', STSong, SimSun, serif;
}
.expression-writing__sound,
.expression-writing__region {
  font-size: 14px;
  color: var(--accent-color);
  font-weight: 650;
}
.expression-writing__region {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 4px 8px;
}
.expression-writing__listen,
.expression-writing__others {
  font-size: 12px;
  font-weight: 400;
  color: var(--text-secondary-color);
}
.expression-writing__others {
  margin-top: 4px;
}
.expression-writing__gloss {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  margin-top: 4px;
  font-size: 16px;
  font-weight: 500;
}
.expression-chevron {
  width: 7px;
  height: 7px;
  justify-self: end;
  color: var(--text-secondary-color);
  border-inline-end: 1.5px solid currentColor;
  border-block-end: 1.5px solid currentColor;
  transform: rotate(-45deg);
}
@media (min-width: 700px) {
  .expression-writing__line {
    grid-template-columns: minmax(140px, 32%) minmax(0, 1fr) 16px;
    padding: 22px 18px;
  }
  .expression-writing__line--long .expression-writing__definition,
  .expression-writing__line--long .expression-chevron {
    grid-area: auto;
  }
  .expression-writing__line :deep(.headword__writing) { font-size: 32px; }
  .expression-writing__line :deep(.headword__syllable) { font-size: 16px; }

}
@media (max-width: 354px) {
  .expression-writing__line {
    column-gap: 6px;
    padding-inline: 2px 6px;
  }
  .expression-writing__line :deep(.headword__pairs) { gap: 5px 7px; }
}

.expression-writing__toggle:hover {
  background: var(--surface-subtle-color);
}
.expression-writing__audio { justify-self: start; margin-inline-start: 6px; }
.expression-writing__audio :deep(.base-button) { margin: 0 0 10px; }
</style>
