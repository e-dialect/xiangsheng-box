<template>
  <view
    class="reading-sample"
    :class="{ 'reading-sample--linked': title || showTargets || entry }"
    @click.self="openRow()"
  >
    <view
      v-if="title"
      class="reading-sample__heading"
      :aria-label="title + '，查看词条'"
      role="button"
      tabindex="0"
      @click.stop="openRow()"
      @keydown.enter.space.stop.prevent="openRow()"
    >
      <text>{{ title }}</text>
      <WritingHint
        v-if="relatedEntries.length <= 1"
        :entry="entry"
      />
      <text class="reading-sample__link">
        ›
      </text>
    </view>
    <ReadingLanguages
      v-if="nav.choices.length > 1"
      :nav="nav"
      :id-prefix="prefix + '-language'"
      @choose="selectLanguage"
    />
    <ReadingTabs
      v-if="tabbed && groups.length > 1"
      :rows="tabs"
      :active-key="activeGroup?.key"
      :id-prefix="prefix + '-sound'"
      label="切换读音"
      @choose="changeGroup"
    />
    <view
      v-for="family in visible"
      :key="family.key"
      class="reading-sample__family"
      @click.self="openRow(family.lead)"
    >
      <ProjectedCitation
        v-if="family.selection.speech"
        ref="projections"
        :selection="family.selection"
      />
      <view
        v-if="family.selection.inferred"
        :role="showTargets ? 'link' : undefined"
        :tabindex="showTargets ? 0 : undefined"
        @click="openRow(family.lead)"
        @keydown.enter.space.self.stop.prevent="openRow(family.lead)"
      >
        <ReadingHeadword
          v-if="!family.selection.speech"
          :writing="family.lead.writing"
          :entry="family.lead.entry"
          :projection="family.selection"
          :context-dialect="contextDialect"
          :variant="family.lead.variant"
          :stratum-conflict="family.lead.stratumConflict"
          hide-source
          compact
        />
        <ReadingDoubt v-if="family.lead.meanings[0]?.readingUncertain" />
        <text v-if="family.lead.meanings[0]?.text">
          {{ family.lead.meanings[0].text }}
        </text>
      </view>
      <view
        v-for="row in family.rows"
        :key="row.sound.key"
        class="reading-sample__original"
        @click="openRow(row.sound)"
      >
        <EntryPhoneticGroup
          v-if="row.group"
          ref="players"
          :group="row.group"
          :comparison-label="row.place"
          :context-dialect="contextDialect"
          :tts-payload="preview(row)"
          :hide-writing="!!title || (detailed && !showWriting)"
          :compact="!detailed"
        />
        <view
          v-if="row.recordings.length"
          class="reading-sample__voices"
          @click.stop
        >
          <text>{{ row.place }}词条录音</text>
          <AccentRecordings
            ref="otherPlayers"
            :recordings="row.recordings"
            :label="row.place || row.sound.writing"
            compact
          />
        </view>
        <view
          v-if="showTargets && !(tabbed && activeGroup?.lead === row.sound)"
          @click.stop
        >
          <BaseButton
            size="small"
            variant="ghost"
            :text="'查看「' + row.sound.writing + '」的词条'"
            @click="openSound(row.sound)"
          />
        </view>
      </view>
      <BaseButton
        v-if="family.more"
        size="small"
        variant="ghost"
        :text="opened[family.key] ? '收起原读' : family.more"
        :aria-expanded="Boolean(opened[family.key])"
        @click="toggle(family.key)"
      />
    </view>
    <text
      v-if="!hasGloss && summary && summary !== title"
      class="reading-sample__summary"
      @click="openRow()"
    >
      {{ summary }}
    </text>
    <BaseButton
      v-if="!tabbed && !detailed && groups.length > 4"
      size="small"
      variant="ghost"
      :text="expanded ? '收起读音' : '展开其余读音'"
      @click="expanded = !expanded"
    />
  </view>
</template>
<script>
import ReadingDoubt from '@/components/lexicon/ReadingDoubt.vue';
import BaseButton from '@/components/BaseButton.vue';
import { getEntry } from '@/services/entryRecording';
import { useDialectCapabilities } from '@/services/dialectCapabilities';
import { CITY_DIALECT } from '@/services/citySpeech';
import {
  citationSpeechPayload, groupEntryPhonetics, isPublicWordRecording, sameRecordingDialect,
} from '@/utils/entryPhoneticGrouper';
import { readingFamilies, readingNavigator } from '@/utils/readingFamilies';
import { openWrittenForm } from '@/services/lexicon';
import { briefBookGloss } from '@/utils/lexiconPresentation';
import { primaryAccent } from '@/utils/readingPreference';
import { readingRoot } from '@/utils/regionalReadings';
import readingLabels from '@/utils/readingLabels';
import { readingPlace } from '@/utils/readingContext';
import WritingHint from './WritingHint.vue';
import ReadingLanguages from './ReadingLanguages.vue';
import ReadingTabs from './ReadingTabs.vue';
import readingTab from './readingTab';
import entrySounds from './entrySounds';
import ProjectedCitation from './ProjectedCitation.vue';
import ReadingHeadword from './ReadingHeadword.vue';
import AccentRecordings from './AccentRecordings.vue';
import EntryPhoneticGroup from './EntryPhoneticGroup.vue';

let nextSample = 0;

function originalRow(sound, local) {
  const [group] = groupEntryPhonetics({
    ...sound.entry,
    pronunciation_variants: sound.variant ? [sound.variant] : [],
    senses: sound.meanings.map((item) => ({
      ...item, gloss: item.text, usage_note: item.note,
    })),
  });
  const { variant } = sound;
  const point = variant?.dialect || variant?.region;
  const canPlay = point && !sound.inferred && !sound.disputed && !sound.stratumConflict
    && !sound.questionable && (variant.status === 'reviewed' || !variant.status);
  const proven = (clips) => (canPlay ? (clips || []).filter((clip) => (
    isPublicWordRecording(clip)
      && sameRecordingDialect(point, clip.usage_dialect || clip.region || clip.dialect)
  )) : []);
  const matched = proven(sound.matchedRecordings);
  if (group) {
    group.recordings = matched;
    group.stratumConflict = sound.stratumConflict;
  }
  const used = new Set(matched.map(({ id }) => String(id)));
  return {
    group,
    sound,
    place: readingPlace(sound.dialect || point, sound.region, local),
    recordings: proven(sound.recordings).filter(({ id }) => !used.has(String(id))),
  };
}

export default {
  name: 'CompactReadings',
  components: {
    AccentRecordings,
    BaseButton,
    EntryPhoneticGroup,
    ReadingHeadword,
    ProjectedCitation,
    ReadingLanguages,
    ReadingTabs,
    WritingHint,
    ReadingDoubt,
  },
  props: {
    entry: { type: Object, default: null },
    sounds: { type: Array, default: null },
    tabbed: Boolean,
    reading: { type: [String, Number], default: null },
    detailed: Boolean,
    showWriting: Boolean,
    showTargets: Boolean,
    relatedEntries: { type: Array, default: () => [] },
    title: { type: String, default: '' },
  },
  emits: ['open', 'choose', 'target'],
  setup() { return { caps: useDialectCapabilities() }; },
  data() {
    nextSample += 1;
    return {
      prefix: `compact-${nextSample}`,
      full: null,
      expanded: false,
      opened: {},
      selectedKey: '',
    };
  },
  computed: {
    local: primaryAccent,
    summary() {
      if (this.nav.choices.length > 1 && readingRoot(this.entry?.usage_dialect) !== this.nav.root) {
        return '';
      }
      return briefBookGloss(this.entry?.summary, this.entry?.book_sources);
    },
    families() {
      const { local } = this;
      const entry = this.full || this.entry;
      const entries = this.relatedEntries.length ? this.relatedEntries : [entry].filter(Boolean);
      const families = readingFamilies(this.sounds || entrySounds(entries, local), local);
      if (!this.tabbed || !this.reading) return families;
      // An explicit link takes priority over the local projection of its family.
      return families.map((family) => {
        const lead = family.members.find((sound) => this.linkedReading(sound));
        if (!lead || (family.selection.speech && lead.key === family.lead.key)) return family;
        return {
          ...family,
          lead,
          selection: { source: lead, region: lead.region, dialect: lead.dialect },
        };
      });
    },
    soundKey() {
      return this.selectedKey
        || this.families.find(({ lead }) => this.linkedReading(lead))?.lead.key || '';
    },
    nav() { return readingNavigator(this.families, this.local, this.soundKey); },
    contextDialect() {
      return this.nav.choices.length > 1 ? this.nav.current.lead.dialect : this.local;
    },
    groups() {
      const { current, families } = this.nav;
      if (this.tabbed || current === families[0]) return families;
      // A paired reading may otherwise fall outside the four-row summary.
      return [current, ...families.filter((family) => family !== current)];
    },
    activeGroup() { return this.tabbed ? this.nav.current : null; },
    tabs() {
      return this.groups.map(({ key, lead, selection }) => readingTab({
        ...lead,
        key,
        projection: selection,
        value: lead,
        local: this.contextDialect,
        familyTab: true,
      }));
    },
    primaryReading() {
      const lead = this.nav.current?.lead;
      return this.linkedReading(lead) || lead?.variant?.id;
    },
    visible() {
      const overview = this.detailed || this.expanded ? this.groups : this.groups.slice(0, 4);
      const groups = this.activeGroup ? [this.activeGroup] : overview;
      const visible = groups.map((family) => {
        const { lead, selection, members } = family;
        const others = members.filter((sound) => sound !== lead);
        const original = selection.inferred ? [lead, ...others] : others;
        const rows = selection.inferred ? [] : [lead];
        if (this.opened[family.key]) rows.push(...original);
        const more = original.length && (selection.inferred ? '查看原读' : '其他原读');
        const originals = rows.map((sound) => originalRow(sound, this.contextDialect));
        return { ...family, more, rows: originals };
      });
      const rows = visible.flatMap((family) => family.rows);
      const point = ({ sound }) => (sound.variant ? sound.dialect || sound.variant.dialect : null);
      const label = readingLabels(rows.map(point));
      return visible.map((family) => ({
        ...family,
        rows: family.rows.map((row) => ({ ...row, place: label(point(row)) || row.place })),
      }));
    },
    hasGloss() { return this.visible.some(({ lead }) => lead.meanings.some((item) => item.text)); },
  },
  watch: {
    // A collection action must target the selected attested source record,
    // even when the visible spelling was projected for the listener.
    activeGroup: {
      immediate: true,
      handler(group) {
        if (this.tabbed && this.showTargets) this.$emit('target', group?.lead?.originals?.[0] || null);
      },
    },
    reading() {
      this.stopPlayback();
      this.selectedKey = '';
    },
    entry: {
      immediate: true,
      async handler(row) {
        this.full = null;
        this.selectedKey = '';
        this.expanded = false;
        this.opened = {};
        if (this.sounds || this.detailed || this.relatedEntries.length
          || row?.senses || !row?.id) return;
        try {
          const response = await getEntry(row.id);
          if (this.entry === row && response?.id === row.id) this.full = response;
        } catch { /* A card still works with its brief readings. */ }
      },
    },
  },
  methods: {
    linkedReading(sound) {
      if (!this.tabbed || !this.reading || !sound) return null;
      const matches = (id) => id && String(id) === String(this.reading);
      if (matches(sound.variant?.id)) return sound.variant.id;
      return sound.originals?.find((item) => matches(item.reading))?.reading;
    },
    stopPlayback() {
      this.$refs.projections?.forEach((item) => item.stopPlayback());
      [this.$refs.players, this.$refs.otherPlayers].flat()
        .forEach((player) => player?.stopPlayback?.());
    },
    selectLanguage(sound) {
      this.expanded = false;
      this.opened = {};
      this.changeGroup(sound);
    },
    changeGroup(sound) {
      this.stopPlayback();
      this.selectedKey = sound.key;
      this.$emit('choose', sound);
    },
    toggle(key) {
      this.stopPlayback();
      this.opened[key] = !this.opened[key];
    },
    openRow(sound) {
      if (this.showTargets && sound) this.openSound(sound);
      else {
        const id = this.linkedReading(sound) || sound?.variant?.id || this.primaryReading;
        this.$emit('open', this.entry, id);
      }
    },
    openSound(sound) {
      const [original] = sound.originals;
      openWrittenForm(sound.writing, {
        entry: original.id, reading: original.reading, point: sound.point,
      });
    },
    preview({ group, sound, recordings }) {
      if (recordings.length || !group || sound.questionable || sound.stratumConflict) return null;
      return this.caps.hasCityTts && group.dialect?.qualified_code === CITY_DIALECT
        ? citationSpeechPayload(group.variant, group.writing, CITY_DIALECT) : null;
    },
  },
};
</script>
<style scoped>
.reading-sample,
.reading-sample__family,
.reading-sample__original {
  min-width: 0;
  display: grid;
  gap: 9px;
  width: 100%;
  grid-template-columns: minmax(0,1fr);
}
.reading-sample--linked { cursor: pointer; }
.reading-sample__voices {
  display: flex;
  align-items: center;
  gap: 8px;
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}
.reading-sample__heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  cursor: pointer;
  color: var(--text-color);
  font: 700 calc(var(--font-size-xl) * 1.24)/1.3 'Box Rare Han', 'Songti SC', STSong, serif;
}
.reading-sample__link {
  font: 500 var(--font-size-sm)/1.4 sans-serif;
  color: var(--accent-color);
  flex-shrink: 0;
}
.reading-sample__summary {
  font-size: var(--font-size-base);
  line-height: 1.6;
  color: var(--text-secondary-color);
}
</style>
