<template>
  <view
    class="phonetic-group"
    :class="{ 'phonetic-group--compact': compact, 'phonetic-group--stage': readingOnly }"
    role="group"
    :aria-label="sectionLabel"
  >
    <view class="phonetic-group__header">
      <template v-if="group.variant">
        <BreathingRubyBlock
          v-if="stageReady"
          ref="breathing"
          :writing="shownWriting"
          :semantic-loan="verifiedLoan"
          :spelling="primarySpelling"
          :marks="shownWriting === group.writing ? marks : []"
          :unaligned="!!primary?.sentence"
          :reading="group.variant"
          :entry="entry"
          :page-active="pageActive"
          :recording="verified ? recording : null"
          :progress="progress"
          :allow-contribute-prompt="allowContributePrompt"
          :alternate="!!alternative?.text"
          :inferred="!!group.inferred"
          @seek="seek"
          @play="playHuman"
          @request-record="$emit('request-record', group.variant)"
          @practice-start="stopPlayback"
        />
        <view
          v-else
          class="phonetic-group__reading"
          :class="{ 'phonetic-group__reading--interactive': expandable }"
          :role="expandable ? 'button' : undefined"
          :tabindex="expandable ? 0 : undefined"
          :aria-expanded="expandable ? String(detailsOpen) : undefined"
          :aria-label="expandable ? readingAction : undefined"
          :title="expandable ? readingAction : undefined"
          @click="toggleEvidence"
          @keydown.enter.space="toggleEvidence"
        >
          <view class="phonetic-group__head">
            <RubyWordBlock
              :writing="shownWriting"
              :semantic-loan="verifiedLoan"
              :spelling="primarySpelling"
              :unaligned="!!primary?.sentence"
              :marks="shownWriting === group.writing ? marks : []"
              :compact="compact"
              :hide-unaligned-writing="hideWriting && !!primary"
            />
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
        <BaseButton
          v-if="stageReady && expandable"
          size="extra-small"
          variant="text"
          :icon="detailsOpen ? 'chevron-up' : 'chevron-down'"
          :aria-label="readingAction"
          :aria-expanded="String(detailsOpen)"
          @click="toggleEvidence"
        />
        <text
          v-if="stageReady && primaryIpa && !primary"
          class="phonetic-group__ipa"
        >
          {{ visibleIpa }}
        </text>
        <InlinePhonetic
          v-if="primary || primaryIpa || mainRecording || allowContributePrompt"
          ref="mainPlayer"
          :key="`main-${group.key}`"
          :waveform="readingOnly && !!mainRecording"
          :label="readingLabel"
          :romanization="primary?.text"
          :ipa="visibleIpa"
          :recording-id="mainRecording?.id"
          :tts-payload="ttsPayload"
          :recording-count="connectedIpa ? 0 : playableRecordings.length"
          :allow-contribute-prompt="allowContributePrompt && !connectedIpa"
          :size="compact ? 'sm' : 'md'"
          icon-only
          @progress="updateProgress($event, false)"
          @stop="updateProgress(null, false)"
          @availability="reportAvailability($event, false)"
          @request-record="$emit('request-record', group.variant)"
          @error="$emit('error', $event)"
        />
        <ReadingStratumBadge
          v-if="group.stratum === 'sandhi'"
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
    <PitchContourTrack
      v-if="showNotation && pitchColumns.length"
      :columns="pitchColumns"
    />
    <view
      v-if="connectedIpa && (showNotation || recording || allowContributePrompt)"
      class="phonetic-group__form"
    >
      <text class="phonetic-group__meta">
        实际连读
      </text>
      <text
        v-if="showNotation"
        class="phonetic-group__ipa"
      >
        {{ formatIpa(connectedIpa.text) }}
      </text>
      <InlinePhonetic
        ref="connectedPlayer"
        :key="`connected-${group.key}`"
        :waveform="readingOnly && !!recording"
        icon-only
        :label="group.writing + ' · 实际连读'"
        :ipa="connectedIpa.text"
        :recording-id="recording?.id"
        :recording-count="playableRecordings.length"
        :allow-contribute-prompt="allowContributePrompt"
        size="sm"
        @progress="updateProgress($event, true)"
        @stop="updateProgress(null, true)"
        @availability="reportAvailability($event, true)"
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
          {{ form.id === 'ipa' ? ipaLabel : form.label }}
        </text>
        <InlinePhonetic
          :romanization="form.id === 'ipa' ? '' : form.text"
          :ipa="form.id === 'ipa' ? form.text : ''"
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
import { semanticLoan } from '@/utils/orthography';
import BaseButton from '@/components/BaseButton.vue';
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
import { formatIpa, readingText } from '@/utils/pronunciationAlignment';
import { rubyCharacters } from '@/utils/rubyAligner';
import { isWechatMiniProgram } from '@/services/platform';
import { rubyColumns } from '@/utils/rubyTone';
import BreathingRubyBlock from './BreathingRubyBlock.vue';
import RubyWordBlock from './RubyWordBlock.vue';
import PitchContourTrack from './PitchContourTrack.vue';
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
  components: {
    BaseButton,
    BreathingRubyBlock,
    InlinePhonetic,
    PitchContourTrack,
    ReadingDoubt,
    ReadingStratumBadge,
    RubyWordBlock,
  },
  props: {
    entry: { type: Object, default: null },
    displayWriting: { type: String, default: '' },
    pageActive: { type: Boolean, default: true },
    contextDialect: { type: Object, default: null },
    comparisonLabel: { type: String, default: '' },
    group: { type: Object, required: true },
    compact: Boolean,
    hideWriting: Boolean,
    deferPhonetics: Boolean,
    readingOnly: Boolean,
    hasEvidence: Boolean,
    allowContributePrompt: Boolean,
    maxSenses: { type: Number, default: 0 },
    ttsPayload: { type: Object, default: null },
  },
  emits: ['request-record', 'error', 'availability'],
  data() { return { detailsOpen: false, verified: false, progress: null }; },
  computed: {
    shownWriting() { return this.displayWriting || this.group.writing; },
    verifiedLoan() { return semanticLoan(this.entry, this.shownWriting); },
    stageReady() {
      const item = this.group.variant;
      return this.readingOnly && item?.status === 'reviewed' && !item.questionable
        && !this.group.inferred && !this.group.stratumConflict;
    },
    characters() { return rubyCharacters(this.group.writing); },
    register() { return wordRegister(this.group.writing, this.group.variant, this.characters); },
    marks() {
      const {
        writing, variant, stratum, stratumConflict,
      } = this.group;
      return readingMarks(writing, variant, stratum, stratumConflict, this.characters);
    },
    readingLabel() {
      const marks = this.shownWriting === this.group.writing ? this.marks.map((mark, index) => (
        mark ? [this.characters[index], mark, '读'].join('') : ''
      )) : [];
      if (this.verifiedLoan) marks.push('训读');
      return [this.shownWriting, this.primary?.text || this.visibleIpa, ...marks, this.place]
        .filter(Boolean).join('，');
    },
    showNotation() { return !this.deferPhonetics || this.detailsOpen; },
    expandable() {
      if (this.deferPhonetics && (this.connectedIpa || this.pitchColumns.length)) return true;
      return this.hasEvidence || (!this.compact && (this.hasDetails || Boolean(this.fullPlace)));
    },
    readingAction() {
      return [this.readingLabel, this.detailsOpen ? '收起标音与来源' : '展开标音与来源'].join('，');
    },
    sectionLabel() { return this.group.variant ? `${this.shownWriting}读音` : '未注明对应读音的词义'; },
    point() {
      const { dialect, variant } = this.group;
      return dialect || variant?.dialect || variant?.region;
    },
    fullPlace() {
      return taxonomyFor(this.point) && !this.group.inferred ? dialectBreadcrumb(this.point) : '';
    },
    place() {
      return this.comparisonLabel
        || readingPlace(this.point, '', this.contextDialect || primaryAccent());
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
    ipaLabel() { return this.group.variant?.ipa_context === 'citation' ? '本调' : '原记'; },
    visibleIpa() {
      if (!this.primaryIpa || (this.primary && this.compact)) return '';
      return formatIpa(this.primaryIpa.text);
    },
    primaryIpa() {
      return !this.connectedIpa && this.ipaForm?.text !== this.primary?.text ? this.ipaForm : null;
    },
    primarySpelling() {
      const form = this.primary;
      return form?.syllables?.length ? form.syllables.join(' ') : form?.text || '';
    },
    pitchColumns() {
      if (this.compact || !this.group.variant) return [];
      // The reading stage draws its own curves on H5, but only text on WeChat.
      if (this.stageReady && !isWechatMiniProgram()) return [];
      const columns = rubyColumns({
        entry: { display_writing: this.group.writing },
        writing: this.group.writing,
        spelling: this.primarySpelling,
        marks: this.marks,
        reading: this.group.variant,
        unaligned: Boolean(this.primary?.sentence),
        alternate: Boolean(this.alternative),
        inferred: Boolean(this.group.inferred || this.group.variant?.inferred),
      });
      return columns.some((col) => col.citationTone.length || col.surfaceTone.length)
        ? columns : [];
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
    shownSenses() {
      if (this.readingOnly) return [];
      if (this.compact) return this.group.senses.slice(0, 1);
      if (this.maxSenses > 0) return this.group.senses.slice(0, this.maxSenses);
      return this.group.senses;
    },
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
    'group.key': function closeEvidence() {
      this.detailsOpen = false;
      this.verified = false;
      this.progress = null;
    },
  },
  methods: {
    formatIpa,
    toggleEvidence(event) {
      if (!this.group.variant || !this.expandable || event?.repeat) return;
      event?.stopPropagation?.();
      event?.preventDefault?.();
      this.detailsOpen = !this.detailsOpen;
    },
    reportAvailability(value, connected) {
      if (!this.readingOnly || connected !== Boolean(this.connectedIpa)) return;
      const available = this.recording?.id ? value : false;
      this.verified = available === true;
      if (!this.verified) this.progress = null;
      this.$emit('availability', { key: this.group.key, available });
    },
    updateProgress(progress, connected) {
      if (this.readingOnly && connected === Boolean(this.connectedIpa)) {
        this.progress = this.verified ? progress : null;
      }
    },
    seek(seconds) {
      const player = this.connectedIpa ? this.$refs.connectedPlayer : this.$refs.mainPlayer;
      if (this.verified && player?.kind === 'human') player.seek(seconds);
    },
    playHuman() {
      const player = this.connectedIpa ? this.$refs.connectedPlayer : this.$refs.mainPlayer;
      if (player?.kind === 'human' && player.playable) player.activate();
    },
    stopPlayback() {
      this.progress = null;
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
.phonetic-group__ipa {
  min-width: 0;
  color: var(--text-secondary-color);
  font: var(--font-size-sm)/1.4 var(--font-mono, ui-monospace, monospace);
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
.phonetic-group__form {
  display: flex;
  flex-wrap: wrap;
  min-width: 0;
  align-items: center;
  gap: var(--space-1) var(--space-2);
}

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

.phonetic-group--stage {
  padding: 0;
  gap: 4px;
  border: 0;
}
.phonetic-group--stage .phonetic-group__header,
.phonetic-group--stage .phonetic-group__form {
  justify-content: center;
  row-gap: 2px;
}
.phonetic-group--stage .phonetic-group__header > :first-child { flex-basis: 100%; }
</style>
