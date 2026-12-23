<template>
  <PageShell
    :title="detailTitle"
    :scroll-into-view="senseAnchor"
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
      class="entry-detail"
      :class="{ 'entry-detail--regional': regionalReading }"
    >
      <view
        id="entry-heading"
        class="entry-hero"
        data-detail-section="meaning"
      >
        <view
          v-if="entry.status !== 'reviewed'"
          class="entry-hero__eyebrow"
        >
          {{ statusLabel(entry.status) }}
        </view>
        <DialectLabel
          v-if="!regionalReading"
          :dialect="entry.usage_dialect"
          mode="detail"
        />
        <view class="entry-hero__heading">
          <ReaderText
            class="entry-hero__title"
            :text="entryTitle(entry)"
            :headword="entry.display_writing"
            :tokens="readerHeading?.tokens"
            :entry-id="entry.id"
            @lookup="rememberReaderPlace"
          />
          <!-- #ifdef H5 || MP-WEIXIN -->
          <LexiconPoster
            v-if="canMakePoster"
            :id="entry.id"
            :key="[entry.id, shareReadingId, selectedSense?.id].join('-')"
            kind="entry"
            :reading="shareReadingId"
            :sense="selectedSense?.id"
          />
          <!-- #endif -->
        </view>
        <ReadingHeadword
          v-if="projection?.inferred"
          :writing="entryTitle(entry)"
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
        <view
          v-if="!phoneticGroups.length && entry.summary"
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
        <UsageSignalNote
          v-if="routeActive && entry.id"
          :entry-id="entry.id"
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

      <view
        v-if="phoneticGroups.length || canCompareAccents"
        class="entry-detail__readings"
        data-detail-section="pronunciation"
      >
        <view class="detail-section__heading">
          <view class="detail-section__title">
            {{ pronunciationHeading }}
          </view>
          <BaseButton
            v-if="canCompareAccents"
            size="small"
            variant="ghost"
            text="比较地区口音"
            @click="openAccents"
          />
        </view>
        <ReadingPointTabs
          :rows="readingTabs"
          :active-key="activeReadingGroup?.key"
          id-prefix="entry-reading"
          label="词条读音"
          panel-id="entry-reading-panel"
          @choose="chooseReading"
        />
        <text
          v-if="canPickSense"
          class="sense-pick-note"
        >
          {{ selectedSense ? '再点已选序号可取消' : '点序号选择分享的词义' }}
        </text>
        <view
          id="entry-reading-panel"
          class="entry-reading-panel"
          :role="readingTabs.length > 1 ? 'tabpanel' : undefined"
          :aria-labelledby="activeReadingTab"
        >
          <EntryPhoneticGroup
            v-for="group in visiblePhoneticGroups"
            ref="phoneticPlayers"
            :key="group.key"
            :group="group"
            :context-dialect="readingAccent || entry.usage_dialect"
            :tts-payload="readingSpeech(group)"
            :allow-contribute-prompt="Boolean(group.variant)"
            hide-writing
            @request-record="recordReading"
          >
            <template #sense="{ sense, displayGloss }">
              <view
                :id="`entry-sense-${sense.id}`"
                class="sense-row"
                :class="{
                  'sense-row--highlight': sense.id === anchorSenseId,
                  'sense-row--single': singleRegionalSense,
                }"
              >
                <BaseButton
                  v-if="canPickSense && sense.status === 'reviewed'"
                  class="sense-row__choice"
                  shape="circle"
                  size="small"
                  :variant="sense.id === selectedSense?.id ? 'primary' : 'ghost'"
                  :aria-pressed="sense.id === selectedSense?.id ? 'true' : 'false'"
                  :aria-label="`选择第 ${sense.sense_number} 条释义用于分享`"
                  :text="String(sense.sense_number)"
                  @click="pickSense(sense.id)"
                />
                <text
                  v-else-if="!singleRegionalSense"
                  class="sense-row__number"
                >
                  {{ sense.sense_number }}
                </text>
                <view>
                  <view class="sense-row__definition">
                    <ReaderText
                      v-if="displayedSenseGloss(sense, displayGloss)"
                      class="sense-row__gloss"
                      :text="senseText(sense, displayGloss)"
                      :tokens="senseTokens(sense, displayGloss)"
                      :headword="entry.display_writing"
                      :entry-id="entry.id"
                      @lookup="rememberReaderPlace"
                    />
                    <ReadingDoubt v-if="sense.readingUncertain" />
                  </view>
                  <view
                    v-if="sense.usage_note"
                    class="sense-row__note"
                  >
                    {{ sense.usage_note }}
                  </view>
                  <SenseExamples
                    :examples="readerExamples(sense)"
                    :compounds="sense.compounds"
                    :compact="canFoldExampleSources(sense)"
                    :headword="entry.display_writing || ''"
                    :entry-id="entry.id"
                    @lookup="rememberReaderPlace"
                  />
                  <SenseConcepts
                    v-if="!regionalReading || (sense.concepts?.length && !heroConcept)"
                    :concepts="senseConcepts(sense.concepts, entry.book_sources)"
                    @lookup="rememberReaderPlace"
                  />
                </view>
              </view>
            </template>
          </EntryPhoneticGroup>
        </view>
      </view>

      <view
        class="detail-section detail-section--recordings"
        data-detail-section="recordings"
      >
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

      <view
        v-if="showWritings"
        class="detail-section"
      >
        <view
          class="writing-block"
        >
          <view class="detail-section__label">
            收录写法
          </view>
          <view class="chip-list">
            <view
              v-for="writing in entry.writings"
              :key="writing.id"
              class="detail-chip"
            >
              {{ writing.writing.text }} · {{ writingTypeLabel(writing.writing.form_type) }}
            </view>
          </view>
        </view>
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
      <EntryLexicon
        :key="`lexicon-${entry.id}`"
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
            v-if="canCorrect"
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
  </PageShell>
</template>

<script>
import { ref } from 'vue';
import { publishEntryBookmarkChange, subscribeEntryBookmarks } from '@/services/entryBookmarkChanges';
import entryStatusLabel from '@/utils/entryStatusLabel';
import { useDialectCapabilities } from '@/services/dialectCapabilities';
import { CITY_DIALECT } from '@/services/citySpeech';
import { observeSharedOpen } from '@/services/shareObservation';
import ReadingHeadword from '@/components/lexicon/ReadingHeadword.vue';
import ReadingDoubt from '@/components/lexicon/ReadingDoubt.vue';
import ReadingPointTabs from '@/components/lexicon/ReadingPointTabs.vue';
import readingTab from '@/components/lexicon/readingTab';
import replaceReadingLink from '@/services/readingSelectionLink';
import { preferVariant } from '@/utils/regionalReadings';
import EntryPhoneticGroup from '@/components/lexicon/EntryPhoneticGroup.vue';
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
import { isHinghwaDialect, readingLocation } from '@/utils/dialectTree';
import { readingPlace } from '@/utils/readingContext';
import { bookSourceLine, briefBookGloss, publicConceptNote } from '@/utils/lexiconPresentation';
import SenseConcepts from '@/components/SenseConcepts.vue';
import SenseExamples from '@/components/SenseExamples.vue';
import EntryLexicon from '@/components/lexicon/EntryLexicon.vue';
// #ifdef H5 || MP-WEIXIN
import LexiconPoster from '@/components/lexicon/LexiconPoster.vue';
import { eligibleEntry } from '@/services/lexiconPoster';
// #endif
// #ifdef MP-WEIXIN
import { canUseMiniPosterCanvas } from '@/utils/miniPosterCanvas';
// #endif
import ReaderText from '@/components/lexicon/ReaderText.vue';
import DiscussionThread from '@/components/DiscussionThread.vue';
import CollectionPicker from '@/components/CollectionPicker.vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import UnavailableContent from '@/components/UnavailableContent.vue';
import DialectLabel from '@/components/DialectLabel.vue';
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
// #ifdef H5
import DetailAdminLink, { detailAdminViewer, watchDetailLogin } from './DetailAdminLink.vue';
// #endif
import { detailBody } from './detailLifecycle';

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
    EntryPhoneticGroup,
    // #ifdef H5 || MP-WEIXIN
    LexiconPoster,
    // #endif
    ReadingHeadword,
    ReadingDoubt,
    ReadingPointTabs,
    SenseExamples,
    EntryLexicon,
    ReaderText,
    SourceCitations,
    SenseConcepts,
    DiscussionThread,
    CollectionPicker,
    BaseButton,
    BaseLoading,
    DialectLabel,
    EmptyState,
    UnavailableContent,
    EntryRecordingCard,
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
      selectedReading: 0,
      anchorCommentId: null,
      anchorRootId: null,
      anchorSenseId: null,
      senseAnchor: '',
      entry: null,
      // #ifdef H5
      adminViewer: null,
      // #endif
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
    pronunciationHeading() {
      if (!this.orderedVariants.length) return '词义与用法';
      const regions = new Set(this.orderedVariants.map(({ dialect }) => (
        readingLocation(dialect || this.entry.usage_dialect, true)
      )).filter(Boolean));
      return regions.size > 1 ? '各地读音' : '读音';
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
    visiblePhoneticGroups() {
      const activeKey = this.activeReadingGroup?.key;
      const order = new Map(this.visibleSenses.map(({ id }, index) => [id, index]));
      return this.displayPhoneticGroups.filter((group) => !group.variant || group.key === activeKey)
        .map((group) => {
          if (!group.uncertainSenses?.length) return group;
          const senses = [...group.senses, ...group.uncertainSenses]
            .sort((a, b) => order.get(a.id) - order.get(b.id));
          return { ...group, senses };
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
          projection: group === this.activeReadingGroup ? this.projection : null,
          local: this.readingAccent || this.entry.usage_dialect,
          value: group,
        })];
      });
    },
    activeReadingTab() {
      const index = this.readingTabs.findIndex(({ key }) => key === this.activeReadingGroup?.key);
      return this.readingTabs.length > 1 && index >= 0 ? `entry-reading-${index}` : undefined;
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
    showWritings() {
      const forms = this.entry?.writings || [];
      const only = forms[0]?.writing;
      return forms.length && (!this.regionalReading || forms.length > 1
        || only?.text !== this.entry?.display_writing || only?.form_type !== 'uncertain');
    },
    canCorrect() {
      return Boolean(this.caps.hasCorrections);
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
    // #ifdef H5 || MP-WEIXIN
    canMakePoster() {
      // #ifdef MP-WEIXIN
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
    'entry.usage_dialect.qualified_code': 'setDetailDialect',
    scopedRecordingDialect(id) {
      this.loadAccentRecordings(id);
    },
    shareMessage(message) {
      syncContentShareMenu(this, Boolean(message));
    },
  },
  beforeUnmount() { this.unsubscribeBookmarks?.(); },
  methods: {
    loadDetail(options = {}) {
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
    // #ifdef MP-WEIXIN || MP-QQ
    shareAppMessage() {
      if (isQQMiniProgram()) return qqContentShareMessage(this.shareMessage, 'entry');
      const { title, path } = this.shareMessage || defaultContentShareMessage();
      return { title, path, imageUrl: this.shareMessage?.imageUrl || WECHAT_SHARE_IMAGE };
    },
    // #endif
    // #ifdef MP-WEIXIN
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
    chooseReading(group) {
      this.stopRecordingPlayback();
      this.selectedReading = group.variant.id;
      this.senseAnchor = '';
      const senses = [...group.senses, ...(group.uncertainSenses || [])];
      if (this.selectedSense && !senses.some(({ id }) => id === this.selectedSense.id)) {
        this.anchorSenseId = null;
      }
      replaceReadingLink(this.selectedEntryShare, ['reading', 'sense']);
    },
    toggleRecordingList() {
      if (this.recordingsOpen) this.stopRecordingPlayback();
      this.recordingsOpen = !this.recordingsOpen;
    },
    senseConcepts,
    readingSpeech(group) {
      return this.caps.hasCityTts && group.dialect?.qualified_code === CITY_DIALECT
        ? citationSpeechPayload(group.variant, group.writing, CITY_DIALECT) : null;
    },
    recordReading(variant) { this.continueChain(variant?.dialect?.id, variant?.id); },
    displayedSenseGloss(sense, displayGloss) {
      return sense.readingUncertain ? sense.gloss : displayGloss;
    },
    senseText(sense, displayGloss) {
      const gloss = this.displayedSenseGloss(sense, displayGloss);
      if (gloss !== sense.gloss) return gloss;
      return this.readerSenses[sense.id]?.gloss?.text ?? gloss;
    },
    senseTokens(sense, displayGloss) {
      const gloss = this.displayedSenseGloss(sense, displayGloss);
      return gloss === sense.gloss ? this.readerSenses[sense.id]?.gloss?.tokens : [];
    },
    compareConcept() {
      if (!this.heroConcept) return;
      this.rememberReaderPlace();
      openConcept(this.heroConcept.id, this.heroConcept.code);
    },
    correctEntry() {
      openPage(ROUTES.record, { entry_id: this.entry.id, tab: 'correct' });
    },
    stopRecordingPlayback() {
      [this.$refs.phoneticPlayers, this.$refs.recordingCards]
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
    async loadReader(entryId, page = 1) {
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
        if (this.readerEntryId !== entryId || this.id !== entryId) return;
        if (page === 1) {
          this.readerHeading = reader.heading;
          this.readerDefinition = reader.definition;
        }
        this.readerSenses = { ...this.readerSenses, ...indexReaderItems(reader.senses) };
        this.readerSources = { ...this.readerSources, ...indexReaderItems(reader.sources) };
        if (reader.next) this.loadReader(entryId, page + 1);
      } catch {
        if (page === 1 && this.readerEntryId === entryId) this.readerEntryId = null;
      }
    },
    pickSense(id) {
      this.anchorSenseId = this.anchorSenseId === id ? null : id;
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
    writingTypeLabel(type) {
      return {
        orthographic: '汉字正字',
        popular: '俗写',
        loan: '借字',
        phonetic: '拟音',
        romanization: '罗马字',
        uncertain: '待考写法',
      }[type] || '其他写法';
    },
    async load() {
      if (!this.id) {
        this.loading = false;
        this.errorMessage = '缺少词条编号';
        return;
      }
      this.loadVersion += 1;
      const version = this.loadVersion;
      this.loading = true;
      this.errorMessage = '';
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
        this.entry = entry;
        // #ifdef H5
        if (entry.admin_url) this.adminViewer = viewer;
        // #endif
        if (entry.senses?.length || entry.evidence_count) this.loadReader(entry.id);
        observeSharedOpen(entryShareMessage(entry)?.path);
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
    continueChain(dialectId, pronId) {
      if (!requireAuth('record_recording', {
        page: 'entry_detail',
        entryId: this.id,
        ...(dialectId ? { dialectId } : {}),
        ...(pronId ? { pronId } : {}),
      })) return;
      goRecord({
        entry_id: this.id,
        ...(dialectId ? { dialect_id: dialectId } : {}),
        ...(pronId ? { pron_id: pronId } : {}),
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
.entry-detail--regional {
  gap: var(--space-3);
}
.entry-detail--regional .entry-hero {
  padding: var(--space-4);
  border-inline-start: 4px solid var(--accent-color);
}
.entry-hero__gloss {
  color: var(--text-color);
  font-size: var(--font-size-lg);
  font-weight: 700;
  line-height: 1.5;
}
.sense-row--single :deep(.sense-examples) {
  margin-top: 0;
}
.sense-row--single :deep(.sense-examples__item) {
  border-inline-start-color: var(--accent-color);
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
.entry-detail__readings {
  display: grid;
  gap: var(--space-2);
  min-width: 0;
}
/* #ifdef H5 */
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
.entry-hero,
.detail-section,
.detail-actions {
  padding: 28rpx;
  border-radius: var(--radius-lg);
  background: var(--surface-color);
  border: 1rpx solid var(--border-color);
}

.entry-hero {
  display: grid;
  justify-items: start;
  gap: var(--space-2);
  background: var(--surface-color);
  border-inline-start: 4px solid var(--accent-color);
}

.detail-section__heading {
  display: flex;
  justify-content: space-between;
  gap: 16rpx;
  flex-wrap: wrap;
}

.sense-row__note {
  color: var(--muted-color);
  font-size: 22rpx;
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

.sense-row {
  display: flex;
  gap: 18rpx;
}

.sense-pick-note {
  margin-inline-start: var(--space-2);
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
  font-weight: 400;
}
.sense-row__choice {
  flex: 0 0 auto;
  margin: 0;
  align-self: flex-start;
}
.sense-row__number {
  flex: 0 0 auto;
  color: var(--accent-color);
  font-weight: 900;
}

.sense-row--highlight {
  padding: 16rpx;
  border: 1rpx solid var(--accent-color);
  border-radius: var(--radius-md);
  background: var(--accent-subtle-color);
}

.sense-row__definition {
  display: flex;
  align-items: baseline;
  gap: 8px;
}
.sense-row__gloss {
  min-width: 0;
  font-weight: 700;
}

.sense-row__note {
  margin-top: 8rpx;
  line-height: 1.5;
}

.chip-list {
  display: flex;
  gap: 12rpx;
  flex-wrap: wrap;
  margin-top: 18rpx;
}

.detail-chip {
  padding: 10rpx 16rpx;
  border-radius: var(--radius-pill);
  background: var(--surface-subtle-color);
  color: var(--text-secondary-color);
  font-size: 22rpx;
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
.sense-row > view { min-width: 0; }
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
