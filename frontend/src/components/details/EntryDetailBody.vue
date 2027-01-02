<template>
  <PageShell
    :title="detailTitle"
    :scroll-into-view="senseAnchor"
    @scroll="onEntryScroll"
    @scrolltolower="onReachBottom"
  >
    <BaseLoading
      v-if="loading"
      text="正在读取词条…"
    />
    <UnavailableContent
      v-else-if="errorMessage"
      :title="errorMessage"
      object-type="entry"
      :object-id="id"
      @retry="load"
    />
    <view
      v-else-if="entry"
      id="entry-heading"
      ref="entrySpace"
      class="entry-detail"
      :class="{ 'entry-detail--regional': regionalReading, 'entry-detail--dual': dualEntry }"
    >
      <EntryStickyStage
        :key="entry.id"
        class="entry-hero"
        data-scroll-offset="true"
        :compact="stageCompact"
        :expanded="orthographyOpen"
        :title="activeDisplayWriting"
        :sound="stageSound"
        :region="activeTab?.region"
        :playable="humanAvailable && !projection?.inferred"
        @play="playCurrent"
        @restore="expandStage"
        @regions="changeSheet('regions')"
      >
        <view data-detail-section="meaning">
          <view class="entry-hero__heading">
            <text
              v-if="entry.status !== 'reviewed'"
              class="entry-hero__eyebrow"
            >
              {{ statusLabel(entry.status) }}
            </text>
            <DialectLabel
              v-if="!regionalReading && !activeReadingGroup"
              :dialect="entry.usage_dialect"
              mode="detail"
            />
            <!-- #ifdef H5 || MP-WEIXIN || MP-XHS -->
            <LexiconPoster
              v-if="canMakePoster"
              :id="entry.id"
              :key="[entry.id, shareReadingId, selectedSense?.id].join('-')"
              kind="entry"
              :reading="shareReadingId"
              :sense="selectedSense?.id"
            />
            <!-- #endif -->
            <BaseButton
              v-if="forms.length > 1"
              ref="orthographyToggle"
              class="entry-orthography"
              :class="{ 'entry-orthography--many': forms.length > 2 }"
              variant="ghost"
              size="small"
              :aria-expanded="String(orthographyOpen)"
              :aria-label="'异写对照，共 ' + forms.length + ' 写'"
              @click="orthographyOpen = !orthographyOpen"
            >
              <text class="entry-orthography__label">
                又作 {{ otherForms.slice(0, 2).join(' · ') }}
              </text>
              <text v-if="forms.length > 2">
                <text class="entry-orthography__count">
                  等 {{ forms.length }} 写
                </text>
                <text class="entry-orthography__short">
                  异写 · {{ forms.length }}
                </text>
              </text>
              {{ orthographyOpen ? '▴' : '▾' }}
            </BaseButton>
          </view>
          <ReaderText
            v-if="!activeReadingGroup"
            class="entry-hero__title"
            :text="activeDisplayWriting"
            :headword="entry.display_writing"
            :tokens="previewWriting ? [] : readerHeading?.tokens"
            :entry-id="entry.id"
            @lookup="rememberReaderPlace"
          />
          <ProjectedCitation
            v-if="projection?.speech"
            ref="projectionPlayer"
            :selection="projection"
          />
          <ReadingHeadword
            v-else-if="projection?.inferred"
            :writing="activeDisplayWriting"
            :entry="entry"
            :projection="projection"
            compact
            hide-source
          />
          <text
            v-else-if="missingAccent"
            class="entry-hero__source-line"
          >
            {{ missingAccentNotice }}
          </text>
        </view>
        <PuxianSpellingToggle
          class="entry-hero__spelling"
          :writing="entryTitle(entry)"
          :variants="spellingVariants"
        />
        <view
          id="entry-reading-panel"
          class="entry-reading-panel"
          data-detail-section="pronunciation"
          role="group"
          :aria-label="activeTab?.label || '词条读音'"
        >
          <EntryPhoneticGroup
            v-if="activeReadingGroup"
            ref="phoneticPlayers"
            :key="entry.id"
            class="entry-hero__title"
            :group="activeReadingGroup"
            :display-writing="activeDisplayWriting"
            :entry="entry"
            :page-active="routeActive && !stageCompact"
            :context-dialect="readingAccent || entry.usage_dialect"
            :tts-payload="readingSpeech(activeReadingGroup)"
            :allow-contribute-prompt="!!activeReadingGroup.variant"
            reading-only
            @availability="onReadingAvailability"
            @request-record="recordReading"
          />
        </view>
        <text
          v-if="activeForm?.label === '缺字记音'"
          class="entry-hero__source-line"
        >
          缺字记音 {{ activeForm.note }}
        </text>
        <OrthographyClusterSheet
          v-if="orthographyOpen"
          :forms="forms"
          :active="activeDisplayWriting"
          :spelling="projection?.inferred ? '' : stageSound"
          @choose="chooseWriting"
        />
        <template #tabs>
          <EntryScrollSheet
            :current="sheet"
            :meanings="visibleSenses.length"
            :readings="comparisonTabs.length"
            @change="changeSheet"
          />
        </template>
      </EntryStickyStage>
      <view
        v-show="dualEntry || sheet === 'senses'"
        class="entry-sheet"
      >
        <EntrySenseList
          v-if="visibleSenses.length"
          ref="meaningList"
          :key="entry.id"
          :entry="entry"
          :rows="senseRows"
          :anchor="anchorSenseId"
          :evidence-id="evidenceId"
          :selected="selectedSense?.id"
          :reading-key="activeReadingGroup?.key"
          :can-pick="Boolean(canPickSense)"
          :can-correct="canCorrect"
          :reader-sources="readerSources"
          @evidence="toggleEvidence"
          @lookup="rememberReaderPlace"
          @pick="pickSense"
          @reading="selectAndPlay"
          @correct="correctSense"
        />
        <view
          v-else-if="entry.summary"
          class="entry-hero__gloss"
        >
          <ReaderText
            :text="readerDefinition?.text || entry.summary"
            :tokens="readerDefinition?.tokens"
            :entry-id="entry.id"
            :headword="entry.display_writing"
            @lookup="rememberReaderPlace"
          />
        </view>
        <text
          v-else
          class="entry-hero__source-line"
        >
          仅收字音
        </text>
        <UsageSignalNote
          v-if="routeActive && entry.id"
          :entry-id="entry.id"
          solicit
          @record="continueChain($event, null)"
        />
        <BaseButton
          v-if="heroConcept"
          class="entry-hero__compare"
          size="small"
          variant="ghost"
          text="各地说法"
          :aria-label="`查看「${heroConcept.label}」的各地说法`"
          @click="compareConcept"
        />
        <!-- #ifdef H5 -->
        <DetailAdminLink
          v-if="routeActive && adminViewer && entry.id === id"
          kind="entry"
          :item="entry"
          :route="routeParams"
          :viewer="adminViewer"
        />
        <!-- #endif -->
      </view>
      <text
        v-if="sheet === 'regions' && selectedSense && !selectedBinding && readingTabs.length"
        class="entry-hero__source-line"
      >
        以下为词条收录的各地读音，尚未区分此义的读法。
      </text>
      <view
        v-if="sheet === 'regions' && (showReadingTree || canCompareAccents)"
        class="entry-sheet detail-section"
      >
        <DialectTreeFilterBar
          v-if="canFilterRegions"
          :model-value="activePrefix"
          :dialects="regionalDialects"
          label="筛选各地读音和地图"
          @update:model-value="filterRegions"
        />
        <ReadingPointTabs
          v-if="showReadingTree"
          :rows="regionalTabs"
          :active-key="activeReadingGroup?.key"
          id-prefix="region-reading"
          panel-id="entry-reading-panel"
          label="各地读音"
          @choose="selectAndPlay"
        />
        <BaseButton
          v-if="canCompareAccents"
          size="small"
          variant="ghost"
          text="比较地区口音"
          @click="openAccents"
        />
      </view>
      <view
        v-show="dualEntry || sheet !== 'senses' || bookSourcesOpen"
        class="entry-sheet entry-insight"
      >
        <view
          v-if="sheet === 'regions' && !showReadingTree"
          class="region-summary"
        >
          <ReadingTabs
            v-if="comparisonTabs.length > 1"
            :rows="comparisonTabs"
            :active-key="activeReadingGroup?.key"
            id-prefix="region-reading"
            panel-id="entry-reading-panel"
            label="各地读音"
            @choose="selectAndPlay"
          />
          <text v-else>
            {{ comparisonTabs[0]?.label || '暂无读音资料' }}
          </text>
        </view>
        <ReadingFamilyAtlas
          v-if="atlasVisible"
          ref="familyAtlas"
          :family="entryFamily"
          :active-prefix="activePrefix"
          :active-key="activeReadingGroup?.key"
          :active="routeActive"
          expanded
          @select-dialect="selectMapDialect"
          @choose="chooseReading"
          @request-record="recordReading($event.variant)"
        />
        <EntryLexicon
          v-show="sheet === 'family' || bookSourcesOpen"
          :key="`lexicon-${entry.id}`"
          :active="routeActive && sheet === 'family'"
          :entry-label="publicExplorer ? entryTitle(entry) : ''"
          :entry-id="entry.id"
          :reader-sources="readerSources"
          :sense-count="entry.senses?.length || 0"
          :shown-senses="regionalReading && !heroConcept ? visibleSenses : []"
          :hero-concept="heroConcept"
          :hero-sense-number="heroConcept ? entry.senses[0].sense_number : null"
          :shown-source-ids="shownSourceIds"
          :show-sources="bookSourcesOpen"
          @lookup="rememberReaderPlace"
        />
      </view>
      <view
        class="detail-section detail-section--recordings"
        data-detail-section="recordings"
      >
        <view class="entry-quick-follow">
          <view class="entry-quick-follow__copy">
            <text class="entry-quick-follow__title">
              同义异音 · 乡音征集
            </text>
            <text class="entry-quick-follow__desc">
              大意自动沿用，选好口音即可跟录
            </text>
          </view>
          <BaseButton
            class="entry-quick-follow__action"
            size="small"
            variant="ghost"
            icon="microphone"
            text="我们村说法不同？录一条"
            @click="quickRecordChain"
          />
        </view>
        <view
          v-if="!regionalReading || availableRecordings.length"
          class="detail-section__heading"
        >
          <view class="detail-section__title">
            真人录音
          </view>
          <BaseButton
            v-if="canToggleRecordings"
            size="small"
            variant="ghost"
            :text="recordingsOpen ? '收起录音' : '查看录音（' + availableRecordings.length + '）'"
            :aria-expanded="String(recordingsOpen)"
            @click="toggleRecordingList"
          />
        </view>
        <BaseLoading
          v-if="recordingsLoading && !recordingPage"
          text="正在读取乡音…"
        />
        <EmptyState
          v-else-if="!recordingPage && recordingsError"
          :title="recordingsError"
          action-text="重新读取乡音"
          @action="loadRecordings(1)"
        />
        <view
          v-else-if="!availableRecordings.length && regionalReading"
          class="entry-detail__first-recording"
        >
          <text>暂无真人录音</text>
          <BaseButton
            size="small"
            variant="ghost"
            text="补第一段录音"
            @click="continueChain()"
          />
        </view>
        <EmptyState
          v-else-if="!availableRecordings.length"
          title="还没有可听的录音"
          action-text="补第一段录音"
          @action="continueChain()"
        />
        <view
          v-else-if="displayedRecordings.length && showRecordingCards"
          class="recording-list"
        >
          <EntryRecordingCard
            v-for="recording in displayedRecordings"
            ref="recordingCards"
            :key="recording.id"
            :recording="recording"
            signal-surface="entry_detail"
            :signal-entry-id="entry.id"
            @open-entry="viewRecordedWord"
            @continue="continueChain(recording.usage_dialect?.id)"
          />
        </view>
        <BaseLoading
          v-if="accentRecordingLoad?.pending"
          text="正在查找所选口音的录音"
        />
        <view
          v-if="recordingPage && recordingsError"
          class="detail-section__pending"
          role="status"
        >
          {{ recordingsError }}
        </view>
        <BaseButton
          v-if="hasMoreRecordings && showRecordingCards"
          data-testid="load-more-recordings"
          :text="recordingsError ? '重试加载更多乡音' : (
            availableRecordings.length ? '听更多乡音' : '继续查找录音'
          )"
          :loading="recordingsLoading"
          :disabled="recordingsLoading"
          variant="ghost"
          @click="loadMoreRecordings"
        />
      </view>

      <view class="detail-section">
        <view
          id="entry-evidence"
          class="reading-actions"
          data-detail-section="evidence"
        >
          <BaseButton
            class="entry-hero__source-toggle"
            size="small"
            variant="ghost"
            :text="bookSourcesOpen ? '收起依据' : '查依据'"
            :aria-expanded="String(bookSourcesOpen)"
            @click="bookSourcesOpen = !bookSourcesOpen"
          />
          <view
            v-if="bookSourcesOpen"
            class="entry-evidence"
          >
            <SourceCitations
              v-if="heroSources.length"
              :sources="heroSources"
              :reader-sources="readerSources"
              :entry-id="entry.id"
              @lookup="rememberReaderPlace"
            />
            <text
              v-else-if="bookSourcesLine"
              class="entry-hero__source-line"
            >
              {{ bookSourcesLine }}
            </text>
            <text class="status-badge">
              {{ statusLabel(entry.status) }}
            </text>
            <view v-if="entry.identity_note">
              <text class="entry-identity__label">
                辨识说明
              </text>
              {{ entry.identity_note }}
            </view>
            <text class="entry-evidence__counts">
              {{ entry.recording_count || 0 }} 段录音 ·
              {{ entry.attestation_count || 0 }} 次地区确认 ·
              {{ entry.evidence_count || 0 }} 条文字证据
            </text>
            <BaseButton
              size="small"
              variant="ghost"
              text="查看整理记录"
              @click="openReview"
            />
          </view>
          <BaseButton
            v-if="pinyinToolEnabled && heroReading?.dialect?.qualified_code"
            size="small"
            variant="ghost"
            text="查看拼音方案"
            @click="openPinyinGuide(heroReading.dialect.qualified_code)"
          />
        </view>
      </view>
      <DiscussionThread
        ref="discussion"
        :key="entry.id"
        :page-active="discussionActive"
        :dialect-id="entry.usage_dialect?.id"
        target-type="entry"
        :target-id="entry.id"
        :anchor-comment-id="anchorCommentId"
        :anchor-root-id="anchorRootId"
      />
      <view
        class="detail-actions"
        data-detail-section="actions"
      >
        <view class="detail-section__title">
          收藏与投稿
        </view>
        <view class="detail-actions__buttons">
          <!-- #ifndef H5 -->
          <BaseButton
            v-if="showPreviewCard"
            class="entry-hero__preview"
            size="small"
            variant="ghost"
            toolbar
            icon="image"
            aria-label="看词卡"
            title="看词卡"
            @click="previewCard"
          />
          <!-- #endif -->
          <BaseButton
            v-if="qqShare"
            class="entry-hero__share"
            size="small"
            variant="ghost"
            :open-type="shareType"
            toolbar
            icon="share"
            :title="selectedSense ? '分享此义' : '分享词条'"
            :aria-label="selectedSense ? '分享此义' : '分享词条'"
          />
          <BaseButton
            v-if="canSuggest"
            text="补充或纠正这个词条"
            variant="ghost"
            @click="correctEntry"
          />
          <CollectionPicker :entry-id="entry.id" />
          <BaseButton
            block
            text="录下我这边的说法"
            @click="continueChain()"
          />
          <BaseButton
            toolbar
            :icon="bookmarkIcon"
            :aria-pressed="entry.is_bookmarked"
            :disabled="bookmarkBusy"
            :title="bookmarkRetry ? '重试收藏' : (entry.is_bookmarked ? '取消收藏' : '收藏词条')"
            :aria-label="bookmarkRetry ? '重试收藏' : (entry.is_bookmarked ? '取消收藏' : '收藏词条')"
            :loading="bookmarkBusy"
            @click="toggleBookmark"
          />
        </view>
      </view>
    </view>
    <UsageSignalPicker ref="usagePicker" />
    <EntrySuggestionSheet
      v-if="suggesting && routeActive && entry && canSuggest"
      :key="entry.id"
      :entry="entry"
      @close="suggesting = false"
    />
  </PageShell>
</template>

<script>
import { ref } from 'vue';
import { publishEntryBookmarkChange, subscribeEntryBookmarks } from '@/services/entryBookmarkChanges';
import entryStatusLabel from '@/utils/entryStatusLabel';
import { useDialectCapabilities } from '@/services/dialectCapabilities';
import { CITY_DIALECT } from '@/services/citySpeech';
import { observeSharedOpen } from '@/services/shareObservation';
import ProjectedCitation from '@/components/lexicon/ProjectedCitation.vue';
import ReadingHeadword from '@/components/lexicon/ReadingHeadword.vue';
import ReadingTabs from '@/components/lexicon/ReadingTabs.vue';
import { stationActionEnabled } from '@/services/capabilities';
import ReadingPointTabs from '@/components/lexicon/ReadingPointTabs.vue';
import readingTab from '@/components/lexicon/readingTab';
import replaceReadingLink from '@/services/readingSelectionLink';
import { preferVariant } from '@/utils/regionalReadings';
import EntryPhoneticGroup from '@/components/lexicon/EntryPhoneticGroup.vue';
import PuxianSpellingToggle from '@/components/lexicon/PuxianSpellingToggle.vue';
import SourceCitations from '@/components/lexicon/SourceCitations.vue';
import {
  accentRank, orderByAccent, preferredReadings, primaryAccent, refreshReadingAccent,
} from '@/utils/readingPreference';
import {
  groupCitations, senseConcepts,
} from '@/components/lexicon/entryPresentation';
import {
  citationSpeechPayload, distributeUnassignedSenses, groupEntryPhonetics,
} from '@/utils/entryPhoneticGrouper';
import exactMeaning from '@/utils/senseIdentity';
import { isHinghwaDialect } from '@/utils/dialectTree';
import { readingPlace } from '@/utils/readingContext';
import { bookSourceLine, briefBookGloss, publicConceptNote } from '@/utils/lexiconPresentation';
import DialectTreeFilterBar from '@/components/DialectTreeFilterBar.vue';
import { matchesDialect } from '@/utils/dialectTreeAggregation';
import ReadingFamilyAtlas from '@/components/lexicon/ReadingFamilyAtlas.vue';
import EntryLexicon from '@/components/lexicon/EntryLexicon.vue';
// #ifdef H5 || MP-WEIXIN || MP-XHS
import LexiconPoster from '@/components/lexicon/LexiconPoster.vue';
import { eligibleEntry } from '@/services/lexiconPoster';
// #endif
// #ifdef MP-WEIXIN || MP-XHS
import { canUseMiniPosterCanvas } from '@/utils/miniPosterCanvas';
// #endif
import { displayWritings } from '@/utils/orthography';
import ReaderText from '@/components/lexicon/ReaderText.vue';
import DiscussionThread from '@/components/DiscussionThread.vue';
import CollectionPicker from '@/components/CollectionPicker.vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import UnavailableContent from '@/components/UnavailableContent.vue';
import DialectLabel from '@/components/DialectLabel.vue';
import EntrySuggestionSheet from '@/components/details/EntrySuggestionSheet.vue';
import UsageSignalNote from '@/components/UsageSignalNote.vue';
import UsageSignalPicker, { provideUsagePicker } from '@/components/UsageSignalPicker.vue';
import EntryRecordingCard from '@/components/EntryRecordingCard.vue';
import PageShell from '@/components/PageShell.vue';
import { clearResumedTask, peekResumedTask, requireAuth } from '@/services/authGuard';
import { returnFromUnavailable } from '@/services/authJourney';
import {
  bookmarkEntry,
  entryTitle,
  getEntry,
  listRecordings,
  pageResults,
  unbookmarkEntry,
} from '@/services/entryRecording';
import { notify, notifySuccess } from '@/services/feedback';
import { getLexiconReader, indexReaderItems, openConcept } from '@/services/lexicon';
import {
  goEntryDetail, goRecord, openPage, ROUTES,
} from '@/services/navigation';
import {
  defaultContentShareMessage, entryShareMessage, qqContentShareMessage, syncContentShareMenu,
} from '@/services/contentShare';
import {
  canUseNativeMiniProgramShare, isQQMiniProgram, isWechatMiniProgram,
} from '@/services/platform';
import { hasShareTarget, WECHAT_SHARE_IMAGE } from '@/services/pageShare';
import OrthographyClusterSheet from './OrthographyClusterSheet.vue';
import EntrySenseList from './EntrySenseList.vue';
import EntryScrollSheet from './EntryScrollSheet.vue';
import EntryStickyStage from './EntryStickyStage.vue';
// #ifdef H5
import DetailAdminLink, { detailAdminViewer, watchDetailLogin } from './DetailAdminLink.vue';
// #endif
import { detailBody } from './detailLifecycle';

// Explicit null means entry-wide. Only older payloads omit this field.
function readingBinding(sense) {
  if (sense?.bound_pronunciation_id !== undefined) return sense.bound_pronunciation_id;
  return sense?.pronunciation_id || sense?.pronunciation_variant_id || sense?.pronunciation?.id;
}

function normalizedMeaning(value) {
  return typeof value === 'string'
    ? value.normalize('NFKC').toLowerCase().replace(/[\s，,。．.!！?？；;：:、·]/gu, '')
    : '';
}

export default {
  name: 'EntryDetailBody',
  components: {
    // #ifdef H5
    DetailAdminLink,
    // #endif
    UsageSignalPicker,
    UsageSignalNote,
    EntrySuggestionSheet,
    EntryPhoneticGroup,
    // #ifdef H5 || MP-WEIXIN || MP-XHS
    LexiconPoster,
    // #endif
    ReadingHeadword,
    ProjectedCitation,
    ReadingTabs,
    EntryStickyStage,
    EntryScrollSheet,
    EntrySenseList,
    ReadingPointTabs,
    ReadingFamilyAtlas,
    DialectTreeFilterBar,
    EntryLexicon,
    ReaderText,
    OrthographyClusterSheet,
    SourceCitations,
    DiscussionThread,
    CollectionPicker,
    BaseButton,
    BaseLoading,
    DialectLabel,
    EmptyState,
    UnavailableContent,
    EntryRecordingCard,
    PuxianSpellingToggle,
    PageShell,
  },
  mixins: [
    // #ifdef H5
    watchDetailLogin,
    // #endif
    detailBody,
  ],
  provide: provideUsagePicker,
  setup() {
    const detailDialect = ref('');
    return {
      detailDialect,
      caps: useDialectCapabilities(detailDialect),
      browseCaps: useDialectCapabilities(),
    };
  },
  data() {
    return {
      id: null,
      orthographyOpen: false,
      previewWriting: '',
      selectedReading: 0,
      activePrefix: '',
      sheet: 'senses',
      wideEntry: false,
      evidenceId: null,
      stageCompact: false,
      humanAvailable: false,
      pendingPlay: null,
      anchorCommentId: null,
      anchorRootId: null,
      anchorSenseId: null,
      senseAnchor: '',
      entry: null,
      // #ifdef H5
      adminViewer: null,
      // #endif
      suggesting: false,
      readerEntryId: null,
      readerSenses: {},
      readerHeading: null,
      readerDefinition: null,
      readerSources: {},
      readerLookupPending: false,
      recordings: [],
      accentRecordingLoad: null,
      accentRecordingAttempt: 0,
      recordingsOpen: false,
      basisRequested: false,
      bookSourcesOpen: false,
      recordingPage: 0,
      hasMoreRecordings: false,
      recordingsLoading: false,
      discussionActive: false,
      recordingsError: '',
      loadVersion: 0,
      loading: true,
      errorMessage: '',
      bookmarkBusy: false,
      bookmarkRetry: false,
    };
  },
  computed: {
    regionalReading() {
      return Boolean(this.caps.hasReadingScheme
        || this.entry?.pronunciation_variants?.some((row) => row.plan_version));
    },
    orderedVariants() {
      if (!this.entry) return [];
      return preferredReadings(this.entry, this.selectedReading, 0, this.readingAccent);
    },
    readingAccent: primaryAccent,
    readingAccentLabel() { return readingPlace(this.readingAccent); },
    canCompareAccents() {
      return Boolean(this.caps.hasAccents || this.browseCaps.hasAccents);
    },
    projection() {
      if (!this.entry || this.selectedReading || this.selectedSense || !this.readingAccent
          || this.entry.status !== 'reviewed' || this.entry.revision?.questionable) return null;
      return preferVariant(entryTitle(this.entry), this.orderedVariants, this.readingAccent);
    },
    missingAccent() {
      return this.orderedVariants.length && this.readingAccentLabel
        && !this.orderedVariants.some(({ id, dialect }) => (
          id === this.selectedReading || accentRank(dialect, this.readingAccent)
        ));
    },
    missingAccentNotice() {
      const region = readingPlace(this.heroReading?.dialect, '', this.readingAccent);
      return region ? `${this.readingAccentLabel}暂无读音资料，这里显示${region}的读法。`
        : `${this.readingAccentLabel}暂无读音资料。`;
    },
    heroReading() { return this.orderedVariants[0]; },
    spellingVariants() {
      if (this.entry?.revision?.questionable) return [];
      return this.displayPhoneticGroups
        .filter(({ variant, inferred }) => variant && !inferred)
        .map(({ variant, senses }) => (
          senses?.some((sense) => sense.revision?.questionable)
            ? { ...variant, questionable: true }
            : variant
        ));
    },
    phoneticGroups() {
      if (!this.entry) return [];
      const recordings = this.candidateRecordings;
      const loaded = new Set(recordings.map(({ id }) => String(id)));
      const summaries = (this.entry.public_recordings || []).filter(
        ({ id }) => !loaded.has(String(id)),
      );
      return groupEntryPhonetics({
        ...this.entry,
        display_writing: entryTitle(this.entry),
        pronunciation_variants: this.orderedVariants,
        senses: this.visibleSenses.map((sense) => ({
          ...sense, examples: this.readerExamples(sense),
        })),
      }, { recordings: [...recordings, ...summaries] });
    },
    displayPhoneticGroups() { return distributeUnassignedSenses(this.phoneticGroups); },
    activeReadingGroup() {
      const groups = this.displayPhoneticGroups.filter(({ variant }) => variant);
      if (this.selectedSense && !this.selectedReading) {
        const match = groups.find(({ senses }) => (
          senses.some(({ id }) => id === this.selectedSense.id)
        ));
        if (match) return match;
      }
      return groups[0];
    },
    activeDialectId() {
      return this.activeReadingGroup?.dialect?.id || this.entry?.usage_dialect?.id || null;
    },
    activePronId() {
      return this.activeReadingGroup?.variant?.id || null;
    },
    activeTab() {
      return this.readingTabs.find(({ key }) => key === this.activeReadingGroup?.key);
    },
    forms() { return displayWritings(this.entry); },
    activeDisplayWriting() { return this.previewWriting || entryTitle(this.entry); },
    activeForm() { return this.forms.find(({ text }) => text === this.activeDisplayWriting); },
    otherForms() {
      return this.forms.map(({ text }) => text)
        .filter((text) => text !== this.activeDisplayWriting);
    },
    stageSound() {
      return this.activeTab?.units.map(({ text }) => text).filter(Boolean).join(' ') || '';
    },
    senseRows() {
      const byReading = new Map(this.readingTabs.map((tab) => [tab.value.variant.id, tab]));
      const uncertain = new Set(this.displayPhoneticGroups.flatMap((group) => (
        group.uncertainSenses.map(({ id }) => id)
      )));
      return this.visibleSenses.map((source) => {
        const sense = uncertain.has(source.id) ? { ...source, readingUncertain: true } : source;
        const binding = byReading.get(sense.bound_pronunciation_id);
        return {
          sense,
          binding,
          text: this.readerSenses[sense.id]?.gloss?.text ?? sense.gloss,
          tokens: this.readerSenses[sense.id]?.gloss?.tokens,
          sources: this.senseSources(sense),
          examples: this.readerExamples(sense),
          compact: this.canFoldExampleSources(sense),
          concepts: !this.regionalReading || (sense.concepts?.length && !this.heroConcept)
            ? senseConcepts(sense.concepts, this.entry.book_sources) : null,
        };
      });
    },
    readingTabs() {
      const byVariant = new Map(this.displayPhoneticGroups.filter(({ variant }) => variant)
        .map((group) => [group.variant.id, group]));
      return preferredReadings(this.entry, 0, 0, this.readingAccent).flatMap(({ id }) => {
        const group = byVariant.get(id);
        if (!group) return [];
        return [readingTab({
          ...group,
          entry: { ...this.entry, planView: this.regionalReading },
          projection: group === this.activeReadingGroup && !this.projection?.speech
            ? this.projection : null,
          local: this.readingAccent || this.entry.usage_dialect,
          value: group,
        })];
      });
    },
    selectedBinding() { return readingBinding(this.selectedSense); },
    comparisonTabs() {
      const binding = this.selectedBinding;
      if (!binding) return this.readingTabs;
      // Exact concepts relate meanings. Each reading still needs its own binding.
      const meaning = exactMeaning(this.selectedSense);
      return this.readingTabs.filter(({ value }) => value.variant.id === binding
        || (meaning && value.senses.some((sense) => (
          readingBinding(sense) === value.variant.id && exactMeaning(sense) === meaning
        ))));
    },
    entryFamily() {
      return {
        key: String(this.entry.id),
        selection: this.projection,
        members: this.comparisonTabs.map(({ value }) => ({ ...value, entry: this.entry })),
      };
    },
    publicExplorer() {
      return this.entry?.status === 'reviewed' && this.entry.visibility === true
        && !this.entry.revision?.questionable;
    },
    regionalDialects() {
      // Filter the source group, never a projected local pronunciation or a recording address.
      return this.comparisonTabs.map(({ value }) => value.dialect)
        .filter((dialect) => dialect?.qualified_code
          && matchesDialect(dialect, dialect.qualified_code));
    },
    canFilterRegions() {
      return this.publicExplorer
        && new Set(this.regionalDialects.map((point) => point.qualified_code)).size > 1;
    },
    regionalTabs() {
      return this.comparisonTabs
        .filter(({ value }) => matchesDialect(value.dialect, this.activePrefix));
    },
    showReadingTree() {
      return this.canFilterRegions || this.comparisonTabs.length > (this.dualEntry ? 1 : 3);
    },
    dualEntry() {
      return this.wideEntry && this.sheet !== 'senses' && this.publicExplorer
        && this.comparisonTabs.length > 0;
    },
    atlasVisible() {
      return this.publicExplorer && this.sheet === 'regions';
    },
    canToggleRecordings() {
      return this.regionalReading && this.availableRecordings.length
        && this.phoneticGroups.some(({ recordings }) => recordings.length);
    },
    showRecordingCards() { return !this.canToggleRecordings || this.recordingsOpen; },
    recordingAccent() {
      const requested = this.selectedReading && this.heroReading?.dialect;
      if (isHinghwaDialect(requested)) return requested;
      return isHinghwaDialect(this.readingAccent) ? this.readingAccent : null;
    },
    scopedRecordingDialect() {
      return this.hasMoreRecordings ? this.recordingAccent?.id || null : null;
    },
    candidateRecordings() {
      const scoped = this.accentRecordingLoad?.rows || [];
      const existing = new Set(this.recordings.map(({ id }) => String(id)));
      return [...this.recordings, ...scoped.filter(({ id }) => !existing.has(String(id)))];
    },
    availableRecordings() {
      if (this.projection?.inferred) return [];
      const selected = this.selectedReading;
      const point = this.recordingAccent;
      const ids = new Set(this.phoneticGroups.filter(({ variant, dialect }) => variant && (
        selected ? String(selected) === String(variant.id) : (!point || accentRank(dialect, point))
      )).flatMap(({ recordings }) => recordings.map(({ id }) => String(id))));
      return this.candidateRecordings.filter(({ id }) => ids.has(String(id)));
    },
    displayedRecordings() {
      return orderByAccent(
        this.availableRecordings,
        this.recordingAccent,
        (row) => row.usage_dialect,
      );
    },
    detailTitle() {
      return this.selectedSense && this.canPickSense
        ? `${entryTitle(this.entry)} · 第 ${this.selectedSense.sense_number} 义` : '词条详情';
    },
    heroSummary() {
      if (this.selectedSense) {
        return briefBookGloss(this.selectedSense.gloss, this.entry.book_sources);
      }
      if (!this.regionalReading) return '';
      const summary = briefBookGloss(this.entry?.summary, this.entry?.book_sources);
      if (summary) return summary;
      const senses = this.entry?.senses || [];
      if (senses.length !== 1) return '';
      return this.readerSenses[senses[0].id]?.gloss?.text || senses[0].gloss || '';
    },
    singleRegionalSense() {
      return this.regionalReading && this.entry?.senses?.length === 1;
    },
    heroConcept() {
      if (!this.singleRegionalSense || !this.heroSummary) return null;
      const links = senseConcepts(this.entry.senses[0].concepts, this.entry.book_sources);
      if (links?.length !== 1 || links[0].relation_type !== 'exact') return null;
      const [link] = links;
      if (!link.id || normalizedMeaning(link.label) !== normalizedMeaning(this.heroSummary)) {
        return null;
      }
      return !publicConceptNote(link.note) ? link : null;
    },
    heroSources() {
      return groupCitations(this.entry?.senses || [], this.senseSources);
    },
    shownSourceIds() {
      return this.heroSources.map((source) => source.id);
    },
    visibleSenses() { return this.entry?.senses || []; },
    bookSourcesLine() { return bookSourceLine(this.entry?.book_sources); },
    canSuggest() {
      return Boolean(this.entry?.visibility && this.entry.updated_at
        && this.entry.status !== 'redirected' && stationActionEnabled('correction'));
    },
    canCorrect() {
      return Boolean(this.caps.hasCorrections && stationActionEnabled('correction'));
    },
    pinyinToolEnabled() {
      return Boolean(this.caps.hasReadingScheme);
    },
    bookmarkIcon() {
      if (this.bookmarkRetry) return 'refresh';
      return this.entry?.is_bookmarked ? 'bookmark-filled' : 'bookmark';
    },
    shareType() {
      return canUseNativeMiniProgramShare() ? 'share' : '';
    },
    selectedSense() {
      return this.entry?.senses?.find((item) => (
        item.id === this.anchorSenseId && item.status === 'reviewed'
      ));
    },
    canPickSense() {
      return this.shareMessage && this.visibleSenses.length > 1
        && this.visibleSenses.some((item) => item.status === 'reviewed');
    },
    qqShare() { return Boolean(isQQMiniProgram() && this.shareMessage); },
    // #ifdef H5 || MP-WEIXIN || MP-XHS
    canMakePoster() {
      // #ifdef MP-WEIXIN || MP-XHS
      if (!canUseMiniPosterCanvas()) return false;
      // #endif
      return this.routeActive && this.entry?.id === this.id
        && eligibleEntry(this.entry, this.shareReadingId, this.selectedSense?.id);
    },
    // #endif
    showPreviewCard() {
      if (isWechatMiniProgram() && this.canMakePoster) return false;
      return Boolean(this.shareMessage?.imageUrl);
    },
    shareReadingId() {
      const current = this.regionalReading ? this.heroReading : null;
      const selected = this.selectedSense;
      if (!selected) return this.selectedReading || current?.id;
      const matched = this.phoneticGroups.find(({ senses }) => (
        senses.some(({ id }) => id === selected.id)
      ));
      return matched?.variant?.id || 0;
    },
    selectedEntryShare() {
      const basis = this.bookSourcesOpen && Boolean(this.bookSourcesLine);
      return entryShareMessage(this.entry, this.shareReadingId, basis, this.selectedSense?.id);
    },
    shareMessage() {
      if (!hasShareTarget() || this.loading || this.errorMessage) return null;
      return this.selectedEntryShare;
    },
  },
  watch: {
    // #ifdef H5
    // The reader is a slot. Its content can update without re-rendering this owner.
    loading() { this.$nextTick(this.measureEntry); },
    // #endif
    'entry.id': function closeSuggestion() { this.suggesting = false; },
    canSuggest(allowed) { if (allowed) this.resumeSuggestion(); },
    routeActive(active) {
      if (!active) this.suggesting = false;
      else this.resumeSuggestion();
    },
    'entry.usage_dialect.qualified_code': 'setDetailDialect',
    scopedRecordingDialect(id) {
      this.loadAccentRecordings(id);
    },
    shareMessage(message) {
      syncContentShareMenu(this, Boolean(message));
    },
  },
  // #ifdef H5
  mounted() { this.measureEntry(); },
  // #endif
  beforeUnmount() {
    this.unsubscribeBookmarks?.();
    this.spaceObserver?.disconnect();
  },
  methods: {
    // #ifdef H5
    measureEntry() {
      if (!this.$refs || typeof ResizeObserver === 'undefined') return;
      const element = this.$refs.entrySpace?.$el || this.$refs.entrySpace;
      if (element === this.entryElement) return;
      this.spaceObserver?.disconnect();
      this.entryElement = element;
      if (!element) return;
      // The reader can be embedded in a much narrower side pane than the viewport.
      this.spaceObserver = new ResizeObserver(([box]) => {
        if (box?.target === this.entryElement) this.wideEntry = box.contentRect.width >= 820;
      });
      this.spaceObserver.observe(element);
    },
    // #endif
    loadDetail(options = {}) {
      this.sheet = ['regions', 'family'].includes(options.sheet) ? options.sheet : 'senses';
      this.evidenceId = Number(options.proof_id) || null;
      this.stageCompact = false;
      this.selectedReading = 0;
      this.activePrefix = '';
      this.anchorSenseId = null;
      this.senseAnchor = '';
      this.id = Number(options.id) || null;
      this.basisRequested = options.basis === '1';
      this.bookSourcesOpen = this.basisRequested;
      if (/^[1-9][0-9]*$/.test(options.reading || '')) this.selectedReading = Number(options.reading);
      this.anchorCommentId = Number(options.comment) || null;
      this.anchorRootId = Number(options.root) || this.anchorCommentId;
      const senseId = Number(options.sense);
      if (Number.isSafeInteger(senseId) && senseId > 0) this.anchorSenseId = senseId;
      this.load();
    },
    showDetail() {
      refreshReadingAccent();
      this.discussionActive = true;
      this.unsubscribeBookmarks?.();
      this.unsubscribeBookmarks = subscribeEntryBookmarks(this.bookmarksChanged);
      if (this.readerLookupPending) {
        this.readerLookupPending = false;
        syncContentShareMenu(this, Boolean(this.shareMessage));
        return;
      }
      syncContentShareMenu(this, false);
      // 先完成页面激活，再刷新详情，避免提前卸载 Uni H5 的尺寸监听节点。
      if (this.id && this.entry) this.$nextTick(this.load);
    },
    disposeDetail() {
      this.unsubscribeBookmarks?.();
      this.stopRecordingPlayback();
      this.loadVersion += 1;
      this.accentRecordingLoad = null;
      this.readerEntryId = null;
    },
    // #ifdef MP-WEIXIN || MP-QQ || MP-XHS
    shareAppMessage() {
      if (isQQMiniProgram()) return qqContentShareMessage(this.shareMessage, 'entry');
      const { title, path } = this.shareMessage || defaultContentShareMessage();
      return { title, path, imageUrl: this.shareMessage?.imageUrl || WECHAT_SHARE_IMAGE };
    },
    // #endif
    // #ifdef MP-WEIXIN || MP-XHS
    shareTimeline() {
      const { title, query = 'id=' } = this.shareMessage || defaultContentShareMessage();
      return { title, query, imageUrl: this.shareMessage?.imageUrl || WECHAT_SHARE_IMAGE };
    },
    // #endif
    hideDetail() {
      this.discussionActive = false;
      this.unsubscribeBookmarks?.();
      this.stopRecordingPlayback();
    },
    onReachBottom() {
      if (this.loading || !this.entry) return;
      if (this.hasMoreRecordings && this.showRecordingCards && !this.recordingsError) {
        this.loadMoreRecordings();
      }
      this.$refs.discussion?.loadNextPage?.();
    },
    async viewRecordedWord(id) {
      if (Number(id) !== Number(this.id)) {
        goEntryDetail(id);
        return;
      }
      this.senseAnchor = '';
      await this.$nextTick();
      this.senseAnchor = 'entry-heading';
    },
    setDetailDialect(code) { this.detailDialect = code || ''; },
    openAccents() {
      const shown = this.missingAccent ? this.readingAccent : this.heroReading?.dialect;
      openPage(ROUTES.accents, { left: shown?.qualified_code });
    },
    onEntryScroll({ scrollTop }) {
      if (scrollTop > 120) this.stageCompact = true;
      if (scrollTop < 36) this.stageCompact = false;
    },
    async expandStage() {
      this.stageCompact = false;
      this.senseAnchor = '';
      await this.$nextTick();
      this.senseAnchor = 'entry-heading';
    },
    changeSheet(next) {
      this.stopRecordingPlayback();
      this.sheet = next;
      this.rememberSheet();
      this.expandStage();
    },
    toggleEvidence(id) {
      this.evidenceId = id;
      this.rememberSheet();
    },
    rememberSheet() {
      // This cursor belongs to the open reader, not the generated share card.
      if (!this.shareMessage || this.entry?.status !== 'reviewed') return;
      const query = [this.sheet !== 'senses' && `sheet=${this.sheet}`];
      const active = this.visibleSenses.find((item) => item.id === this.evidenceId);
      if (active?.status === 'reviewed') query.push(`proof_id=${active.id}`);
      const path = `${ROUTES.entryDetail}?id=${this.entry.id}&${query.filter(Boolean).join('&')}`;
      replaceReadingLink({ path }, ['sheet', 'proof_id']);
    },
    playCurrent() {
      if (this.routeActive) this.$refs.phoneticPlayers?.playHuman?.();
    },
    onReadingAvailability({ key, available }) {
      if (this.activeReadingGroup?.key !== key) return;
      this.humanAvailable = available === true;
      if (available !== null && this.pendingPlay === key) {
        this.pendingPlay = null;
        if (available) {
          this.$nextTick(() => {
            if (this.activeReadingGroup?.key === key) this.playCurrent();
          });
        }
      }
    },
    filterRegions(prefix) {
      if (prefix && !this.canFilterRegions) return;
      const rows = this.comparisonTabs.filter(({ value }) => matchesDialect(value.dialect, prefix));
      if (!rows.length) return;
      this.stopRecordingPlayback();
      this.$refs.familyAtlas?.stopPlayback?.();
      this.activePrefix = prefix;
      if (prefix) {
        const row = rows.find((tab) => tab.key === this.activeReadingGroup?.key) || rows[0];
        this.chooseReading(row.value);
      }
    },
    selectMapDialect(code) {
      // Only explicit marker choices narrow the tree. A tour can visit multiple branches.
      if (this.canFilterRegions && this.regionalDialects.some((d) => d.qualified_code === code)) {
        this.activePrefix = code;
      }
    },
    selectAndPlay(group) {
      if (!group?.variant) return;
      const same = this.activeReadingGroup?.key === group.key;
      this.chooseReading(group);
      if (same) this.playCurrent();
      else {
        this.humanAvailable = false;
        this.pendingPlay = group.key;
      }
    },
    chooseReading(group) {
      this.stopRecordingPlayback();
      // The headword and sense bindings always retain the full set of readings.
      if (!matchesDialect(group.dialect, this.activePrefix)) this.activePrefix = '';
      if (group.key !== this.activeReadingGroup?.key) this.humanAvailable = false;
      this.selectedReading = group.variant.id;
      this.senseAnchor = '';
      const senses = [...group.senses, ...(group.uncertainSenses || [])];
      if (this.selectedSense && this.selectedSense.bound_pronunciation_id !== null
        && !senses.some(({ id }) => id === this.selectedSense.id)) {
        const meaning = exactMeaning(this.selectedSense);
        const peer = meaning && group.senses.find((sense) => exactMeaning(sense) === meaning);
        this.anchorSenseId = peer?.id || null;
      }
      replaceReadingLink(this.selectedEntryShare, ['reading', 'sense']);
    },
    toggleRecordingList() {
      if (this.recordingsOpen) this.stopRecordingPlayback();
      this.recordingsOpen = !this.recordingsOpen;
    },
    readingSpeech(group) {
      return this.caps.hasCityTts && group.dialect?.qualified_code === CITY_DIALECT
        ? citationSpeechPayload(group.variant, group.writing, CITY_DIALECT) : null;
    },
    recordReading(variant) { this.continueChain(variant?.dialect?.id, variant?.id); },
    compareConcept() {
      if (!this.heroConcept) return;
      this.rememberReaderPlace();
      openConcept(this.heroConcept.id, this.heroConcept.code);
    },
    correctSense(id) {
      if (this.canCorrect) {
        openPage(ROUTES.record, { entry_id: this.entry.id, sense_id: id, tab: 'correct' });
      }
    },
    resumeSuggestion() {
      if (!this.routeActive || !this.canSuggest || this.entry?.id !== this.id) return;
      const task = peekResumedTask();
      if (task?.action !== 'suggest_entry' || String(task.context?.entryId) !== String(this.id)) return;
      clearResumedTask();
      this.suggesting = true;
    },
    correctEntry() {
      if (this.canSuggest && requireAuth('suggest_entry', {
        page: 'entry_detail', entryId: this.entry.id,
      })) this.suggesting = true;
    },
    stopRecordingPlayback() {
      this.pendingPlay = null;
      if (!this.$refs) return;
      this.$refs.projectionPlayer?.stopPlayback?.();
      [this.$refs.phoneticPlayers, this.$refs.recordingCards, this.$refs.meaningList]
        .flat().forEach((player) => {
          player?.stopPlayback?.();
        });
    },
    entryTitle,
    readerExamples(sense) {
      const examples = this.readerSenses[sense.id]?.examples ?? sense.examples;
      return Array.isArray(examples) ? examples : [];
    },
    canFoldExampleSources(sense) {
      if (!this.heroSources.length) return false;
      return this.readerExamples(sense).every((example) => (
        example?.source?.id && this.heroSources.some((item) => (
          item.id === example.source.id && this.readerSources[item.id]?.original_text
        ))
      ));
    },
    senseSources(sense) {
      const sources = this.readerSenses[sense.id]?.sources || sense.sources;
      return Array.isArray(sources) ? sources : [];
    },
    rememberReaderPlace() {
      this.readerLookupPending = true;
    },
    async loadReader(entryId, page = 1, version = this.loadVersion) {
      if (page === 1) {
        if (this.readerEntryId === entryId) return;
        this.readerEntryId = entryId;
        this.readerSenses = {};
        this.readerHeading = null;
        this.readerDefinition = null;
        this.readerSources = {};
      }
      try {
        const reader = await getLexiconReader({ entry_id: entryId, page });
        if (this.loadVersion !== version || this.readerEntryId !== entryId
          || this.id !== entryId) return;
        if (page === 1) {
          this.readerHeading = reader.heading;
          this.readerDefinition = reader.definition;
        }
        this.readerSenses = { ...this.readerSenses, ...indexReaderItems(reader.senses) };
        this.readerSources = { ...this.readerSources, ...indexReaderItems(reader.sources) };
        if (reader.next) this.loadReader(entryId, page + 1);
      } catch {
        if (this.loadVersion === version && page === 1 && this.readerEntryId === entryId) {
          this.readerEntryId = null;
        }
      }
    },
    pickSense(id) {
      this.activePrefix = '';
      this.anchorSenseId = this.anchorSenseId === id ? null : id;
      const match = this.senseRows.find((row) => row.sense.id === this.anchorSenseId)?.binding;
      if (match && this.activeReadingGroup?.key !== match.key) {
        this.chooseReading(match.value);
        return;
      }
      replaceReadingLink(this.selectedEntryShare, ['reading', 'sense']);
    },
    previewCard() {
      const current = this.shareMessage?.imageUrl;
      if (current) uni.previewImage({ current, urls: [current] });
    },
    openReview() {
      openPage(ROUTES.entryReview, { entry_id: this.id });
    },
    statusLabel: entryStatusLabel,
    chooseWriting(text) {
      this.previewWriting = text === this.entry.display_writing ? '' : text;
      this.orthographyOpen = false;
      // #ifdef H5
      this.$nextTick(() => {
        const toggle = this.$refs.orthographyToggle?.$el;
        toggle?.focus?.({ preventScroll: true });
      });
      // #endif
    },
    async load() {
      this.previewWriting = '';
      this.orthographyOpen = false;
      if (!this.id) {
        this.loading = false;
        this.errorMessage = '缺少词条编号';
        return;
      }
      this.loadVersion += 1;
      const version = this.loadVersion;
      this.loading = true;
      this.errorMessage = '';
      this.stopRecordingPlayback();
      this.humanAvailable = false;
      this.readerEntryId = null;
      this.readerSenses = {};
      this.readerHeading = null;
      this.readerDefinition = null;
      this.readerSources = {};
      this.recordings = [];
      this.accentRecordingLoad = null;
      this.recordingPage = 0;
      this.recordingsLoading = false;
      this.recordingsError = '';
      this.hasMoreRecordings = false;
      const recordings = this.loadRecordings(1);
      // #ifdef H5
      this.adminViewer = null;
      const viewer = detailAdminViewer();
      // #endif
      try {
        const entry = await getEntry(this.id, { include_writing_index: 1 });
        if (version !== this.loadVersion) return;
        const alias = entry.transcription_alias;
        if (alias && alias.entry === this.id && entry.id !== this.id) {
          this.id = entry.id;
          const [oldReading, reading] = alias.reading;
          const [oldSense, sense] = alias.sense;
          if (this.selectedReading === oldReading) this.selectedReading = reading;
          if (this.anchorSenseId === oldSense) this.anchorSenseId = sense;
          await this.load();
          return;
        }
        this.entry = entry;
        if (!this.canFilterRegions
          || !matchesDialect(this.activeReadingGroup?.dialect, this.activePrefix)) {
          this.activePrefix = '';
        }
        // #ifdef H5
        if (entry.admin_url) this.adminViewer = viewer;
        // #endif
        if (entry.senses?.length || entry.evidence_count) this.loadReader(entry.id);
        observeSharedOpen(entryShareMessage(entry)?.path);
        this.$nextTick(this.resumeSuggestion);
        await this.resumeBookmark();
      } catch (error) {
        if (version === this.loadVersion && !returnFromUnavailable(error.statusCode)) {
          this.errorMessage = '词条暂时无法读取';
        }
      } finally {
        if (version === this.loadVersion) this.loading = false;
      }
      if (this.basisRequested && version === this.loadVersion && !this.errorMessage) {
        this.basisRequested = false;
        this.$nextTick(() => { this.senseAnchor = 'entry-evidence'; });
      }
      await recordings;
      // A resolved meaning is already shown under the headword. Keep the
      // writing and accent visible when a recipient opens a shared link.
      if (version === this.loadVersion && !this.senseAnchor && !this.errorMessage
        && !this.selectedSense && this.visibleSenses.some((s) => s.id === this.anchorSenseId)) {
        this.senseAnchor = `entry-sense-${this.anchorSenseId}`;
      }
    },
    loadMoreRecordings() {
      if (this.loading || !this.hasMoreRecordings) return undefined;
      return this.loadRecordings(this.recordingPage + 1);
    },
    async loadAccentRecordings(dialectId) {
      this.accentRecordingLoad = null;
      if (!dialectId || !this.id) return;
      this.accentRecordingAttempt += 1;
      const attempt = this.accentRecordingAttempt;
      this.accentRecordingLoad = { attempt, pending: true, rows: [] };
      try {
        const response = await listRecordings({
          entry_id: this.id,
          dialect_id: dialectId,
          dialect_scope: 'subtree',
          page: 1,
          page_size: 50,
        });
        if (this.accentRecordingLoad?.attempt === attempt) {
          this.accentRecordingLoad.rows = pageResults(response);
        }
      } catch {
        // The ordinary recording list remains available when the scoped lookup fails.
      } finally {
        if (this.accentRecordingLoad?.attempt === attempt) this.accentRecordingLoad.pending = false;
      }
    },
    async loadRecordings(page) {
      if (this.recordingsLoading) return;
      const version = this.loadVersion;
      const entryId = this.id;
      this.recordingsLoading = true;
      this.recordingsError = '';
      try {
        const response = await listRecordings({ entry_id: entryId, page, page_size: 50 });
        if (version !== this.loadVersion || entryId !== this.id) return;
        const existing = page === 1 ? [] : this.recordings;
        const seen = new Set(existing.map((item) => item.id));
        const additions = pageResults(response).filter((item) => {
          if (seen.has(item.id)) return false;
          seen.add(item.id);
          return true;
        });
        this.recordings = [...existing, ...additions];
        this.recordingPage = page;
        this.hasMoreRecordings = Boolean(response?.next);
      } catch (error) {
        if (version === this.loadVersion && entryId === this.id) {
          this.recordingsError = page === 1
            ? '乡音暂时无法读取'
            : '更多乡音暂时没加载出来，已显示的录音仍可播放。请重试。';
        }
      } finally {
        if (version === this.loadVersion && entryId === this.id) this.recordingsLoading = false;
      }
    },
    quickRecordChain() {
      this.continueChain(null, this.activePronId, { quick: true });
    },
    continueChain(dialectId, pronId, { quick = false } = {}) {
      if (!requireAuth('record_recording', {
        page: 'entry_detail',
        entryId: this.id,
        ...(dialectId ? { dialectId } : {}),
        ...(pronId ? { pronId } : {}),
        ...(quick ? { quick: '1' } : {}),
      })) return;
      goRecord({
        entry_id: this.id,
        ...(dialectId ? { dialect_id: dialectId } : {}),
        ...(pronId ? { pron_id: pronId } : {}),
        ...(quick ? { quick: '1' } : {}),
      });
    },
    async resumeBookmark() {
      const task = peekResumedTask();
      if (task?.action !== 'bookmark_entry' || String(task.context.entryId) !== String(this.id)) return;
      if (this.bookmarkBusy || this.bookmarkRetry) return;
      if (this.entry.is_bookmarked) {
        clearResumedTask();
        return;
      }
      const { id } = this;
      const userId = uni.getStorageSync('id');
      const stillCurrent = () => this.id === id && uni.getStorageSync('id') === userId
        && task.createdAt === peekResumedTask()?.createdAt;
      this.bookmarkBusy = true;
      try {
        const result = await bookmarkEntry(id);
        if (!stillCurrent()) return;
        this.entry.is_bookmarked = result.bookmarked;
        clearResumedTask();
        publishEntryBookmarkChange(id, this);
        notifySuccess({ title: '已收藏词条' });
      } catch (error) {
        if (!stillCurrent() || returnFromUnavailable(error.statusCode)) return;
        this.bookmarkRetry = true;
      } finally {
        this.bookmarkBusy = false;
      }
    },
    bookmarksChanged(id, source) {
      if (this.id === id && (source !== this || this.loading)) this.load();
    },
    async toggleBookmark() {
      if (this.bookmarkBusy || !this.entry) return;
      if (!requireAuth('bookmark_entry', { page: 'entry_detail', entryId: this.id })) return;
      if (this.bookmarkRetry) {
        this.bookmarkRetry = false;
        await this.resumeBookmark();
        return;
      }
      const { id, entry } = this;
      const action = entry.is_bookmarked ? unbookmarkEntry : bookmarkEntry;
      this.bookmarkBusy = true;
      try {
        const result = await action(id);
        const current = this.id === id && this.entry === entry;
        if (current) this.entry.is_bookmarked = result.bookmarked;
        publishEntryBookmarkChange(id, current ? this : null);
        notifySuccess({ title: result.bookmarked ? '已收藏词条' : '已取消收藏' });
      } catch (error) {
        notify({ title: error?.message || '收藏状态更新失败，请重试' });
      } finally {
        this.bookmarkBusy = false;
      }
    },
    openPinyinGuide(dialect) {
      openPage(ROUTES.phonologyFilter, { dialect, tool: 'pinyin' });
    },
  },
};
</script>

<style scoped>
.entry-detail,
.recording-list {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 24rpx;
}

.entry-detail {
  overflow-wrap: anywhere;
  width: 100%;
  max-width: 46rem;
  margin-inline: auto;
}

.entry-detail__first-recording {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 8px;
  font-size: 14px;
  color: var(--text-secondary-color);
}
.entry-quick-follow {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-2);
  margin-bottom: var(--space-3);
  padding: var(--space-2) var(--space-3);
  border-radius: var(--radius-md);
  background: var(--accent-subtle-color);
}
.entry-quick-follow__copy {
  display: grid;
  gap: 4rpx;
  min-width: 0;
}
.entry-quick-follow__title {
  color: var(--accent-color);
  font-size: var(--font-size-sm);
  font-weight: 700;
}
.entry-quick-follow__desc {
  color: var(--text-secondary-color);
  font-size: var(--font-size-xs);
  line-height: 1.45;
}
.entry-detail--regional {
  gap: var(--space-3);
}
.entry-sheet { min-width: 0; display: grid; gap: var(--space-3); }
.entry-detail { overflow-anchor: none; }
.entry-orthography {
  max-width: 54%;
  min-width: 0;
  margin: 0 0 0 auto;
  white-space: nowrap;
  font-size: var(--font-size-sm);
}
.entry-orthography__label {
  display: inline-block;
  max-width: 10em;
  overflow: hidden;
  text-overflow: ellipsis;
  vertical-align: bottom;
}
.entry-orthography__short { display: none; }
@media (max-width: 620px) {
  .entry-orthography--many .entry-orthography__label,
  .entry-orthography__count { display: none; }
  .entry-orthography__short { display: inline; }
  .entry-orthography__label { max-width: 7em; }
}
.entry-hero__heading:empty { display: none; }
.entry-hero__heading :deep(.reading-tabs) { min-width: 0; flex: 1; }
.entry-reading-panel :deep(.phonetic-group__header) { justify-content: center; }
.entry-hero__title.phonetic-group { font: inherit; }
.entry-hero__gloss {
  color: var(--text-color);
  font-size: var(--font-size-lg);
  font-weight: 700;
  line-height: 1.5;
}
.entry-hero__source-line {
  padding: var(--space-2);
  border-inline-start: 2px solid var(--border-color);
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
  line-height: 1.55;
  overflow-wrap: anywhere;
}
.entry-detail--regional .entry-hero__share { margin-top: 0; }
.entry-reading-panel { display: grid; gap: var(--space-2); min-width: 0; }
/* #ifdef H5 */
.entry-detail { max-width: 72rem; }
.entry-detail--dual {
  grid-template-columns: minmax(0, 1.1fr) minmax(0, 1fr);
  align-items: start;
}
.entry-detail--dual > :not(.entry-insight) { grid-column: 1; min-width: 0; }
.entry-detail--dual > .entry-insight {
  position: sticky;
  top: var(--space-2);
  grid-column: 2;
  grid-row: 1 / span 4;
  max-height: calc(100vh - 140px);
  overflow-y: auto;
}
.recording-list {
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 250px), 1fr));
}
/* #endif */

.entry-hero__heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
}
.entry-hero__heading > :first-child { min-width: 0; }
.entry-hero__spelling {
  display: flex;
  justify-content: flex-end;
  margin-top: var(--space-1);
}
.detail-section,
.detail-actions {
  padding: 28rpx;
  border-radius: var(--radius-lg);
  background: var(--surface-color);
  border: 1rpx solid var(--border-color);
}

.detail-section__heading {
  display: flex;
  justify-content: space-between;
  gap: 16rpx;
  flex-wrap: wrap;
}

.entry-hero__eyebrow,
.detail-section__label {
  color: var(--accent-color);
  font-size: 21rpx;
  font-weight: 800;
  letter-spacing: 2rpx;
}

.entry-hero__title {
  font-family: 'Box Rare Han', STSong, SimSun, serif;
  font-size: 54rpx;
  font-weight: 900;
  overflow-wrap: anywhere;
}

.detail-section__title {
  margin-top: 6rpx;
  font-family: 'Box Rare Han', STSong, SimSun, serif;
  font-size: var(--font-size-lg);
  font-weight: 800;
}

.detail-section__heading {
  align-items: flex-start;
}

.detail-section__pending {
  margin-top: 22rpx;
  padding: 20rpx;
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
  color: var(--text-secondary-color);
  line-height: 1.6;
}

.status-badge {
  align-self: flex-start;
  padding: 7rpx 14rpx;
  border-radius: var(--radius-pill);
  background: var(--accent-subtle-color);
  color: var(--accent-color);
  font-size: 21rpx;
  font-weight: 800;
}

.recording-list,
.detail-section--recordings :deep(.empty-state) {
  margin-top: 22rpx;
}

.detail-section--recordings :deep(.recording-card) {
  background: var(--surface-subtle-color);
}

.entry-identity__label {
  color: var(--accent-color);
  font-size: 22rpx;
  font-weight: 800;
}

.detail-actions {
  display: grid;
  gap: 24rpx;
  border-color: var(--border-color);
}

.detail-actions__buttons {
  display: grid;
  gap: 14rpx;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 130px), 1fr));
}
.reading-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
}
.reading-actions .entry-evidence { flex-basis: 100%; min-width: 0; }
.entry-evidence {
  display: grid;
  justify-items: start;
  gap: 10px;
  padding-block: 10px;
}
.entry-evidence__counts { color: var(--text-secondary-color); font-size: 14px; }
.reading-actions .base-button { margin: 0; }
</style>
