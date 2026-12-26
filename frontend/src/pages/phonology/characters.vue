<template>
  <PageShell
    title="多字逐字注音"
    :back-fallback="searchRoute"
  >
    <view class="lookup">
      <BaseForm
        ref="form"
        :data="form"
        :rules="rules"
      >
        <BaseField
          v-model="form.text"
          name="text"
          label="要查的汉字"
          help="逐字展示本调，连读时可能变调。"
          placeholder="输入一个字或一串汉字"
          clearable
          @confirm="lookup"
        />
        <BaseButton
          text="查字音"
          variant="ghost"
          block
          :loading="loading"
          @click="lookup"
        />
      </BaseForm>
      <view
        v-if="canCompareAccents || hasOtherAccents || sentenceCode"
        class="links"
      >
        <BaseButton
          v-if="sentenceCode && speechAvailable"
          icon="voice-synthetic"
          size="small"
          text="整句合成"
          @click="previewOpen = true"
        />
        <BaseButton
          v-if="canCompareAccents"
          size="small"
          variant="ghost"
          :text="readingAccentLabel || '选口音与比较'"
          @click="openAccents"
        />
        <BaseButton
          v-if="hasOtherAccents"
          size="small"
          variant="ghost"
          :text="showOtherAccents ? '收起其他口音' : '查看其他口音'"
          :aria-expanded="String(showOtherAccents)"
          @click="showOtherAccents = !showOtherAccents"
        />
      </view>
      <ReadingTabs
        :rows="languageTabs"
        :active-key="languageScope?.key"
        id-prefix="character-language"
        label="字音所属方言"
        @choose="chooseLanguage"
      >
        <template #default="{ row }">
          {{ row.label }}
        </template>
      </ReadingTabs>
      <BaseLoading
        v-if="loading"
        text="正在查找字音…"
      />
      <EmptyState
        v-else-if="error"
        title="字音资料读取失败"
        description="输入已保留，可以修改或重试。"
        action-text="重试"
        @action="lookup"
      />
      <view
        v-for="(row, index) in displayRows"
        :key="index"
        class="character"
      >
        <text
          v-if="!row.citations.length"
          class="character__title"
        >
          {{ row.character.trim() || '空格' }}
        </text>
        <text
          v-if="row.outsideLanguage"
          class="note"
        >
          暂无{{ languageScope.label }}读音
        </text>
        <text
          v-else-if="!row.entries.length && !row.character_readings?.length"
          class="note"
        >
          {{ missingLabel(row.kind) }}
        </text>
        <view
          v-if="canRecordMissingCharacter(row)"
          class="links"
        >
          <BaseButton
            size="small"
            variant="ghost"
            text="去录这个字的乡音"
            @click="recordMissingCharacter"
          />
        </view>
        <text
          v-if="missingCitation(row)"
          class="note"
        >
          {{ readingAccentLabel }}暂无这条单字本调资料
        </text>
        <view
          v-if="row.citations.length"
          class="entry"
        >
          <text>单字表 · 本调</text>
          <view class="citation-grid">
            <view
              v-for="group in row.citations"
              :key="group.key"
              class="citation"
            >
              <view class="citation__row">
                <view
                  class="citation__display"
                  :class="{ 'citation__display--interactive': group.evidence.length }"
                  :role="group.evidence.length ? 'button' : undefined"
                  :tabindex="group.evidence.length ? 0 : undefined"
                  :aria-expanded="group.evidence.length
                    ? String(citationOpen(index, group)) : undefined"
                  :title="group.evidence.length ? '查看或收起读音依据' : undefined"
                  @click="toggleCitation(index, group)"
                  @keydown.enter.prevent="toggleCitation(index, group)"
                  @keydown.space.prevent="toggleCitation(index, group)"
                >
                  <text
                    v-if="group.spelling"
                    class="citation__romanization"
                    :title="group.alternative?.label"
                  >
                    {{ group.spelling }}
                  </text>
                  <text class="character__title">
                    {{ row.character }}
                  </text>
                  <ReadingStratumBadge
                    :stratum="group.marks[0]"
                    :inferred="!!group.selection?.inferred"
                  />
                  <text
                    v-if="!group.selection?.inferred && group.variant.ipa"
                    class="note"
                  >
                    {{ group.variant.ipa }}
                  </text>
                  <text
                    v-if="citationPlace(group)"
                    class="note"
                  >
                    {{ citationPlace(group) }}
                  </text>
                </view>
                <InlinePhonetic
                  v-if="!group.selection?.inferred"
                  ref="readings"
                  size="sm"
                  :label="[row.character, readingPoint(group.variant)].filter(Boolean).join(' · ')"
                  :tts-payload="citation(row.character, group.variant)"
                  icon-only
                />
              </view>
              <text
                v-if="group.variant.status === 'disputed' || group.stratumConflict"
                class="note"
              >
                {{ group.variant.status === 'disputed' ? '读音有分歧' : '文白标注待核' }}
              </text>
              <view
                v-if="citationOpen(index, group)"
                class="citation__evidence"
              >
                <text
                  v-for="note in group.evidence"
                  :key="note"
                  class="note"
                >
                  {{ note }}
                </text>
              </view>
            </view>
          </view>
        </view>
        <view
          v-for="entry in lexicalEntries(row)"
          :key="entry.id"
          class="entry"
        >
          <text v-if="entry.summary || !entry.exactWriting || !entry.groups.length">
            {{ entryHeading(entry) }}
          </text>
          <text
            v-for="note in entry.revisionNotes"
            :key="note"
            class="note"
          >
            {{ note }}
          </text>
          <text
            v-if="entry.status === 'disputed'"
            class="note"
          >
            词条有分歧
          </text>
          <text
            v-if="!entry.groups.length"
            class="note"
          >
            {{ missingEntryReading(entry) }}
          </text>
          <view
            v-for="group in entry.groups"
            :key="group.key"
            class="reading"
          >
            <view
              v-if="group.selection?.inferred"
              class="reading__inferred"
            >
              <text class="citation__romanization">
                {{ group.selection.spelling }}
              </text>
              <text class="character__title">
                {{ row.character }}
              </text>
              <ReadingStratumBadge
                :stratum="group.marks?.[0] || group.stratum"
                inferred
              />
              <text class="note">
                {{ citationPlace(group) }} · 据{{ evidencePoint(group.variant) }}
              </text>
            </view>
            <EntryPhoneticGroup
              v-else
              ref="readings"
              :group="group"
              :tts-payload="group.stratumConflict ? null
                : citation(row.character, group.variant, entry)"
              :has-evidence="Boolean(group.variant.sources?.length)"
            >
              <template #evidence>
                <text
                  v-for="source in group.variant.sources"
                  :key="JSON.stringify([source.id, source.relation, source.citation])"
                  class="note"
                >
                  {{ [source.relation, source.citation].filter(Boolean).join(' · ') }}
                </text>
                <BaseButton
                  size="small"
                  variant="ghost"
                  text="查看词条来源"
                  @click="openLexicalEntry(entry, true)"
                />
              </template>
            </EntryPhoneticGroup>
          </view>
          <view class="links">
            <BaseButton
              size="small"
              variant="ghost"
              :text="entry.exactWriting && entry.status === 'reviewed' ? '读音与释义' : '查看词条'"
              @click="openLexicalEntry(entry)"
            />
            <BaseButton
              size="small"
              variant="ghost"
              text="录下我的字音"
              @click="recordCharacter(entry.id)"
            />
          </view>
          <view
            v-for="recording in accentRows(entry.recordings)"
            :key="recording.id"
            class="links"
          >
            <InlinePhonetic
              ref="readings"
              :recording-id="recording.id"
              :romanization="recordingCaption(recording)"
              size="sm"
            >
              <text>{{ recordingCaption(recording, false) }}</text>
              <ReadingStratumBadge
                v-if="recordingReadingLabel(recording)"
                :stratum="recordingReadingLabel(recording)"
              />
            </InlinePhonetic>
            <BaseButton
              size="small"
              variant="ghost"
              text="录音详情"
              @click="goRecordingDetail(recording.id)"
            />
          </view>
        </view>
      </view>
    </view>
    <SpeechSynthesizerSheet
      v-model:visible="previewOpen"
      :probe="!!sentenceCode"
      :text="form.text"
      :dialect-code="sentenceCode"
      :site="matchingSite(sentenceCode)"
      @availability="speechAvailable = $event"
    />
  </PageShell>
</template>

<script>
import PageShell from '@/components/PageShell.vue';
import BaseForm from '@/components/BaseForm.vue';
import BaseField from '@/components/BaseField.vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import { recordingReadingLabel } from '@/services/recordingReadingType';
import EmptyState from '@/components/EmptyState.vue';
import EntryPhoneticGroup from '@/components/lexicon/EntryPhoneticGroup.vue';
import InlinePhonetic from '@/components/lexicon/InlinePhonetic.vue';
import ReadingStratumBadge from '@/components/lexicon/ReadingStratumBadge.vue';
import ReadingTabs from '@/components/lexicon/ReadingTabs.vue';
import SpeechSynthesizerSheet from '@/components/lexicon/SpeechSynthesizerSheet.vue';
import { citationSpeechPayload, groupEntryPhonetics } from '@/utils/entryPhoneticGrouper';
import { CITY_DIALECT, getAccentVoices } from '@/services/citySpeech';
import { useDialectCapabilities } from '@/services/dialectCapabilities';
import { readCharacterBatches, takeAnnotation } from '@/services/characterLookup';
import { lookupCharacterReadings } from '@/services/entryRecording';
import { openWrittenForm } from '@/services/lexicon';
import { alternateSpelling } from '@/services/puxianSpelling';
import {
  goEntryDetail, goRecord, goRecordingDetail, openPage, ROUTES,
} from '@/services/navigation';
import { canonicalDialectCode, readingLocation } from '@/utils/dialectTree';
import { hanCharacters } from '@/utils/pronunciationAlignment';
import { sameReadingKey } from '@/utils/lexicalReadings';
import { readingRoot, resolveRegionalReading } from '@/utils/regionalReadings';
import { languageLabel, readingPlace } from '@/utils/readingContext';
import { entryRegisterRows, inheritReadingRegisters } from '@/utils/readingRegisterEvidence';
import { readingMarks } from '@/utils/wordRegister';
import {
  accentRank, orderByAccent, primaryAccent, refreshReadingAccent,
} from '@/utils/readingPreference';

export default {
  components: {
    PageShell,
    BaseForm,
    BaseField,
    BaseButton,
    BaseLoading,
    EmptyState,
    EntryPhoneticGroup,
    ReadingStratumBadge,
    ReadingTabs,
    InlinePhonetic,
    SpeechSynthesizerSheet,
  },
  setup() { return { caps: useDialectCapabilities() }; },
  data() {
    return {
      searchRoute: ROUTES.search,
      form: { text: '' },
      initialQuery: '',
      requestedAccent: '',
      selectedLanguage: '',
      previewOpen: false,
      speechAvailable: false,
      voices: [],
      rules: {
        text: [{
          validator: (value) => Boolean(value?.trim()) && Array.from(value).length <= 120,
          message: '请输入 1 至 120 个字符',
        }],
      },
      rows: [],
      openCitations: {},
      showOtherAccents: false,
      loading: false,
      error: false,
      version: 0,
    };
  },
  computed: {
    readingAccent() {
      if (!this.requestedAccent) return primaryAccent();
      return { qualified_code: this.requestedAccent, name: this.requestedAccent.split('.').pop() };
    },
    readingAccentLabel() {
      return readingLocation(this.readingAccent) || '';
    },
    accentEvidence() {
      return this.rows.flatMap((row) => [
        ...(row.character_readings || []),
        ...(row.entries || []).flatMap((entry) => [...entry.readings, ...entry.recordings]),
      ]);
    },
    languageTabs() {
      if (this.readingAccent) return [];
      const languages = new Map();
      this.accentEvidence.forEach(({ dialect }) => {
        const key = readingRoot(dialect);
        if (key && !languages.has(key)) {
          languages.set(key, {
            key, value: key, label: languageLabel(dialect), dialect,
          });
        }
      });
      return [...languages.values()];
    },
    languageScope() {
      if (this.languageTabs.length < 2) return null;
      const station = readingRoot(this.caps.dialect);
      return this.languageTabs.find(({ key }) => key === this.selectedLanguage)
        || this.languageTabs.find(({ key }) => key === station)
        || this.languageTabs[0];
    },
    displayRows() {
      return this.rows.map((row) => {
        const evidence = this.characterRegisterRows(row);
        const entries = evidence.entries.filter((entry) => {
          const sounds = [...entry.readings, ...entry.recordings];
          return !sounds.length || sounds.some(({ dialect }) => this.inLanguage(dialect));
        });
        const citations = this.readingGroups(row.character, evidence.citations);
        const outsideLanguage = this.languageScope && !entries.length && !citations.length
          && (evidence.entries.length || evidence.citations.length);
        return {
          ...row, entries, citations, outsideLanguage,
        };
      });
    },
    canCompareAccents() { return this.caps.hasAccents; },
    hasOtherAccents() {
      return Boolean(this.readingAccentLabel) && this.accentEvidence.some(({ dialect }) => (
        dialect && !accentRank(dialect, this.readingAccent)
      ));
    },
    sentenceCode() {
      if (!this.rows.length || !this.caps.hasTtsVoices || hanCharacters(this.form.text).length < 2) return '';
      const code = this.readingAccent?.qualified_code || this.caps.dialect?.qualified_code;
      if (code === CITY_DIALECT && this.caps.hasCityTts) return code;
      if (this.matchingSite(code)?.styles?.includes('connected')) return code;
      // Without a selected point, show the model name before a listener chooses playback.
      if (!this.readingAccent && this.caps.hasCityTts) return CITY_DIALECT;
      return '';
    },
  },
  watch: {
    'caps.hasAccentTts': {
      immediate: true,
      async handler(enabled) {
        this.voices = [];
        if (!enabled) return;
        try {
          const { sites } = await getAccentVoices();
          if (this.caps.hasAccentTts && Array.isArray(sites)) this.voices = sites;
        } catch { /* Keep the attested text and public recordings available. */ }
      },
    },
    'form.text': function clearPreviousLookup() {
      this.previewOpen = false;
      this.version += 1;
      this.rows = [];
      this.openCitations = {};
      this.showOtherAccents = false;
      this.selectedLanguage = '';
      this.loading = false;
      this.error = false;
    },
  },
  onLoad(options = {}) {
    let text = typeof options.text === 'string' ? options.text : '';
    let dialect = typeof options.dialect === 'string' ? options.dialect : '';
    // #ifdef MP-WEIXIN
    try { text = decodeURIComponent(text); } catch { /* Preserve literal percent signs. */ }
    try { dialect = decodeURIComponent(dialect); } catch { /* Preserve literal percent signs. */ }
    // #endif
    this.requestedAccent = canonicalDialectCode(dialect.trim());
    this.form.text = text;
    const fromSearch = takeAnnotation(text);
    if ((fromSearch && Array.from(text).length <= 120)
      || (text.length <= 64 && [...text].length <= 32 && hanCharacters(text).join('') === text)) {
      this.initialQuery = text;
    }
  },
  async onReady() {
    const text = this.initialQuery;
    this.initialQuery = '';
    if (!text) return;
    await this.$nextTick();
    if (this.$refs.form && this.form.text === text && !this.loading) await this.lookup();
  },
  onShow() { refreshReadingAccent(); },
  onHide() { this.stopReadingPlayback(); },
  beforeUnmount() { this.version += 1; },
  methods: {
    goRecordingDetail,
    recordCharacter(entryId) { goRecord({ entry_id: entryId }); },
    canRecordMissingCharacter(row) {
      return !row.outsideLanguage
        && !row.entries.length
        && !row.character_readings?.length
        && row.kind !== 'separator'
        && row.kind !== 'other'
        && hanCharacters(row.character).length > 0;
    },
    recordMissingCharacter() {
      this.stopReadingPlayback();
      goRecord();
    },
    entryHeading(entry) {
      const writing = entry.exactWriting && entry.groups.length ? '' : entry.writings.join('、');
      return [writing, entry.summary].filter(Boolean).join(' · ');
    },
    recordingReadingLabel,
    recordingCaption(recording, full = true) {
      const label = recordingReadingLabel(recording);
      const source = label && (full ? `投稿标注 ${label}` : '投稿标注');
      return ['听词条录音', this.readingPoint(recording), source].filter(Boolean).join(' · ');
    },
    stopReadingPlayback() {
      this.previewOpen = false;
      [this.$refs.readings].flat().forEach((item) => item?.stopPlayback?.());
    },
    chooseLanguage(key) {
      this.stopReadingPlayback();
      this.selectedLanguage = key;
    },
    inLanguage(dialect) {
      const root = readingRoot(dialect);
      return !this.languageScope || !root || root === this.languageScope.key;
    },
    readingPoint(item) {
      const local = this.readingAccent || this.languageScope?.dialect;
      return readingPlace(item.dialect, item.district || '口音待补', local);
    },
    evidencePoint(item) { return this.readingPoint(item) || languageLabel(item.dialect); },
    citationPlace(group) {
      const { selection, variant } = group;
      return selection?.inferred ? this.readingPoint({
        dialect: selection.dialect, district: selection.region,
      }) : this.readingPoint(variant);
    },
    accentRows(rows = []) {
      const sorted = orderByAccent(rows, this.readingAccent);
      if (this.showOtherAccents) return sorted;
      if (this.requestedAccent) {
        return sorted.filter(({ dialect }) => accentRank(dialect, this.readingAccent) === 3);
      }
      if (!this.readingAccentLabel) return sorted.filter(({ dialect }) => this.inLanguage(dialect));
      return sorted.filter(({ dialect }) => !dialect || accentRank(dialect, this.readingAccent));
    },
    missingCitation(row) {
      return this.readingAccentLabel && row.character_readings?.length
        && !row.citations.length;
    },
    missingEntryReading(entry) {
      return entry.readings.length && this.readingAccentLabel
        ? `${this.readingAccentLabel}暂无词条读音` : '尚无公开读音标注';
    },
    openAccents() {
      const left = this.readingAccentLabel ? this.readingAccent.qualified_code : undefined;
      openPage(ROUTES.accents, { left });
    },
    citationOpen(index, group) { return Boolean(this.openCitations[index]?.[group.key]); },
    toggleCitation(index, group) {
      if (!group.evidence.length) return;
      const state = this.openCitations[index] || {};
      this.openCitations[index] = { ...state, [group.key]: !state[group.key] };
    },
    characterRegisterRows({ character, character_readings: citations = [], entries = [] }) {
      const references = citations.map((variant) => ({
        writing: character,
        variant,
        readingOnly: true,
        reviewedRegister: Boolean(variant.reading_type_evidence),
      }));
      const lexical = entries.flatMap((entry) => entryRegisterRows({
        ...entry, display_writing: character,
      }, entry.readings));
      const rows = [...references, ...lexical];
      const byVariant = new Map(inheritReadingRegisters(rows).map(({ variant }, index) => (
        [rows[index].variant, variant]
      )));
      return {
        citations: citations.map((variant) => byVariant.get(variant) || variant),
        entries: entries.map((entry) => ({
          ...entry,
          readings: entry.readings.map((variant) => byVariant.get(variant) || variant),
        })),
      };
    },
    readingGroups(writing, readings = [], questionable = false) {
      const variants = orderByAccent(readings, this.readingAccent);
      const entry = { display_writing: writing, pronunciation_variants: variants };
      const groups = new Map();
      groupEntryPhonetics(entry).forEach((group, index) => {
        const { variant } = group;
        const reading = variant.base_romanization || variant.romanization || variant.pinyin;
        const annotated = { ...variant, stratum: group.stratum };
        const key = JSON.stringify(sameReadingKey({ entry, variant: annotated, reading }, index));
        const previous = groups.get(key);
        if (!previous) {
          groups.set(key, { ...group, soundKey: key, variant: { ...variant } });
          return;
        }
        groups.set(key, this.mergeReadingEvidence(previous, group));
      });
      return this.regionalGroups([...groups.values()], questionable).map((group) => {
        const { variant, stratum, stratumConflict } = group;
        const inferred = group.selection?.inferred;
        const alternative = inferred ? null : alternateSpelling(writing, variant);
        const defaultSpelling = variant.plan_romanization;
        return {
          ...group,
          alternative,
          spelling: inferred ? group.selection.spelling : (alternative?.text || defaultSpelling),
          marks: readingMarks(writing, variant, stratum, stratumConflict),
          evidence: [...new Set([
            group.stratumEvidence,
            inferred ? `据${this.evidencePoint(variant)}推读` : '',
            alternative?.text && defaultSpelling ? `默认拼音 ${defaultSpelling}` : '',
            ...((variant.sources || []).map(({ relation, citation }) => (
              [relation, citation].filter(Boolean).join(' · ')
            ))),
          ].filter(Boolean))],
        };
      });
    },
    regionalGroups(groups, questionable) {
      const visible = new Set(this.accentRows(groups.map(({ variant }) => variant)));
      const local = groups.filter(({ variant }) => visible.has(variant));
      if (!this.readingAccentLabel || this.requestedAccent || this.showOtherAccents
        || local.some(({ variant }) => accentRank(variant.dialect, this.readingAccent) === 3)) {
        return local;
      }

      const branch = readingRoot(this.readingAccent);
      if (!branch) return local;
      const families = new Map();
      groups.forEach((group) => {
        const { variant, stratum, stratumConflict } = group;
        const point = canonicalDialectCode(variant.dialect?.qualified_code);
        if (!(point === branch || point.startsWith(`${branch}.`))
          || stratumConflict || variant.status === 'disputed') return;
        const family = families.get(stratum) || [];
        families.set(stratum, [...family, { ...group, dialect: variant.dialect, questionable }]);
      });
      if (!families.size) return local;
      const unspecified = local.filter(({ variant }) => !variant.dialect);
      return [...unspecified, ...Array.from(families.values()).flatMap((family) => {
        const selection = resolveRegionalReading(family, this.readingAccent);
        if (selection.inferred) return [{ ...selection.source, selection }];
        const point = canonicalDialectCode(selection.dialect.qualified_code);
        return family.filter(
          ({ dialect }) => canonicalDialectCode(dialect.qualified_code) === point,
        );
      })];
    },
    mergeReadingEvidence(previous, group) {
      const sources = [...(previous.variant.sources || []), ...(group.variant.sources || [])];
      const unique = [...new Map(sources.map((source) => (
        [JSON.stringify([source.id, source.relation, source.citation]), source]
      ))).values()];
      const stratumEvidence = [...new Set(
        [previous.stratumEvidence, group.stratumEvidence].filter(Boolean),
      )].join(' · ');
      return { ...previous, variant: { ...previous.variant, sources: unique }, stratumEvidence };
    },
    lexicalEntries(row) {
      const cards = new Map();
      row.entries.forEach((entry) => {
        const exactWriting = entry.writings.length === 1 && entry.writings[0] === row.character;
        const questionable = !exactWriting || entry.revision?.questionable;
        const groups = this.readingGroups(row.character, entry.readings, questionable);
        const known = groups.length && groups.every(({ variant }) => (
          variant.dialect?.qualified_code && (variant.ipa || variant.plan_romanization)
          && variant.status === 'reviewed'
        ));
        const key = exactWriting && known && entry.status === 'reviewed'
          ? JSON.stringify(groups.map(({ soundKey }) => soundKey).sort()) : entry.id;
        const { revision } = entry;
        const revisionNotes = [
          revision?.corrected ? `修订正字「${revision.corrected_form}」` : '',
          ...(revision?.questionable ? revision.labels.filter((label) => label !== '正字修订') : []),
        ].filter(Boolean);
        const card = cards.get(key);
        if (!card) {
          cards.set(key, {
            ...entry, groups, exactWriting, revisionNotes, recordings: [...entry.recordings],
          });
          return;
        }
        card.groups = card.groups.map((existing) => {
          const group = groups.find(({ soundKey }) => soundKey === existing.soundKey);
          return this.mergeReadingEvidence(existing, group);
        });
        card.hasMergedEntries = true;
        card.revisionNotes = [...new Set([...card.revisionNotes, ...revisionNotes])];
        const recordings = [...card.recordings, ...entry.recordings];
        card.recordings = [...new Map(
          recordings.map((recording) => [recording.id, recording]),
        ).values()];
      });
      return [...cards.values()];
    },
    openLexicalEntry(entry, basis = false) {
      if (basis && !entry.hasMergedEntries) return this.openSources(entry.id);
      if (entry.exactWriting && entry.status === 'reviewed') {
        const variant = entry.groups[0]?.variant;
        return openWrittenForm(entry.writings[0], {
          entry: entry.id, reading: variant?.id, point: variant?.dialect?.id, basis,
        });
      }
      if (basis) return this.openSources(entry.id);
      return goEntryDetail(entry.id);
    },
    matchingSite(code) {
      if (!this.caps.hasAccentTts) return null;
      return this.voices.find((site) => site.dialect_code === code) || null;
    },
    citation(text, reading, entry) {
      const dialect = reading.dialect?.qualified_code;
      if (!this.caps.hasTtsVoices || !dialect || !reading.ipa || reading.status === 'disputed'
        || reading.ipa_context !== 'citation') return null;
      const site = this.matchingSite(dialect);
      if (dialect === CITY_DIALECT ? !this.caps.hasCityTts : !site) return null;
      // The independent character table has its own id space. Only a lexical
      // reading supplies a PronunciationVariant for the public book check.
      if (entry && dialect === CITY_DIALECT && reading.plan_version) {
        if (!entry.exactWriting || entry.revision?.questionable) return null;
        return citationSpeechPayload(reading, text, dialect);
      }
      return {
        text, dialect, site, ipa: reading.ipa, style: 'citation',
      };
    },
    openSources(id) { openPage(ROUTES.entryReview, { entry_id: id }); },
    missingLabel(kind) {
      if (kind === 'separator') return '标点或空白，无单字读音';
      if (kind === 'other') return '非汉字，未查读音';
      return '尚无这个字的公开词条';
    },
    async lookup() {
      const { text } = this.form;
      if (this.loading || (await this.$refs.form.validate()) !== true) return;
      if (this.loading || this.form.text !== text) return;
      const version = this.version + 1;
      this.version = version;
      this.loading = true;
      this.error = false;
      this.rows = [];
      this.openCitations = {};
      try {
        const current = () => version === this.version;
        const rows = await readCharacterBatches(text, lookupCharacterReadings, current);
        if (version === this.version) this.rows = rows;
      } catch {
        if (version === this.version) this.error = true;
      } finally {
        if (version === this.version) this.loading = false;
      }
    },
  },
};
</script>

<style scoped>
.lookup, .character, .entry, .reading { display: grid; gap: var(--space-3); min-width: 0; }
.lookup { max-width: 700px; margin: 0 auto; padding: var(--space-4); }
.character {
  padding: var(--space-4);
  background: var(--surface-color);
  border-radius: var(--radius-lg);
  overflow-wrap: anywhere;
}
.character__title { font-size: var(--font-size-xl); font-weight: 700; }
.citation-grid { display: flex; gap: var(--space-2); flex-wrap: wrap; }
.citation {
  display: grid;
  gap: var(--space-1);
  align-content: start;
  justify-items: center;
  min-width: 0;
  max-width: 100%;
  padding: var(--space-2);
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
}
.citation__row { display: flex; align-items: center; gap: var(--space-1); }
.citation__display { display: grid; justify-items: center; min-width: 0; gap: var(--space-1); }
.citation__display--interactive { cursor: pointer; border-radius: var(--radius-sm); }
.citation__display--interactive:focus-visible { outline: 2px solid var(--accent-color); }
.citation__romanization { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; }
.reading__inferred { display: grid; justify-items: start; gap: var(--space-1); }
.citation__evidence {
  display: grid;
  width: 100%;
  gap: var(--space-1);
  margin-top: var(--space-1);
  padding-top: var(--space-1);
  border-top: 1px solid var(--border-color);
}
.entry, .reading { border-top: 1px solid var(--border-color); padding-top: var(--space-3); }
.links { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.note { color: var(--text-secondary-color); font-size: var(--font-size-sm); }
</style>
