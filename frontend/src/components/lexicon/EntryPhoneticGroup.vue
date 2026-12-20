<template>
  <view
    class="phonetic-group"
    :class="{ 'phonetic-group--compact': compact }"
    role="group"
    :aria-label="sectionLabel"
  >
    <view
      class="phonetic-group__header"
      :class="{ 'phonetic-group__reading--interactive': group.variant && expandable }"
      @click="toggleEvidence"
    >
      <template v-if="group.variant">
        <view
          class="phonetic-group__reading"
          :class="{ 'phonetic-group__reading--interactive': expandable }"
          :role="expandable ? 'button' : undefined"
          :tabindex="expandable ? 0 : undefined"
          :aria-expanded="expandable ? String(detailsOpen) : undefined"
          :aria-label="expandable ? readingAction : undefined"
          :title="expandable ? readingAction : undefined"
          @keydown.enter.space="toggleEvidence"
        >
          <view class="phonetic-group__head">
            <text
              v-if="primary && !alignedPrimary"
              class="phonetic-group__syllable"
            >
              {{ primary.text }}
            </text>
            <view
              v-if="alignedPrimary || marks.length"
              class="phonetic-group__alignment"
            >
              <view
                v-for="(character, index) in group.layout.characters"
                :key="index"
                class="phonetic-group__alignment-pair"
              >
                <text
                  v-if="alignedPrimary"
                  class="phonetic-group__syllable"
                >
                  {{ primary.syllables[index] === '□' ? '—' : primary.syllables[index] }}
                </text>
                <text class="phonetic-group__aligned-writing">
                  {{ character }}
                </text>
                <ReadingStratumBadge
                  v-if="marks[index]"
                  :stratum="marks[index]"
                />
              </view>
            </view>
            <text
              v-else-if="group.writing && (!hideWriting || !primary)"
              class="phonetic-group__writing"
            >
              {{ group.writing }}
            </text>
            <text
              v-if="primaryIpa && !primary"
              class="phonetic-group__meta"
            >
              {{ visibleIpa }}
            </text>
            <text
              v-if="!primary && !primaryIpa && !group.layout?.pending"
              class="phonetic-group__meta"
            >
              标音待补
            </text>
          </view>
          <view
            v-if="expandable"
            aria-hidden="true"
            class="phonetic-group__chevron"
            :class="{ 'phonetic-group__chevron--open': detailsOpen }"
          />
        </view>
        <InlinePhonetic
          v-if="primary || primaryIpa || mainRecording || allowContributePrompt"
          ref="mainPlayer"
          :label="readingLabel"
          :romanization="primary?.text"
          :ipa="visibleIpa"
          :recording-id="mainRecording?.id"
          :tts-payload="ttsPayload"
          :recording-count="connectedIpa ? 0 : playableRecordings.length"
          :allow-contribute-prompt="allowContributePrompt && !connectedIpa"
          :size="compact ? 'sm' : 'md'"
          icon-only
          @request-record="$emit('request-record', group.variant)"
          @error="$emit('error', $event)"
        />
        <ReadingStratumBadge
          v-if="['sandhi', 'loan'].includes(group.stratum)"
          :stratum="group.stratum"
        />
        <text
          v-if="alternative"
          class="phonetic-group__meta"
        >
          {{ alternative.label }}
        </text>
        <text
          v-if="place"
          class="phonetic-group__meta"
        >
          {{ place }}
        </text>
        <text
          v-if="group.variant.status === 'disputed' || group.stratumConflict"
          class="phonetic-group__disputed"
        >
          {{ group.variant.status === 'disputed' ? '读音有分歧' : '读音层次有分歧' }}
        </text>
      </template>
      <text
        v-else
        class="phonetic-group__heading"
      >
        {{ compact ? '词义' : '词义（未注明对应读音）' }}
      </text>
    </view>
    <view
      v-if="connectedIpa"
      class="phonetic-group__form"
    >
      <text class="phonetic-group__meta">
        {{ connectedIpa.shortLabel }}
      </text>
      <InlinePhonetic
        ref="connectedPlayer"
        :ipa="connectedIpa.text"
        :recording-id="recording?.id"
        :recording-count="playableRecordings.length"
        :allow-contribute-prompt="allowContributePrompt"
        size="sm"
        @request-record="$emit('request-record', group.variant)"
        @error="$emit('error', $event)"
      />
    </view>
    <view
      v-if="expandable && detailsOpen"
      class="phonetic-group__details"
    >
      <text
        v-if="fullPlace"
        class="phonetic-group__meta phonetic-group__path"
      >
        {{ fullPlace }}
      </text>
      <view
        v-for="form in details"
        :key="form.id"
        class="phonetic-group__form"
      >
        <text class="phonetic-group__meta">
          {{ form.label }}
        </text>
        <InlinePhonetic
          :romanization="form.text"
          source-type="muted"
          size="sm"
        />
      </view>
      <text
        v-for="note in notes"
        :key="note"
        class="phonetic-group__meta"
      >
        {{ note }}
      </text>
      <slot name="evidence" />
    </view>
    <slot name="supporting-forms" />
    <view
      v-if="shownSenses.length"
      class="phonetic-group__senses"
      role="list"
    >
      <view
        v-for="(sense, index) in shownSenses"
        :key="sense.id ?? index"
        class="phonetic-group__sense"
        role="listitem"
      >
        <slot
          name="sense"
          :sense="sense"
          :display-gloss="displayGloss(sense)"
        >
          <ReadingDoubt v-if="sense.readingUncertain" />
          <text
            v-if="displayGloss(sense)"
            class="phonetic-group__gloss"
          >
            {{ sense.readingUncertain ? sense.gloss : displayGloss(sense) }}
          </text>
          <text
            v-if="!compact && sense.usage_note"
            class="phonetic-group__meta"
          >
            {{ sense.usage_note }}
          </text>
          <template v-if="!compact">
            <view
              v-for="(item, itemIndex) in senseItems(sense)"
              :key="itemIndex"
              class="phonetic-group__example"
            >
              <view class="phonetic-group__form">
                <text class="phonetic-group__meta">
                  {{ item.label }}
                </text>
                <text v-if="item.text">
                  {{ item.text }}
                </text>
                <InlinePhonetic
                  v-if="item.romanization"
                  :romanization="item.romanization"
                  source-type="muted"
                  size="sm"
                />
              </view>
              <text
                v-if="item.explanation"
                class="phonetic-group__meta"
              >
                {{ item.explanation }}
              </text>
            </view>
          </template>
        </slot>
      </view>
      <text
        v-if="compact && group.senses.length > shownSenses.length"
        class="phonetic-group__meta"
      >
        另有 {{ group.senses.length - shownSenses.length }} 条释义
      </text>
    </view>
    <text
      v-if="group.layout?.pending"
      class="phonetic-group__meta"
    >
      本调待核
    </text>
  </view>
</template>

<script>
import ReadingDoubt from '@/components/lexicon/ReadingDoubt.vue';
import { alternateSpelling } from '@/services/puxianSpelling';
import wordRegister, { readingMarks } from '@/utils/wordRegister';
import { dialectBreadcrumb } from '@/utils/dialectTree';
import { taxonomyFor } from '@/utils/puxianTaxonomy';
import { readingPlace } from '@/utils/readingContext';
import { primaryAccent } from '@/utils/readingPreference';
import {
  isPublicWordRecording, phoneticSenseGloss, sameRecordingDialect,
} from '@/utils/entryPhoneticGrouper';
import { readingText } from '@/utils/pronunciationAlignment';
import InlinePhonetic from './InlinePhonetic.vue';
import ReadingStratumBadge from './ReadingStratumBadge.vue';

function exampleItem(value, label) {
  const row = typeof value === 'string' ? { text: value } : value;
  if (!row) return null;
  const text = readingText(row.content || row.text || row.writing);
  const romanization = readingText(row.romanization || row.pinyin);
  if (!text && !romanization) return null;
  return {
    label: readingText(row.type) || label,
    text,
    romanization,
    explanation: readingText(row.explain || row.translation || row.note),
  };
}

export default {
  components: { InlinePhonetic, ReadingDoubt, ReadingStratumBadge },
  props: {
    contextDialect: { type: Object, default: null },
    group: { type: Object, required: true },
    compact: Boolean,
    hideWriting: Boolean,
    hasEvidence: Boolean,
    allowContributePrompt: Boolean,
    ttsPayload: { type: Object, default: null },
  },
  emits: ['request-record', 'error'],
  data() { return { detailsOpen: false }; },
  computed: {
    register() { return wordRegister(this.group.writing, this.group.variant); },
    marks() {
      const {
        writing, variant, stratum, stratumConflict,
      } = this.group;
      return readingMarks(writing, variant, stratum, stratumConflict);
    },
    readingLabel() {
      const marks = this.marks.map((mark, index) => (
        mark ? [this.group.layout.characters[index], mark, '读'].join('') : ''
      ));
      return [this.group.writing, this.primary?.text || this.visibleIpa, ...marks, this.place]
        .filter(Boolean).join('，');
    },
    expandable() {
      return this.hasEvidence || (!this.compact && (this.hasDetails || Boolean(this.fullPlace)));
    },
    readingAction() {
      return [this.readingLabel, this.detailsOpen ? '收起标音与来源' : '展开标音与来源'].join('，');
    },
    sectionLabel() { return this.group.variant ? `${this.group.writing}读音` : '未注明对应读音的词义'; },
    point() {
      const { dialect, variant } = this.group;
      return dialect || variant?.dialect || variant?.region;
    },
    fullPlace() {
      return taxonomyFor(this.point) && !this.group.inferred ? dialectBreadcrumb(this.point) : '';
    },
    place() {
      return readingPlace(this.point, '', this.contextDialect || primaryAccent());
    },
    forms() {
      return (this.group.layout?.blocks || []).flatMap((block) => block.rows || [block.form]);
    },
    alternative() {
      const { writing, variant, senses } = this.group;
      const questionable = variant?.questionable || senses.some((sense) => (
        sense.revision?.questionable
      ));
      return alternateSpelling(writing, variant && { ...variant, questionable });
    },
    primary() {
      if (this.alternative?.text) return { id: 'alternative', ...this.alternative };
      return this.forms.find(({ id }) => id !== 'ipa');
    },
    ipaForm() { return this.forms.find(({ id }) => id === 'ipa'); },
    connectedIpa() {
      return this.primary && this.group.variant?.ipa_context === 'connected' ? this.ipaForm : null;
    },
    visibleIpa() {
      if (!this.primaryIpa || (this.primary && this.compact)) return '';
      return `IPA ${this.primaryIpa.text}`;
    },
    primaryIpa() {
      return !this.connectedIpa && this.ipaForm?.text !== this.primary?.text ? this.ipaForm : null;
    },
    alignedPrimary() {
      return Boolean(this.primary?.syllables?.length);
    },
    details() {
      const seen = new Set([this.primary?.text, this.connectedIpa?.text]);
      if (!this.primary) seen.add(this.ipaForm?.text);
      return [...this.forms, ...(this.group.layout?.sources || [])].filter(({ text }) => {
        if (seen.has(text)) return false;
        seen.add(text);
        return true;
      });
    },
    notes() {
      return [...new Set([
        this.group.stratumEvidence,
        this.register?.source,
        this.group.variant?.plan_note,
        this.group.variant?.usage_note,
      ].map(readingText).filter(Boolean))];
    },
    hasDetails() { return this.details.length > 0 || this.notes.length > 0; },
    shownSenses() { return this.compact ? this.group.senses.slice(0, 1) : this.group.senses; },
    playableRecordings() {
      const {
        variant, stratumConflict, inferred, selection,
      } = this.group;
      if (!variant || variant.inferred || inferred || selection?.inferred || stratumConflict
          || variant.questionable || (variant.status && variant.status !== 'reviewed')) return [];
      const dialect = variant.dialect || variant.region;
      return (this.group.recordings || []).filter((recording) => {
        const point = recording.usage_dialect || recording.region || recording.dialect;
        return isPublicWordRecording(recording) && sameRecordingDialect(dialect, point);
      });
    },
    recording() { return this.playableRecordings[0]; },
    mainRecording() { return this.connectedIpa ? null : this.recording; },
  },
  watch: {
    'group.key': function closeEvidence() { this.detailsOpen = false; },
  },
  methods: {
    toggleEvidence(event) {
      if (!this.group.variant || !this.expandable || event?.repeat) return;
      event?.stopPropagation?.();
      event?.preventDefault?.();
      this.detailsOpen = !this.detailsOpen;
    },
    stopPlayback() {
      this.$refs.mainPlayer?.stopPlayback?.();
      this.$refs.connectedPlayer?.stopPlayback?.();
    },
    displayGloss(sense) { return phoneticSenseGloss(sense, this.group.stratum); },
    senseItems(sense) {
      const examples = Array.isArray(sense.examples) ? sense.examples : [];
      const compounds = Array.isArray(sense.compounds) ? sense.compounds : [];
      return [
        ...examples.map((row) => exampleItem(row, '例句')),
        ...compounds.map((row) => exampleItem(row, '组词')),
      ].filter(Boolean);
    },
  },
};
</script>

<style scoped>
.phonetic-group__head {
  display: grid;
  min-width: 0;
  align-content: start;
  justify-items: start;
}
.phonetic-group__reading {
  display: inline-flex;
  gap: var(--space-2);
  align-items: center;
  min-height: 44px;
  min-width: 0;
  max-width: 100%;
  padding: 3px 6px;
  border-radius: var(--radius-md);
}
.phonetic-group__reading--interactive { cursor: pointer; }
.phonetic-group__reading--interactive:focus-visible {
  outline: 2px solid var(--accent-color);
  outline-offset: 2px;
}
@media (hover: hover) {
  .phonetic-group__reading--interactive:hover { background: var(--accent-subtle-color); }
}
.phonetic-group__chevron {
  flex: none;
  width: 6px;
  height: 6px;
  margin: 0 3px;
  border: solid var(--text-secondary-color);
  border-width: 0 1.5px 1.5px 0;
  transform: rotate(45deg);
}
.phonetic-group__chevron--open { transform: rotate(225deg); }
.phonetic-group__syllable {
  font-size: var(--font-size-sm);
  font-weight: 650;
  font-variant-numeric: tabular-nums;
  color: var(--accent-color);
}
.phonetic-group__details {
  padding: 8px 12px;
  border-radius: var(--radius-sm);
  background: var(--accent-subtle-color);
}
.phonetic-group {
  display: grid;
  min-width: 0;
  gap: var(--space-2);
  padding: var(--space-3);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
  color: var(--text-color);
  font-size: var(--font-size-base);
  line-height: 1.55;
  overflow-wrap: anywhere;
}

.phonetic-group--compact {
  padding: var(--space-2);
  gap: var(--space-1);
  border-radius: var(--radius-md);
}

.phonetic-group__header,
.phonetic-group__form,
.phonetic-group__alignment {
  display: flex;
  flex-wrap: wrap;
  min-width: 0;
  align-items: center;
  gap: var(--space-1) var(--space-2);
}

.phonetic-group__writing,
.phonetic-group__aligned-writing {
  font-family: 'Box Rare Han', 'Songti SC', STSong, SimSun, serif;
  font-size: var(--font-size-xl);
  font-weight: 750;
  line-height: 1.25;
}

.phonetic-group__alignment-pair {
  display: grid;
  min-width: 0;
  justify-items: center;
}

.phonetic-group__alignment { align-items: flex-start; gap: 6px 12px; }
.phonetic-group__alignment-pair { min-width: 1.6em; align-content: start; }
.phonetic-group__aligned-writing { font-size: 26px; }
.phonetic-group--compact .phonetic-group__aligned-writing { font-size: var(--font-size-xl); }

.phonetic-group__heading,
.phonetic-group__gloss {
  font-weight: 650;
}

.phonetic-group__senses,
.phonetic-group__sense,
.phonetic-group__example,
.phonetic-group__details {
  display: grid;
  min-width: 0;
  gap: var(--space-1);
}

.phonetic-group__sense + .phonetic-group__sense {
  margin-top: var(--space-1);
  padding-top: var(--space-2);
  border-top: 1px solid var(--border-color);
}

.phonetic-group__meta,
.phonetic-group__disputed {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}

.phonetic-group__disputed {
  color: var(--danger-color);
}
</style>
