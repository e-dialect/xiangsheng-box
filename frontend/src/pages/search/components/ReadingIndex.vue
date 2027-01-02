<template>
  <view
    v-if="rows.length"
    class="reading-index"
    role="group"
    aria-label="读音与释义"
  >
    <ReadingLanguages
      :nav="nav"
      id-prefix="search-language"
      @choose="selectLanguage"
    />
    <view
      v-for="row in visible"
      :key="row.key"
      class="reading-index__item"
    >
      <view
        class="reading-index__row"
        :class="{
          'reading-index__row--selected': row.key === highlightedKey,
          'reading-index__row--plain': !row.region && !row.mandarin && !row.others,
        }"
        role="button"
        tabindex="0"
        :aria-pressed="row.key === highlightedKey"
        @tap="$emit('choose', row.sound)"
        @keydown.enter.space.prevent="$emit('choose', row.sound)"
      >
        <view class="reading-index__sound">
          <ReadingHeadword
            v-if="row.compound"
            :entry="row.sound.entry"
            :writing="row.writing"
            :variant="row.sound.variant"
            :projection="row.selection"
            :context-dialect="contextDialect"
            :stratum-conflict="row.sound.stratumConflict"
            compact
            hide-source
            hide-attribution
          />
          <text
            v-else
            class="reading-index__phonetic"
          >
            {{ row.soundLabel }}
          </text>
          <text
            v-if="row.writing && !row.compound"
            class="reading-index__writing"
          >
            {{ row.writing }}
          </text>
          <WritingHint :entry="row.sound.entry" />
          <ReadingStratumBadge
            v-if="!row.compound"
            :stratum="row.stratum"
            :inferred="row.selection.inferred"
          />
          <text
            v-if="row.ipa"
            class="reading-index__ipa"
          >
            {{ row.ipa }}
          </text>
        </view>
        <view
          v-if="row.region || row.others || row.mandarin"
          class="reading-index__location"
        >
          {{ row.region }}
          <text
            v-if="row.others"
            class="reading-index__others"
            :aria-label="'另有 ' + row.others + ' 个口音'"
          >
            +{{ row.others }}
          </text>
          <text
            v-if="row.mandarin"
            class="reading-index__standard"
          >
            普通话 {{ row.mandarin }}
          </text>
        </view>
        <view class="reading-index__meaning">
          <ReadingDoubt v-if="row.uncertainHint" />
          <text
            v-if="row.hint"
            class="reading-index__hint"
          >
            {{ row.hint }}
          </text>
          <text
            v-if="row.note"
            class="reading-index__note"
          >
            {{ row.note }}
          </text>
        </view>
        <text
          class="reading-index__marker"
          aria-hidden="true"
        >
          {{ row.key === highlightedKey ? '✓' : '›' }}
        </text>
      </view>
      <SearchAudition
        :writing="row.writing"
        :variant="row.sound.variant"
        :projection="row.selection"
        :group="auditionGroup(row)"
        :allow-speech="allowSpeech"
      />
    </view>
    <view
      v-if="rows.length > limit"
      role="button"
      tabindex="0"
      class="reading-index__more"
      :aria-expanded="expanded"
      @tap="expanded = !expanded"
      @keydown.enter.space.prevent="expanded = !expanded"
    >
      {{ expanded ? '收起' : '展开其余 ' + (rows.length - limit) + ' 项' }}
    </view>
  </view>
</template>

<script>
import WritingHint from '@/components/lexicon/WritingHint.vue';
import ReadingDoubt from '@/components/lexicon/ReadingDoubt.vue';
import ReadingLanguages from '@/components/lexicon/ReadingLanguages.vue';
import { readingPlace } from '@/utils/readingContext';
import readingLabels from '@/utils/readingLabels';
import { readingFamilies, readingNavigator } from '@/utils/readingFamilies';
import { alternateSpelling } from '@/services/puxianSpelling';
import { correctedSpelling } from '@/components/lexicon/wordPresentation';
import ReadingHeadword from '@/components/lexicon/ReadingHeadword.vue';
import ReadingStratumBadge from '@/components/lexicon/ReadingStratumBadge.vue';
import {
  groupEntryPhonetics, readingStratumOf, sameRecordingDialect,
} from '@/utils/entryPhoneticGrouper';
import { formatIpa, schemeSpelling } from '@/utils/pronunciationAlignment';
import { readingMarks } from '@/utils/wordRegister';
import SearchAudition from './SearchAudition.vue';

function meaningHint(sound, uncertain = false) {
  const writing = sound.entry?.display_writing;
  const meanings = (sound.meanings || [])
    .filter((item) => Boolean(item.readingUncertain) === uncertain);
  const glosses = meanings.filter((item) => !item.supplementary)
    .map((item) => (item.hint || item.text || '').split(/[：:|△]/u)[0]
      .replace(/^[①-⑳]/u, '').replace(/。$/u, ''))
    .filter((text) => text && text !== writing);
  const examples = meanings.flatMap((item) => item.examples || [])
    .map((item) => item.text || item.content).filter(Boolean);
  const items = [...new Set(glosses.length ? glosses : examples)];
  const text = items.slice(0, 2).join('、').replace(/\s+/gu, ' ');
  return writing ? text.split('～').join(writing) : text;
}

function revisionNote(sound) {
  const notes = new Set();
  if (sound.disputed) notes.add('有分歧');
  (sound.meanings || []).forEach(({ revision }) => {
    const correction = correctedSpelling(revision);
    if (correction) notes.add(correction);
    if (revision?.questionable) {
      const label = revision.labels?.find((text) => text !== '正字修订');
      notes.add(label || '待核');
    }
  });
  return [...notes].join(' · ');
}

function describeSound(family, activeKey, language) {
  const { lead: sound, selection, members } = family;
  const selected = members.find((row) => row.key === activeKey);
  const variant = sound.variant || {};
  const plan = variant.plan_version || variant.plan_romanization;
  const attested = !/推导|推测|拟音|待核|未核/u.test(variant.plan_note || '');
  let reading = attested ? sound.reading : '';
  if (plan && (variant.status !== 'reviewed' || !schemeSpelling(reading).complete)) reading = '';
  const writing = sound.entry?.display_writing || sound.writing || '';
  const alternative = reading && !sound.questionable && alternateSpelling(writing, variant);
  if (selection.inferred) reading = selection.spelling;
  else if (alternative?.text) reading = alternative.text;
  const marks = readingMarks(writing, variant, '', sound.stratumConflict);
  const kind = sound.disputed || sound.stratumConflict ? '' : (
    marks[0] || readingStratumOf(variant) || readingStratumOf(sound)
  );
  const reviewedPlan = variant.status === 'reviewed' && attested && !variant.inferred
    && !variant.questionable && !sound.inferred && !sound.questionable && !sound.disputed
    && !sound.stratumConflict && !/跨书异注/u.test(variant.plan_note || '');
  const ipa = !selection.inferred && (!plan || reviewedPlan) ? formatIpa(variant.ipa) : '';
  const fallback = sound.recordings?.length ? '有录音' : '未注音';
  const options = [sound, ...members.filter((item) => item !== sound)];
  const known = options.map((item) => meaningHint(item)).find(Boolean);
  const pending = known ? '' : options.map((item) => meaningHint(item, true)).find(Boolean);
  const context = variant.ipa_context === 'connected' ? '连读 ' : '';
  return {
    key: selected?.key || sound.key,
    sound,
    writing,
    selection,
    compound: Boolean(reading && sound.entry && Array.from(writing).length > 1),
    region: readingPlace(selection.dialect, selection.region, language),
    mandarin: family.mandarin,
    others: members.filter((member) => (
      (selection.inferred || member.key !== sound.key)
        && readingPlace(member.dialect, member.region, member.dialect)
    )).length,
    soundLabel: reading || (ipa && context + ipa) || (sound.variant ? '读音待核' : fallback),
    ipa: reading && ipa && formatIpa(reading) !== ipa ? context + ipa : '',
    stratum: kind === 'loan' ? '' : kind,
    hint: known || pending,
    uncertainHint: Boolean(pending),
    note: revisionNote(sound),
  };
}

export default {
  name: 'ReadingIndex',
  components: {
    SearchAudition,
    WritingHint,
    ReadingDoubt,
    ReadingStratumBadge,
    ReadingHeadword,
    ReadingLanguages,
  },
  props: {
    sounds: { type: Array, required: true },
    entries: { type: Array, default: () => [] },
    expressions: { type: Array, default: () => [] },
    allowSpeech: Boolean,
    local: { type: Object, default: null },
    activeKey: { type: String, default: '' },
    lastKey: { type: String, default: '' },
  },
  emits: ['choose', 'switch-language'],
  data: () => ({ expanded: false, limit: 4, chosen: '' }),
  computed: {
    // A visited row must not trigger navigation like an open detail pane.
    highlightedKey() { return this.activeKey || this.lastKey; },
    nav() {
      const families = readingFamilies(this.sounds, this.local);
      return readingNavigator(families, this.local, this.chosen || this.highlightedKey);
    },
    contextDialect() {
      return this.nav.choices.length > 1 ? this.nav.current.lead.dialect : this.local;
    },
    rows() {
      // Make a new reading discoverable before repeating a pronunciation at
      // neighbouring points. All points remain available in the expanded list.
      const seen = new Set();
      const first = [];
      const repeats = [];
      this.nav.families.forEach((family) => {
        const row = describeSound(family, this.activeKey, this.contextDialect);
        const key = [row.soundLabel, row.stratum].join('|');
        (seen.has(key) ? repeats : first).push(row);
        seen.add(key);
      });
      return [...first, ...repeats];
    },
    windowRows() {
      if (this.expanded) return this.rows;
      const key = this.chosen || this.highlightedKey;
      const selected = this.rows.findIndex((item) => item.key === key);
      if (selected < this.limit) return this.rows.slice(0, this.limit);
      return [...this.rows.slice(0, this.limit - 1), this.rows[selected]];
    },
    visible() {
      const point = (row) => (row.region && (row.sound.variant || row.selection.inferred)
        ? row.selection.dialect : null);
      const label = readingLabels(this.windowRows.map(point));
      return this.windowRows.map((row) => ({ ...row, region: label(point(row)) || row.region }));
    },
  },
  watch: {
    activeKey() { this.chosen = ''; },
  },
  methods: {
    auditionGroup({ sound, selection, writing }) {
      if (selection.inferred || !sound.variant?.id || sound.disputed
        || sound.questionable || sound.stratumConflict) return null;
      // Compact forms omit audio. Match the exact source variant against
      // the complete entry, never just a lookalike reading or neighbour.
      const entry = this.entries.find((item) => String(item.id) === String(sound.entry?.id)
        && item.display_writing === writing);
      if (!entry) return null;
      const senses = this.expressions.filter((row) => row.entry_id === entry.id
        && row.writing === writing && sound.senseIds.includes(row.id));
      const groups = groupEntryPhonetics({ ...entry, senses }, {
        recordings: entry.public_recordings,
      });
      return groups.find(({ variant }) => variant?.id === sound.variant.id
        && sameRecordingDialect(variant.dialect, sound.dialect));
    },
    selectLanguage(sound) {
      this.chosen = sound.key;
      this.expanded = false;
      this.$emit('switch-language', sound);
      if (this.activeKey) this.$emit('choose', sound);
    },
  },
};
</script>

<style scoped>
.reading-index { container-type: inline-size; min-width: 0; color: var(--text-color); }
.reading-index__item {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  border-top: 1px solid var(--border-color);
}
.reading-index__row {
  display: grid;
  grid-template-columns: minmax(62px, 24%) minmax(0, 1fr) auto;
  grid-template-areas: "sound location marker" "sound meaning marker";
  align-items: center;
  gap: 3px var(--space-2);
  min-height: 44px;
  padding: 9px var(--space-2);
  cursor: pointer;
  overflow-wrap: anywhere;
}
.reading-index__row--selected { background: var(--accent-subtle-color); }
.reading-index__sound, .reading-index__meaning {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: 2px 7px;
}
.reading-index__sound {
  grid-area: sound;
  flex-direction: column;
  flex-wrap: nowrap;
  align-items: center;
  gap: 0;
  text-align: center;
}
.reading-index__writing {
  font: 750 24px/1.2 'Box Rare Han', 'Songti SC', STSong, SimSun, serif;
}
.reading-index__phonetic {
  color: var(--accent-color);
  font-size: var(--font-size-sm);
  font-weight: 650;
  line-height: 1.4;
}
.reading-index__location { grid-area: location; align-self: end; text-align: start; }
.reading-index__standard { white-space: nowrap; }
.reading-index__others + .reading-index__standard { margin-inline-start: .6em; }
.reading-index__others {
  margin-inline-start: .4em;
  font-variant-numeric: tabular-nums;
  color: var(--accent-color);
  white-space: nowrap;
}
.reading-index__ipa, .reading-index__location {
  font-size: var(--font-size-sm);
  color: var(--text-secondary-color);
}
.reading-index__meaning { grid-area: meaning; align-self: start; min-width: 0; }
.reading-index__row--plain .reading-index__meaning { grid-row: 1 / -1; align-self: center; }
.reading-index__hint {
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  line-height: 1.55;
}
.reading-index__note { font-size: var(--font-size-sm); color: var(--accent-color); }
.reading-index__marker { grid-area: marker; color: var(--accent-color); }
.reading-index__more {
  display: flex;
  align-items: center;
  justify-content: center;
  min-height: 44px;
  color: var(--accent-color);
  font-size: var(--font-size-sm);
  cursor: pointer;
  border-top: 1px solid var(--border-color);
}
.reading-index__more:focus-visible,
.reading-index__row:focus-visible { outline: 2px solid var(--accent-color); outline-offset: -2px; }
@media (hover: hover) {
  .reading-index__row:hover, .reading-index__more:hover { background: var(--accent-subtle-color); }
}
@container (min-width: 484px) {
  .reading-index__row {
    grid-template-columns: minmax(64px, 18%) minmax(0, 1.25fr) minmax(0, .77fr) auto;
    grid-template-areas: "sound meaning location marker";
  }
  .reading-index__meaning, .reading-index__location { align-self: center; }
}
</style>
