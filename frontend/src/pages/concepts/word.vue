<template>
  <PageShell
    title="读音与释义"
    :back-fallback="browseRoute"
  >
    <ReadingTabs
      v-if="wordTabs.length > 1"
      id-prefix="written-form"
      label="同一概念的说法"
      :rows="wordTabs"
      :active-key="writing"
      @choose="chooseWriting"
    />
    <BaseLoading
      v-if="busy && !active"
      text="正在查读音…"
    />
    <EmptyState
      v-else-if="!active && !examples.length"
      title="这个写法暂时没有可读的词条"
      :action-text="failed ? '重试' : '返回查词'"
      @action="retry"
    />
    <view
      v-else
      class="word-page"
      :class="['word-page--font-' + fontSize, { 'word-page--comfort': isLargeReading }]"
    >
      <view
        id="word-head"
        class="word-head"
      >
        <view class="word-head__line">
          <ReaderText
            class="word-title"
            :text="writing"
            :tokens="heading?.tokens"
            :headword="writing"
            :entry-id="primaryRecord?.id"
          />
          <BaseButton
            v-if="writingLabel"
            class="word-orthography"
            size="small"
            variant="ghost"
            :text="writingLabel"
            :aria-label="'查看' + primaryRecord.writing + '的异写对照'"
            @click="openOriginal(primaryRecord)"
          />
          <view class="word-place">
            <BaseButton
              v-if="showSynthesizer && speechAvailable"
              size="small"
              variant="ghost"
              toolbar
              icon="voice-synthetic"
              aria-label="合成试读"
              title="合成试读"
              @click="speechOpen = true"
            />
          </view>
        </view>
        <CulturalMediaFigure
          v-if="concept?.media?.url"
          :media="concept.media"
          variant="inline"
        />
        <ReadingLanguages
          :nav="navigatorState"
          id-prefix="word-language"
          @choose="choose"
        />
        <ReadingTabs
          :rows="readingTabs"
          :active-key="directoryKey"
          id-prefix="word-reading"
          label="选择释义与读音"
          panel-id="word-reading-panel"
          @choose="choose"
        />
        <text
          v-if="active?.readingOnly && currentMeanings.length"
          class="word-caption"
        >
          此处仅收字音。以下释义参照同音词条。
        </text>
        <view
          v-if="currentMeanings.length > 1 || (currentMeanings.length && active?.readingOnly)"
          class="word-directory"
          role="group"
          aria-label="同读音的不同义项"
        >
          <BaseButton
            v-for="item in visibleMeanings"
            :key="item.family.key"
            class="word-directory__sense"
            variant="text"
            block
            :aria-pressed="item.selected"
            @click="choose(item.family.lead)"
          >
            <view class="word-directory__label">
              <text class="word-directory__number">
                {{ item.number }}
              </text>
              <text>{{ item.label || '查看用例' }}</text>
            </view>
          </BaseButton>
          <BaseButton
            v-if="currentMeanings.length > 3"
            size="small"
            variant="text"
            :expanded="expandedDirectory === directoryKey"
            :text="expandedDirectory === directoryKey
              ? '收起义项' : '全部 ' + currentMeanings.length + ' 个义项'"
            @click="expandedDirectory = expandedDirectory === directoryKey ? null : directoryKey"
          />
        </view>
        <BaseButton
          v-if="more"
          class="word-reading-more"
          size="small"
          variant="text"
          :loading="busy"
          :text="failed ? '重试加载' : '加载更多读音'"
          @click="load(more)"
        />
        <text
          v-if="activePlace && missingAccent && !activeFamily?.selection.inferred"
          class="word-caption"
        >
          {{ preferredPlace }}未收录，以下为{{ activePlace }}读音。
        </text>
        <BaseButton
          v-if="active?.variant"
          class="word-regions"
          size="small"
          variant="ghost"
          icon="location"
          :text="showRegions ? '收起各地读音' : '各地读音'"
          :aria-expanded="String(showRegions)"
          @click="showRegions = !showRegions"
        />
        <text
          v-if="showRegions && activeFamily?.members.length === 1"
          class="word-caption"
        >
          {{ activePlace }} · 仅收录这一处原读
        </text>
        <ReadingSeries
          v-if="active"
          ref="readingSeries"
          :hide-points="!showRegions"
          :family="activeFamily"
          :active-key="active.key"
          :show-projection="readingTabs.length < 2"
          :context-dialect="contextDialect"
          @choose="choose($event, true)"
        />
        <BaseButton
          v-if="activeFamily?.selection.speech || activeFamily?.preview"
          class="word-projection-toggle"
          size="small"
          variant="ghost"
          :text="activeFamily.preview
            ? '切回' + activeFamily.preview.dialect.name + '推读'
            : '查看' + activeFamily.lead.dialect.name + '原读'"
          @click="toggleProjection"
        />
        <view
          v-if="activeFamily?.mandarin"
          class="word-standard"
        >
          <text>普通话</text>
          <text class="word-standard__sound">
            {{ activeFamily.mandarin }}
          </text>
        </view>
        <ReadingFamilyAtlas
          v-if="showRegions && active"
          ref="atlas"
          expanded
          :family="activeFamily"
          :active-key="active.key"
          @choose="choose($event, true)"
          @request-record="recordAccent"
        />
        <view
          v-if="active"
          id="word-reading-panel"
          :role="readingTabs.length > 1 ? 'tabpanel' : undefined"
          :aria-labelledby="activeReadingTab"
          class="word-reading-panel"
        >
          <view
            v-if="showReadingActions"
            class="word-reading-panel__actions"
          >
            <PuxianSpellingToggle
              :writing="writing"
              :variants="spellingVariants"
            />
            <BaseButton
              v-if="detailDialect && caps.hasReadingScheme"
              size="small"
              variant="ghost"
              text="查看拼音方案"
              @click="openReadingScheme"
            />
          </view>
          <view
            v-for="card in phoneticCards"
            :key="card.key"
            class="word-reading-card"
          >
            <EntryPhoneticGroup
              ref="phoneticPlayers"
              :group="card"
              :context-dialect="contextDialect"
              :tts-payload="readingSpeech(card)"
              :max-senses="sensesCollapsed(card) ? senseLimit(card) : 0"
              hide-writing
              defer-phonetics
            >
              <template #supporting-forms>
                <RegisterSuggestion
                  v-if="caps.hasCorrections && card.canSuggestRegister"
                  :key="card.variant.id"
                  :group="card"
                  :drafts="registerDrafts"
                />
                <view
                  v-for="form in visibleOtherForms(card)"
                  :key="form.key"
                  class="word-sound"
                >
                  <text class="word-caption">
                    {{ form.label }}音标
                  </text>
                  <InlinePhonetic
                    :ipa="form.ipa"
                    source-type="muted"
                    size="sm"
                  />
                  <text v-if="form.meanings.length && form.meanings.length < card.senses.length">
                    释义 {{ form.meanings.join('、') }}
                  </text>
                </view>
                <BaseButton
                  v-if="canToggleForms(card)"
                  class="word-disclosure"
                  variant="text"
                  size="small"
                  shape="rectangle"
                  :text="formsToggleText(card)"
                  :expanded="!formsCollapsed(card)"
                  :aria-expanded="String(!formsCollapsed(card))"
                  @click="toggleForms(card.key)"
                />
              </template>
              <template #sense="{ sense, displayGloss }">
                <view class="word-meaning expression-sense">
                  <view class="word-meaning__line">
                    <ReadingDoubt v-if="sense.readingUncertain" />
                    <text
                      v-if="card.senses.length > 1 && !oneGloss(card)"
                      class="word-number"
                    >
                      {{ sense.sense_number }}
                    </text>
                    <view class="word-meaning__body">
                      <view
                        v-if="sense.revision?.corrected || sense.revision?.questionable"
                        class="word-revision"
                      >
                        <text v-if="sense.revision.corrected">
                          {{ correctedSpelling(sense.revision) }}
                        </text>
                        <text v-if="sense.revision.questionable">
                          {{ revisionWarning(sense.revision) }}
                        </text>
                      </view>
                      <BaseButton
                        v-if="sense.supplementary"
                        class="word-passage"
                        variant="text"
                        size="small"
                        shape="rectangle"
                        :text="shownPassages.includes(sense.key) ? '收起原文' : '展开原文与例句'"
                        :aria-expanded="String(shownPassages.includes(sense.key))"
                        @click="togglePassage(sense.key)"
                      />
                      <ReaderText
                        v-if="displayGloss && showSense(sense)"
                        class="word-meaning__text"
                        :text="sense.readingUncertain ? sense.gloss : displayGloss"
                        :tokens="sense.readingUncertain || displayGloss === sense.gloss
                          ? sense.tokens : []"
                        :entry-id="sense.entryId"
                        :headword="writing"
                      />
                      <text
                        v-if="!displayGloss && !sense.examples.length"
                        class="word-caption"
                      >
                        {{ sense.readingOnly ? '仅收字音' : '释义待补充' }}
                      </text>
                      <text
                        v-if="sense.note && !sense.readingOnly"
                        class="word-caption"
                      >
                        {{ sense.note }}
                      </text>
                      <text
                        v-if="showOriginals && sense.sourceLine"
                        class="word-caption"
                      >
                        {{ sense.sourceLine }}
                      </text>
                      <SenseExamples
                        v-if="showSense(sense)"
                        :examples="sense.examples"
                        :compounds="sense.compounds"
                        :entry-id="sense.entryId"
                        :headword="writing"
                        compact
                      />
                    </view>
                  </view>
                </view>
              </template>
            </EntryPhoneticGroup>
            <BaseButton
              v-if="canToggleSenses(card)"
              class="word-disclosure"
              variant="text"
              size="small"
              shape="rectangle"
              :text="sensesToggleText(card)"
              :expanded="!sensesCollapsed(card)"
              :aria-expanded="String(!sensesCollapsed(card))"
              @click="toggleSenses(card.key)"
            />
          </view>
          <text
            v-if="!active.recordings.length && !activeFamily?.selection.speech"
            class="word-caption"
          >
            暂无此读音的真人录音
          </text>
          <view
            v-if="primaryRecord?.id"
            class="word-quick-follow"
          >
            <BaseButton
              size="small"
              variant="ghost"
              icon="microphone"
              text="我们村说法不同？录一条"
              @click="quickRecordVariant"
            />
          </view>
        </view>
        <view
          v-if="currentDirectory?.references.length && currentMeanings.length"
          class="word-references"
        >
          <BaseButton
            v-for="ref in currentDirectory.references"
            :key="ref.key"
            variant="text"
            size="small"
            :text="'同音字证 · ' + (ref.lead.meanings[0]?.sourceLine || '仅收字音')"
            @click="choose(ref.lead, true)"
          />
        </view>
        <view
          v-for="item in selectedMeanings"
          :key="item.family.key"
        >
          <BaseButton
            v-if="item.family !== activeFamily"
            variant="text"
            size="small"
            text="返回主释义"
            @click="choose(item.family.lead)"
          />
          <BaseButton
            v-for="alt in item.otherSources"
            :key="alt.key"
            variant="text"
            size="small"
            :text="'同释原文 · ' + (alt.lead.meanings[0]?.sourceLine || '查看出处')"
            @click="choose(alt.lead, true)"
          />
        </view>
        <AccentRecordings
          v-if="separateRecordings.length"
          ref="players"
          :key="active.key"
          :recordings="separateRecordings"
          :label="activePlace"
        />
        <ExampleAttestations
          v-if="examples.length"
          :writing="writing"
          :examples="examples"
        />
        <SpeechSynthesizerSheet
          v-model:visible="speechOpen"
          :probe="showSynthesizer"
          :text="writing"
          :dialect-code="synthesisDialect"
          :expected-ipa="expectedIpa"
          @availability="speechAvailable = $event"
        />
        <view
          v-if="links.length || otherUses"
          class="word-concepts"
        >
          <BaseButton
            v-for="item in links"
            :key="item.id"
            variant="text"
            shape="rectangle"
            size="small"
            :text="item.title"
            @click="openRelated(item)"
          />
          <BaseButton
            v-if="otherUses"
            size="small"
            shape="rectangle"
            variant="text"
            text="查看全部释义 ›"
            @click="showAll"
          />
        </view>
      </view>

      <view
        v-if="active"
        class="word-records"
      >
        <BaseButton
          size="small"
          variant="ghost"
          icon="book-open"
          toolbar
          title="来源记录"
          :aria-label="active.originals.length > 1 && showOriginals ? '收起来源记录' : '查看来源记录'"
          :aria-expanded="active.originals.length > 1 ? String(showOriginals) : undefined"
          @click="chooseOriginal"
        />
        <BaseButton
          v-if="canCompareAccents"
          size="small"
          variant="text"
          icon="swap"
          text="两地口音对比"
          @click="openAccents"
        />
        <!-- #ifdef MP-WEIXIN || MP-XHS -->
        <LexiconPoster
          v-if="canMakePoster"
          :id="posterEntryId"
          :key="[posterEntryId, posterReadingId].join('-')"
          kind="entry"
          :reading="posterReadingId"
        />
        <!-- #endif -->
        <BaseButton
          v-if="showPreviewCard"
          size="small"
          variant="ghost"
          icon="image"
          toolbar
          aria-label="看词卡"
          title="看词卡"
          @click="previewCard"
        />
        <view
          v-if="showOriginals"
          class="word-originals"
        >
          <BaseButton
            v-for="(record, index) in active.originals"
            :key="record.key"
            size="small"
            variant="text"
            :text="record.title || (activePlace + '记录 ' + (index + 1))"
            @click="openOriginal(record)"
          />
        </view>
      </view>
    </view>
  </PageShell>
</template>

<script>
import { writingHint } from '@/utils/orthography';
import ReadingDoubt from '@/components/lexicon/ReadingDoubt.vue';
import { ref } from 'vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import PageShell from '@/components/PageShell.vue';
import SenseExamples from '@/components/SenseExamples.vue';
import AccentRecordings from '@/components/lexicon/AccentRecordings.vue';
import CulturalMediaFigure from '@/components/lexicon/CulturalMediaFigure.vue';
import ExampleAttestations from '@/components/lexicon/ExampleAttestations.vue';
import EntryPhoneticGroup from '@/components/lexicon/EntryPhoneticGroup.vue';
import InlinePhonetic from '@/components/lexicon/InlinePhonetic.vue';
import SpeechSynthesizerSheet from '@/components/lexicon/SpeechSynthesizerSheet.vue';
import { useDialectCapabilities } from '@/services/dialectCapabilities';
import { useReadingComfort } from '@/composables/useReadingComfort';
import { CITY_DIALECT } from '@/services/citySpeech';
import {
  citationSpeechPayload, groupEntryPhonetics, readingStratumOf, sameRecordingDialect,
} from '@/utils/entryPhoneticGrouper';
import ReadingSeries from '@/components/lexicon/ReadingSeries.vue';
import ReadingFamilyAtlas from '@/components/lexicon/ReadingFamilyAtlas.vue';
import ReadingLanguages from '@/components/lexicon/ReadingLanguages.vue';
import {
  linkedFamily, pinSource, readingFamilies, readingNavigator,
} from '@/utils/readingFamilies';
import { hasSourceSense } from '@/utils/senseIdentity';
import { selectionPriority } from '@/utils/regionalReadings';
import ReadingTabs from '@/components/lexicon/ReadingTabs.vue';
import PuxianSpellingToggle, { canUsePuxianBuc } from '@/components/lexicon/PuxianSpellingToggle.vue';
import readingDirectory from '@/utils/readingDirectory';
import readingTab, { meaningTab } from '@/components/lexicon/readingTab';
import { writingTabs } from '@/services/writingTabs';
import replaceReadingLink from '@/services/readingSelectionLink';
import { hanCharacters } from '@/utils/pronunciationAlignment';
import ReaderText from '@/components/lexicon/ReaderText.vue';
import { chooseSound, correctedSpelling, wordReadings } from '@/components/lexicon/wordPresentation';
import { requireAuth } from '@/services/authGuard';
import {
  goRecord, openPage, pageUrl, ROUTES,
} from '@/services/navigation';
import {
  LEXICON_ROUTE, listWrittenForms, indexReaderItems, openConcept,
} from '@/services/lexicon';
import { primaryAccent, refreshReadingAccent } from '@/utils/readingPreference';
import { readingPlace } from '@/utils/readingContext';
import { writtenFormSense, writtenFormShare } from '@/services/contentShare';
import { showWechatShareMenu } from '@/services/pageShare';
import { isWechatMiniProgram } from '@/services/platform';
// #ifdef MP-WEIXIN || MP-XHS
import LexiconPoster from '@/components/lexicon/LexiconPoster.vue';
import { eligibleEntry } from '@/services/lexiconPoster';
import { canUseMiniPosterCanvas } from '@/utils/miniPosterCanvas';
// #endif
import RegisterSuggestion from './components/RegisterSuggestion.vue';

function comparableIpa(value) {
  return (value || '').normalize('NFC').replace(/(^|[0-9\s])[ǾØ]/gu, '$1').replace(/\s+/gu, '');
}

function groupsAudio(sound, uniqueReading) {
  if (!sound.variant || sound.disputed
    || sound.forms.length > 1 || !uniqueReading) return [];
  return sound.recordings.filter((row) => row.link_role === 'primary'
    && row.recording_type === 'word'
    && (!row.reading_type || row.reading_type === 'unknown'
      || row.reading_type === readingStratumOf(sound.variant)));
}

function positive(value) {
  return /^[1-9][0-9]*$/.test(value) && Number.isSafeInteger(Number(value)) ? Number(value) : null;
}

function decodeWriting(value) {
  if (typeof value !== 'string') return '';
  try {
    const writing = /%[A-F0-9]{2}/iu.test(value) ? decodeURIComponent(value) : value;
    return Array.from(writing).length <= 160 ? writing.trim() : '';
  } catch { return ''; }
}

function knownDialect(value) {
  const code = decodeWriting(value);
  return /^[\p{Script=Han}A-Za-z0-9_-]+(?:\.[\p{Script=Han}A-Za-z0-9_-]+)*$/u.test(code)
    ? code : '';
}

export default {
  components: {
    BaseButton,
    BaseLoading,
    AccentRecordings,
    CulturalMediaFigure,
    EmptyState,
    PageShell,
    ExampleAttestations,
    EntryPhoneticGroup,
    InlinePhonetic,
    // #ifdef MP-WEIXIN || MP-XHS
    LexiconPoster,
    // #endif
    SpeechSynthesizerSheet,
    ReaderText,
    ReadingDoubt,
    ReadingTabs,
    ReadingSeries,
    ReadingLanguages,
    ReadingFamilyAtlas,
    PuxianSpellingToggle,
    RegisterSuggestion,
    SenseExamples,
  },
  setup() {
    const detailDialect = ref('');
    const { fontSize, isLargeReading } = useReadingComfort();
    return {
      detailDialect,
      fontSize,
      isLargeReading,
      caps: useDialectCapabilities(detailDialect),
      browseCaps: useDialectCapabilities(),
    };
  },
  data() {
    return {
      browseRoute: LEXICON_ROUTE,
      writing: '',
      wordTabs: [],
      conceptId: null,
      rankEntry: null,
      rankDialect: null,
      sharedReading: false,
      concept: null,
      otherUses: false,
      preferred: {},
      rows: [],
      senses: {},
      heading: null,
      examples: [],
      more: null,
      busy: false,
      failed: false,
      expandedDirectory: null,
      showRegions: false,
      showOriginals: false,
      speechOpen: false,
      speechAvailable: false,
      registerDrafts: new Map(),
      shownPassages: [],
      expandedForms: [],
      expandedSenses: [],
      requestId: 0,
    };
  },
  computed: {
    readingAccent: primaryAccent,
    preferredDialectId() {
      return this.sharedReading ? null : positive(this.readingAccent?.id);
    },
    singleHan() {
      return Array.from(this.writing).length === 1 && hanCharacters(this.writing).length === 1;
    },
    families() {
      const families = readingFamilies(this.sounds, this.readingAccent);
      const { reading, entry } = this.preferred;
      if (!reading) return families;
      return pinSource(families, (sound) => sound.originals.some((row) => (
        Number(row.reading) === reading && (!entry || Number(row.id) === entry)
      )));
    },
    navigatorState() {
      return readingNavigator(this.families, this.readingAccent, this.active?.key);
    },
    activeFamily() { return this.navigatorState.current; },
    contextDialect() {
      return this.navigatorState.choices.length > 1 ? this.active?.dialect : this.readingAccent;
    },
    activePlace() {
      return readingPlace(this.active?.dialect, this.active?.region, this.contextDialect);
    },
    directory() { return readingDirectory(this.navigatorState.families); },
    currentDirectory() {
      return this.directory.find(({ keys }) => keys.has(this.active?.key));
    },
    directoryKey() { return this.currentDirectory?.primary.key; },
    currentMeanings() {
      return (this.currentDirectory?.meanings || []).map((item, index) => ({
        ...item,
        number: index + 1,
        otherSources: item.alternatives.filter((other) => other !== this.activeFamily),
        selected: item.family === this.activeFamily
          || item.alternatives.includes(this.activeFamily),
      }));
    },
    selectedMeanings() { return this.currentMeanings.filter((row) => row.selected); },
    visibleMeanings() {
      return this.currentMeanings.filter((row) => row.selected || row.number <= 3
        || this.expandedDirectory === this.directoryKey);
    },
    readingTabs() {
      return this.directory.map(({ primary, meanings }) => {
        if (meanings.length < 2) return meaningTab(primary, this.contextDialect);
        const { lead, selection, key } = primary;
        return readingTab({
          ...lead,
          key,
          projection: selection,
          value: lead,
          local: this.contextDialect,
          familyTab: true,
        });
      });
    },
    activeReadingTab() {
      const index = this.readingTabs.findIndex(({ key }) => key === this.directoryKey);
      return this.readingTabs.length > 1 && index >= 0 ? `word-reading-${index}` : undefined;
    },
    sounds() {
      return wordReadings(this.rows, this.senses, this.readingAccent, { bySense: true });
    },
    active() {
      const {
        key, reading, point, dialect, sense, familyReading,
      } = this.preferred;
      if (key || reading || point || dialect) {
        return chooseSound(this.sounds, this.preferred);
      }
      const linked = familyReading && linkedFamily(this.families, familyReading, sense);
      if (linked) return linked.lead;
      const preferredFamily = this.families.find(({ lead, selection }) => (
        (lead.variant || lead.recordings.length) && selectionPriority(selection, this.readingAccent)
      ));
      const found = chooseSound(this.sounds, this.preferred);
      const family = this.families.find((item) => (
        item.members.some((row) => row.key === found?.key)
      ));
      if (hasSourceSense(found, sense)) return found;
      // A result card names an entry, not an accent. Keep that meaning
      // and let its family choose a local rendering before other homographs.
      const { entry } = this.preferred;
      if (entry && !sense && found?.originals.some((row) => Number(row.id) === entry)) {
        return family?.lead || found;
      }
      return preferredFamily?.lead || family?.lead || found;
    },
    canCompareAccents() {
      return Boolean(this.caps.hasAccents || this.browseCaps.hasAccents);
    },
    spellingVariants() {
      return this.navigatorState.families
        .flatMap(({ members }) => members)
        .filter((sound) => sound?.variant && !sound.questionable)
        .map((sound) => sound.variant);
    },
    showReadingActions() {
      return Boolean(
        (this.detailDialect && this.caps.hasReadingScheme)
        || canUsePuxianBuc(this.writing, this.spellingVariants),
      );
    },
    expectedIpa() {
      const variant = this.active?.variant;
      return this.singleHan && variant?.status === 'reviewed'
        && variant.ipa_context === 'citation' ? comparableIpa(variant.ipa) : '';
    },
    synthesisDialect() {
      return this.active?.dialect?.qualified_code || (!this.active && this.examples.length
        && this.browseCaps.hasCityTts ? CITY_DIALECT : '');
    },
    canSynthesize() {
      const code = this.synthesisDialect;
      if (!this.active) return Boolean(code);
      if (!code) return false;
      return code === CITY_DIALECT ? this.caps.hasCityTts : this.caps.hasAccentTts;
    },
    showSynthesizer() {
      if (!this.canSynthesize || this.activeFamily?.selection.inferred) return false;
      if (this.active && (!this.expectedIpa || this.active.recordings.length
        || this.active.disputed || this.active.questionable || this.active.stratumConflict
        || /待核|未核|跨书异注/u.test(this.active.variant?.plan_note || ''))) return false;
      return !this.phoneticCards.some((group) => this.readingSpeech(group));
    },
    missingAccent() {
      return this.preferredPlace && this.activePlace
        && this.preferredPlace !== this.activePlace
        && !this.preferred.key && !this.preferred.reading
        && !this.preferred.point && !this.preferred.dialect
        && !this.activeFamily?.members.some((sound) => (
          sound.accentPriority && (sound.variant || sound.recordings.length)
        ));
    },
    preferredPlace() { return readingPlace(this.readingAccent); },
    wordCard() { return writtenFormShare(this)?.imageUrl || ''; },
    writingLabel() { return writingHint(this.primaryRecord); },
    posterEntryId() {
      const id = Number(this.primaryRecord?.id);
      return Number.isSafeInteger(id) && id > 0 ? id : 0;
    },
    posterReadingId() {
      const id = Number(this.primaryRecord?.reading);
      return Number.isSafeInteger(id) && id > 0 ? id : 0;
    },
    // #ifdef MP-WEIXIN || MP-XHS
    canMakePoster() {
      if (!canUseMiniPosterCanvas() || !this.posterEntryId) return false;
      if (this.active?.disputed || this.active?.questionable
        || this.activeFamily?.selection.inferred) return false;
      const source = this.rows?.find((item) => (
        item.writing === this.writing
        && Number(item.entry_id) === this.posterEntryId
        && (!this.posterReadingId || item.pronunciations?.some(
          (variant) => Number(variant.id) === this.posterReadingId,
        ))
      ));
      if (!source || source.revision?.questionable) return false;
      const variants = (source.pronunciations || []).map((variant) => ({
        ...variant,
        id: Number(variant.id),
      }));
      return eligibleEntry({
        id: this.posterEntryId,
        display_writing: this.writing,
        visibility: source.visibility ?? true,
        is_test: source.is_test,
        publication_state: source.publication_state,
        status: source.status ?? 'reviewed',
        in_writing_index: true,
        pronunciation_variants: variants,
      }, this.posterReadingId);
    },
    // #endif
    showPreviewCard() {
      if (isWechatMiniProgram() && this.canMakePoster) return false;
      return Boolean(this.wordCard);
    },
    primaryRecord() {
      const { entry, reading } = this.preferred;
      return this.active?.originals.find((row) => (
        Number(row.id) === entry && (!reading || row.reading === reading)
      )) || this.active?.originals[0];
    },
    shownSounds() { return this.active ? [this.active] : []; },
    phoneticCards() {
      return this.shownSounds.map((sound) => {
        const senses = sound.meanings.map((value, index) => ({
          ...value, gloss: value.text, id: value.key, sense_number: index + 1,
        }));
        const [group] = groupEntryPhonetics({
          ...sound.entry, senses, pronunciation_variants: sound.variant ? [sound.variant] : [],
        });
        if (!group) return null;
        const uniqueReading = !this.sounds.some((other) => (
          other !== sound && other.variant && sameRecordingDialect(other.dialect, sound.dialect)
          && other.originals.some((row) => sound.originals.some(({ id }) => id === row.id))
        ));
        return {
          ...group,
          entryDialectId: sound.entry.usage_dialect?.id,
          canSuggestRegister: sound.variant?.status === 'reviewed' && !sound.disputed
            && !sound.questionable && sound.writing === this.writing
            && !this.activeFamily?.selection.inferred,
          stratumConflict: sound.stratumConflict || group.stratumConflict,
          key: sound.key,
          otherForms: sound.forms.filter(
            ({ ipa }) => comparableIpa(ipa) !== comparableIpa(sound.variant?.ipa),
          ),
          recordings: groupsAudio(sound, uniqueReading),
        };
      }).filter(Boolean);
    },
    separateRecordings() {
      const inlineIds = new Set(
        this.phoneticCards.map(({ recordings }) => recordings[0]?.id).filter(Boolean),
      );
      const available = new Map(this.shownSounds.flatMap(({ recordings }) => (
        recordings.filter(({ id }) => !inlineIds.has(id)).map((row) => [row.id, row])
      )));
      return [...available.values()];
    },
    links() {
      const unique = new Map();
      this.shownSounds.flatMap(({ meanings }) => meanings).forEach((meaning) => {
        if (meaning.readingUncertain) return;
        meaning.concepts.forEach((link) => {
          const action = link.relation_type === 'exact' ? '各地说法' : link.relation_label || '相关说法';
          unique.set(link.id, { ...link, title: `${link.label} · ${action} ›` });
        });
      });
      return [...unique.values()];
    },
  },
  watch: {
    'active.dialect.qualified_code': 'setDetailDialect',
    preferredDialectId() {
      if (this.writing && this.preferredDialectId !== this.rankDialect) this.load();
    },
  },
  onLoad(options = {}) {
    this.writing = decodeWriting(options.writing);
    this.preferred = {
      entry: positive(options.entry),
      reading: positive(options.reading),
      familyReading: positive(options.family_reading),
      point: positive(options.point),
      sense: positive(options.sense),
      dialect: knownDialect(options.dialect),
    };
    this.showOriginals = options.basis === '1';
    this.rankEntry = this.preferred.entry;
    this.sharedReading = Boolean(
      this.preferred.reading || this.preferred.point || this.preferred.dialect,
    );
    this.conceptId = positive(options.concept);
    if (!this.conceptId) this.wordTabs = writingTabs(options.from_concept, this.writing);
    if (this.writing) this.load();
  },
  onShow() {
    refreshReadingAccent();
    if (isWechatMiniProgram()) showWechatShareMenu();
  },
  onHide() { this.$refs.atlas?.stopPlayback(); this.stopSound(); },
  onUnload() {
    this.requestId += 1;
    this.stopSound();
  },
  methods: {
    showSense(sense) {
      return !sense.supplementary || this.shownPassages.includes(sense.key);
    },
    togglePassage(key) {
      this.shownPassages = this.shownPassages.includes(key)
        ? this.shownPassages.filter((item) => item !== key) : [...this.shownPassages, key];
    },
    canToggleForms(card) {
      const count = card.otherForms?.length || 0;
      return count > 1 || (this.isLargeReading && count > 0);
    },
    formsCollapsed(card) {
      return this.canToggleForms(card) && !this.expandedForms.includes(card.key);
    },
    visibleOtherForms(card) {
      const forms = card.otherForms || [];
      if (!this.formsCollapsed(card)) return forms;
      return this.isLargeReading ? [] : forms.slice(0, 1);
    },
    formsToggleText(card) {
      const count = card.otherForms?.length || 0;
      if (!this.formsCollapsed(card)) return '收起其他标音';
      if (this.isLargeReading) return `展开其他标音（${count}）`;
      return `展开其余 ${count - 1} 种标音`;
    },
    toggleForms(key) {
      this.expandedForms = this.expandedForms.includes(key)
        ? this.expandedForms.filter((item) => item !== key) : [...this.expandedForms, key];
    },
    hasDeepLinkedSense(card) {
      if (!this.preferred.sense) return false;
      return (card.senses || []).some((sense) => (
        sense.sourceSenseIds?.some((id) => Number(id) === this.preferred.sense)
      ));
    },
    oneGloss(card) { return this.sensesCollapsed(card) && this.senseLimit(card) === 1; },
    senseLimit(card) {
      if (this.active?.meaningId && !card.senses.some((sense) => sense.readingUncertain)) return 1;
      return this.isLargeReading ? 3 : 0;
    },
    canToggleSenses(card) {
      const limit = this.senseLimit(card);
      return limit > 0 && card.senses.length > limit && !this.hasDeepLinkedSense(card);
    },
    sensesToggleText(card) {
      const collapsed = this.sensesCollapsed(card);
      if (this.senseLimit(card) === 1) return collapsed ? '查看其他原释与例句' : '收起其他原释与例句';
      return collapsed ? `展开其余 ${card.senses.length - 3} 条释义` : '收起其余释义';
    },
    sensesCollapsed(card) {
      return this.canToggleSenses(card) && !this.expandedSenses.includes(card.key);
    },
    toggleSenses(key) {
      this.expandedSenses = this.expandedSenses.includes(key)
        ? this.expandedSenses.filter((item) => item !== key) : [...this.expandedSenses, key];
    },
    correctedSpelling,
    revisionWarning(revision) {
      return revision.labels?.filter((label) => label !== '正字修订').join(' · ') || '读音待核';
    },
    setDetailDialect(code) {
      this.detailDialect = code || '';
      this.speechOpen = false;
    },
    openReadingScheme() {
      openPage(ROUTES.phonologyFilter, { tool: 'pinyin', dialect: this.detailDialect });
    },
    openAccents() {
      const shown = this.missingAccent ? this.readingAccent : this.active?.dialect;
      openPage(ROUTES.accents, { left: shown?.qualified_code });
    },
    stopSound() {
      this.$refs.readingSeries?.stopPlayback();
      this.speechOpen = false;
      [this.$refs.players, this.$refs.phoneticPlayers].flat().forEach((player) => {
        player?.stopPlayback?.();
      });
    },
    readingSpeech(card) {
      return this.caps.hasCityTts && card.dialect?.qualified_code === CITY_DIALECT
        && !card.recordings.length && !card.stratumConflict
        && !this.shownSounds.some((sound) => sound.key === card.key
          && (sound.questionable || sound.recordings.length || sound.disputed))
        ? citationSpeechPayload(card.variant, card.writing, CITY_DIALECT) : null;
    },
    async load(page = 1) {
      if (!this.writing || (this.busy && page > 1)) return;
      if (page === 1) this.rankDialect = this.preferredDialectId;
      this.busy = true;
      this.failed = false;
      this.requestId += 1;
      const { requestId } = this;
      try {
        const result = await listWrittenForms(this.writing, {
          page,
          ...(this.singleHan ? { view: 'character' } : {}),
          ...(this.conceptId ? { concept_id: this.conceptId } : {}),
          ...(this.rankEntry ? { entry_id: this.rankEntry } : {}),
          ...(this.rankDialect ? { preferred_dialect_id: this.rankDialect } : {}),
        });
        if (requestId !== this.requestId) return;
        if (result.writing !== this.writing || !Array.isArray(result.results)) throw Error();
        if (page === 1) {
          this.heading = result.heading;
          this.examples = (result.example_uses || []).filter((item) => (
            item.writing === this.writing
          ));
        }
        this.rows = [...(page === 1 ? [] : this.rows), ...result.results];
        this.senses = {
          ...(page === 1 ? {} : this.senses), ...indexReaderItems(result.senses),
        };
        this.more = result.next;
        this.concept = result.concept;
        this.otherUses = result.other_uses;
      } catch {
        if (requestId === this.requestId) this.failed = true;
      } finally {
        if (requestId === this.requestId) this.busy = false;
      }
    },
    retry() {
      if (this.failed) this.load();
      else openPage(ROUTES.search);
    },
    chooseWriting(writing) {
      if (writing === this.writing || !this.wordTabs.some((tab) => tab.value === writing)) return;
      this.stopSound();
      Object.assign(this, {
        writing,
        rankEntry: null,
        preferred: {},
        sharedReading: false,
        rows: [],
        senses: {},
        shownPassages: [],
        expandedForms: [],
        expandedSenses: [],
        examples: [],
        more: null,
        showRegions: false,
        showOriginals: false,
        heading: null,
        speechAvailable: false,
      });
      // Keep the strip mounted, discard late responses through requestId and
      // let the new word pick its own local reading and evidence.
      replaceReadingLink(
        { path: pageUrl(ROUTES.writtenForm, { writing }) },
        ['writing', 'entry', 'reading', 'family_reading', 'sense', 'point', 'dialect', 'basis'],
      );
      this.load();
    },
    toggleProjection() {
      const { preview, lead } = this.activeFamily;
      if (preview) this.choose(preview.source, false, true);
      else this.choose(lead, true);
    },
    choose(item, explicitPoint = false, restoreProjection = false) {
      if (!restoreProjection && this.active?.key === item.key && !this.missingAccent
        && !(explicitPoint && this.activeFamily?.selection.inferred)) return;
      if (!this.activeFamily?.members.some((row) => row.key === item.key)) this.showRegions = false;
      this.shownPassages = [];
      this.expandedForms = [];
      this.expandedSenses = [];
      this.stopSound();
      this.preferred = explicitPoint && item.variant?.id
        ? { key: item.key, reading: item.variant.id } : { key: item.key };
      this.showOriginals = false;
      const link = this.activeFamily?.selection.inferred && this.primaryRecord?.reading
        ? {
          path: pageUrl(ROUTES.writtenForm, {
            entry: this.primaryRecord.id,
            family_reading: this.primaryRecord.reading,
            sense: writtenFormSense(this),
          }),
        } : writtenFormShare(this);
      replaceReadingLink(link, [
        'entry', 'reading', 'family_reading', 'sense', 'point', 'dialect', 'basis',
      ]);
    },
    recordAccent(sound) {
      if (!sound.entry?.id || !sound.variant?.id || !sound.dialect?.id) return;
      goRecord({
        entry_id: sound.entry.id,
        dialect_id: sound.dialect.id,
        pron_id: sound.variant.id,
      });
    },
    quickRecordVariant() {
      const entryId = this.primaryRecord?.id;
      if (!entryId) return;
      const pronId = this.primaryRecord.reading;
      if (!requireAuth('record_recording', {
        page: 'written_form',
        entryId,
        ...(pronId ? { pronId } : {}),
        quick: '1',
      })) return;
      goRecord({
        entry_id: entryId,
        quick: '1',
        ...(pronId ? { pron_id: pronId } : {}),
      });
    },
    chooseOriginal() {
      if (this.active.originals.length === 1) this.openOriginal(this.primaryRecord);
      else this.showOriginals = !this.showOriginals;
    },
    previewCard() {
      if (this.wordCard) uni.previewImage({ urls: [this.wordCard], current: this.wordCard });
    },
    openOriginal(item) {
      openPage(ROUTES.entryDetail, {
        id: item.id, reading: item.reading,
      });
    },
    openRelated(item) { openConcept(item.id, item.code); },
    showAll() {
      openPage(ROUTES.writtenForm, {
        writing: this.writing,
        entry: this.primaryRecord.id,
        reading: this.primaryRecord.reading,
        sense: writtenFormSense(this),
        point: this.primaryRecord.reading ? undefined : this.active.point,
      });
    },
  },
};
</script>

<style scoped>
.word-directory { display: grid; gap: 4px; margin-block: 10px; }
.word-directory__label {
  display: flex;
  align-items: baseline;
  gap: 10px;
  width: 100%;
  white-space: normal;
}
.word-directory .word-directory__sense {
  justify-content: flex-start;
  box-sizing: border-box;
  padding: 9px 10px;
  margin: 0;
  min-height: 44px;
  background: transparent;
  border-radius: var(--radius-sm);
  color: inherit;
  font: inherit;
  text-align: start;
  line-height: 1.55;
  overflow-wrap: anywhere;
}
.word-directory__sense:focus-visible { outline: 2px solid var(--accent-color); }
.word-directory .word-directory__sense[aria-pressed="true"] {
  box-shadow: inset 3px 0 var(--accent-color);
  background: var(--surface-color);
  font-weight: 600;
}
.word-directory__number { color: var(--accent-color); font-variant-numeric: tabular-nums; }
.word-references { display: flex; flex-wrap: wrap; }

.word-page,
.word-head,
.word-panel,
.word-originals {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  min-width: 0;
  max-width: 100%;
  box-sizing: border-box;
  gap: 12px;
  overflow-wrap: anywhere;
}
.word-page {
  max-width: 46rem;
  margin-inline: auto;
  padding-bottom: 24px;
}
.word-head,
.word-panel {
  padding: 16px;
  background: var(--surface-color);
  border-radius: var(--radius-lg);
  border: 1px solid var(--border-color);
}
.word-head {
  border-top: 3px solid var(--accent-color);
}
.word-head__line,
.word-section-heading,
.word-concepts,
.word-place,
.word-sound {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  min-width: 0;
  gap: 6px 12px;
}
.word-head__line,
.word-section-heading {
  justify-content: space-between;
}
.word-title {
  min-width: 0;
  font-family: 'Box Rare Han', STSong, SimSun, serif;
  font-size: calc(var(--font-size-xl) * 1.45);
  font-weight: 800;
  line-height: 1.22;
}
.word-orthography { max-width: 48%; margin: 0; white-space: nowrap; overflow: hidden; }
.word-place {
  color: var(--accent-color);
  font-weight: 700;
  line-height: 1.6;
  font-size: var(--font-size-sm);
}
.word-sound { font-size: var(--font-size-base); }
.word-ipa {
  font-family: 'Helvetica Neue', Arial, sans-serif;
  word-spacing: .25em;
  line-height: 1.55;
}
.word-heading,
.word-meaning__text {
  font-size: var(--font-size-lg);
  line-height: 1.6;
  font-weight: 650;
}
.word-caption {
  color: var(--text-secondary-color);
  font-size: var(--font-size-xs);
  line-height: 1.6;
  font-weight: 400;
}
.word-meaning + .word-meaning,
.word-concepts {
  border-top: 1px solid var(--border-color);
  padding-top: 10px;
}
.word-meaning__line { display: flex; gap: 12px; min-width: 0; }
.word-meaning__body { flex: 1; min-width: 0; }
.word-number {
  font-weight: 700;
  font-size: var(--font-size-base);
  color: var(--accent-color);
  line-height: 1.8;
}
.word-meaning :deep(.sense-examples__label) {
  color: var(--accent-color);
  font-weight: 650;
}
.word-meaning :deep(.sense-examples__content) {
  font-size: var(--font-size-base);
}
.word-meaning :deep(.sense-examples__item) {
  border-color: var(--accent-color);
}
.word-records {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 12px;
  padding-block: 6px;
}
.word-originals {
  width: 100%;
  border-top: 1px solid var(--border-color);
  padding-block: 6px;
  justify-items: start;
}
.word-revision {
  display: flex;
  gap: 6px 12px;
  flex-wrap: wrap;
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}
.word-passage,
.word-disclosure,
.word-reading-more { justify-self: start; }
.word-standard {
  display: flex;
  flex-wrap: wrap;
  align-items: baseline;
  gap: var(--space-2);
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}
.word-standard__sound { color: var(--text-color); font-weight: 650; }
.word-reading-panel,
.word-reading-card { display: grid; gap: var(--space-2); min-width: 0; }
.word-reading-panel__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}
.word-reading-panel__actions :deep(.base-button) { margin: 0; }
.word-quick-follow {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  padding-top: var(--space-1);
}
.word-meaning__body { display: grid; gap: 6px; }
.word-head__line { align-items: flex-start; }
.word-page :deep(.word-meaning__body .accent-recordings) { margin-block: 4px; }
.word-page--comfort .word-meaning__line,
.font-large .word-meaning__line,
.font-xlarge .word-meaning__line { gap: 8px; }
.word-page--comfort .word-head,
.font-large .word-head,
.font-xlarge .word-head { gap: var(--space-3); }
.word-page--comfort .word-concepts,
.font-large .word-concepts,
.font-xlarge .word-concepts { gap: var(--space-2); }
@media (min-width: 700px) {
  .word-head, .word-panel { padding: 24px; }
  .word-title :deep(.headword__writing) { font-size: calc(var(--font-size-xl) * 2.3); }
  .word-records { padding-block: 12px; }
}
@media (max-width: 420px) {
  .word-page { gap: var(--space-2); }
  .word-head, .word-panel { padding: 12px; }
  .word-meaning__line { gap: 8px; }
  .word-head__line, .word-sound { gap: 6px 8px; }
  .word-page--comfort .word-head,
  .word-page--comfort .word-panel,
  .font-large .word-head,
  .font-large .word-panel,
  .font-xlarge .word-head,
  .font-xlarge .word-panel { padding: 11px; }
}
@media (max-width: 354px) {
  .word-head, .word-panel { padding: 10px; }
}
</style>
