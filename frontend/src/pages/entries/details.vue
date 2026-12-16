<template>
  <PageShell
    :title="detailTitle"
    :scroll-into-view="senseAnchor"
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
        <ReadingHeadword
          v-if="regionalReading"
          :writing="entryTitle(entry)"
          :entry="entry"
          :variant="heroReading"
          hide-source
        />
        <view
          v-else
          class="entry-hero__title"
        >
          {{ entryTitle(entry) }}
        </view>
        <view class="entry-hero__summary">
          <text
            v-if="missingAccent"
            class="entry-hero__source-line"
          >
            {{ missingAccentNotice }}
          </text>
          <view
            v-if="heroSummary"
            class="entry-hero__meaning"
          >
            <ReaderText
              class="entry-hero__gloss"
              :text="heroSummary"
              :tokens="heroTokens"
              :entry-id="entry.id"
              @lookup="rememberReaderPlace"
            />
          </view>
          <view v-else-if="!regionalReading">
            {{ entry.summary || '大意待补充' }}
          </view>
          <AccentRecordings
            v-if="heroRecordings.length"
            ref="heroPlayer"
            :key="heroRecordingLabel"
            compact
            :recordings="heroRecordings"
            :label="heroRecordingLabel"
          />
          <CitySpeechExample
            v-else-if="regionalReading && heroReading && !recordingsError"
            ref="heroPlayer"
            :has-public-recording="hasAccentRecording(heroReading)"
            :variant="heroReading"
            :writing="entry.display_writing || ''"
          />
          <view
            v-if="heroConcept || canChooseReading"
            class="entry-hero__tools"
          >
            <BaseButton
              v-if="heroConcept"
              class="entry-hero__compare"
              size="small"
              variant="ghost"
              text="各地说法"
              :aria-label="`查看「${heroConcept.label}」的各地说法`"
              @click="compareConcept"
            />
            <BaseButton
              v-if="canChooseReading"
              class="entry-hero__switch"
              size="small"
              variant="ghost"
              :text="readingToggleLabel"
              :aria-expanded="showReadings ? 'true' : 'false'"
              @click="showReadings = !showReadings"
            />
          </view>
          <view
            v-if="showReadings && canChooseReading"
            class="entry-hero__options"
            aria-label="选择词条读音"
          >
            <BaseButton
              v-for="choice in readingOptions"
              :key="choice.id"
              :text="choice.label"
              :variant="choice.id === heroReading?.id ? 'primary' : 'ghost'"
              :aria-pressed="String(choice.id === heroReading?.id)"
              size="small"
              @click="chooseReading(choice.id)"
            />
          </view>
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
            v-if="regionalReading && availableRecordings.length"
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
          v-else-if="displayedRecordings.length && (!regionalReading || recordingsOpen)"
          class="recording-list"
        >
          <EntryRecordingCard
            v-for="recording in displayedRecordings"
            ref="recordingCards"
            :key="recording.id"
            :recording="recording"
            :attested="attestedDialects.has(recording.usage_dialect?.id)"
            @attest="attest"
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
          v-if="hasMoreRecordings && (!regionalReading || recordingsOpen)"
          data-testid="load-more-recordings"
          :text="recordingsError ? '重试加载更多乡音' : '听更多乡音'"
          :loading="recordingsLoading"
          :disabled="recordingsLoading"
          variant="ghost"
          @click="loadMoreRecordings"
        />
      </view>

      <view
        v-if="visibleSenses.length || showWritings"
        class="detail-section detail-section--senses"
      >
        <view
          v-if="visibleSenses.length"
          class="meaning-block"
        >
          <view
            v-if="!singleRegionalSense"
            class="detail-section__label"
          >
            词义与用法
            <text
              v-if="canPickSense"
              class="sense-pick-note"
            >
              {{ selectedSense ? '再点已选序号可取消' : '点序号选择分享的词义' }}
            </text>
          </view>
          <view
            v-for="sense in visibleSenses"
            :id="`entry-sense-${sense.id}`"
            :key="sense.id"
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
              <ReaderText
                v-if="showSenseGloss(sense)"
                class="sense-row__gloss"
                :text="readerSenses[sense.id]?.gloss?.text || sense.gloss"
                :tokens="readerSenses[sense.id]?.gloss?.tokens"
                :entry-id="entry.id"
                @lookup="rememberReaderPlace"
              />
              <view
                v-if="sense.usage_note"
                class="sense-row__note"
              >
                {{ sense.usage_note }}
              </view>
              <SenseExamples
                :examples="readerExamples(sense)"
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
        </view>
        <view
          v-if="showWritings"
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

      <view
        class="detail-section"
        data-detail-section="pronunciation"
      >
        <view
          v-if="compactReading"
          class="reading-brief"
        >
          <view
            v-if="connectedIpa && !readingDetailsOpen"
            class="reading-brief__form"
          >
            <text class="reading-brief__label">
              实际连读（IPA）
            </text>
            <text>{{ connectedIpa }}</text>
          </view>
          <text
            v-if="heroReading.status === 'disputed' && !readingDetailsOpen"
            class="pronunciation-row__status"
          >
            读音有分歧
          </text>
          <BaseButton
            size="small"
            variant="ghost"
            :text="readingDetailsOpen ? '收起读音细节' : '读音细节'"
            :aria-expanded="String(readingDetailsOpen)"
            @click="readingDetailsOpen = !readingDetailsOpen"
          />
        </view>
        <view
          v-if="!compactReading || readingDetailsOpen"
          class="detail-section__heading"
        >
          <view
            v-if="!compactReading"
            class="detail-section__title"
          >
            {{ pronunciationHeading }}
          </view>
          <DialectLabel
            v-if="!regionalReading"
            :dialect="entry.usage_dialect"
            mode="detail"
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
          v-if="orderedVariants.length && (!compactReading || readingDetailsOpen)"
          class="pronunciation-list"
        >
          <view
            v-for="variant in orderedVariants"
            :key="variant.id"
            class="pronunciation-row"
          >
            <view class="pronunciation-row__dialect">
              <text v-if="regionalReading">
                {{ variantLocation(variant.dialect || entry.usage_dialect, true) }}
              </text>
              <DialectLabel
                v-else
                :dialect="variant.dialect"
                mode="detail"
              />
              <text
                v-if="variant.status === 'disputed'"
                class="pronunciation-row__status"
              >
                读音有分歧
              </text>
              <text
                v-else-if="regionalReading && variant !== heroReading
                  && variant.plan_note?.startsWith('跨书异注')"
                class="pronunciation-row__status"
              >
                两书注音有异
              </text>
            </view>
            <view class="pronunciation-row__forms">
              <PronunciationForms
                :fold-evidence="regionalReading"
                :variant="variant"
                :writing="entry.display_writing || ''"
              />
              <CitySpeechExample
                v-if="!regionalReading || variant.id !== heroReading?.id"
                ref="regionalPlayers"
                :has-public-recording="hasAccentRecording(variant)"
                :variant="variant"
                :writing="entry.display_writing || ''"
              />
              <BaseButton
                v-if="pinyinToolEnabled && variant.dialect?.qualified_code"
                size="small"
                variant="ghost"
                text="查看拼音方案"
                @click="openPinyinGuide(variant.dialect.qualified_code)"
              />
            </view>
          </view>
        </view>
        <view
          v-else-if="!orderedVariants.length"
          class="detail-section__pending"
        >
          这个地区的读音待补充。
        </view>
      </view>

      <view
        id="entry-evidence"
        class="detail-section detail-section--evidence"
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
      </view>
      <EntryLexicon
        :key="`lexicon-${entry.id}`"
        :entry-id="entry.id"
        :reader-sources="readerSources"
        :shown-senses="regionalReading && !heroConcept ? visibleSenses : []"
        :hero-concept="heroConcept"
        :hero-sense-number="heroConcept ? entry.senses[0].sense_number : null"
        :shown-source-ids="shownSourceIds"
        :show-sources="bookSourcesOpen"
        @lookup="rememberReaderPlace"
      />

      <DiscussionThread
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
          <BaseButton
            v-if="shareMessage?.imageUrl"
            class="entry-hero__preview"
            size="small"
            variant="ghost"
            text="看词卡"
            @click="previewCard"
          />
          <BaseButton
            v-if="qqShare"
            class="entry-hero__share"
            size="small"
            variant="ghost"
            :open-type="shareType"
            :text="selectedSense ? '分享此义' : '分享词条'"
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
            block
            :variant="entry.is_bookmarked ? 'primary' : 'ghost'"
            :disabled="bookmarkBusy"
            :text="bookmarkRetry ? '重试收藏' : (entry.is_bookmarked ? '已收藏' : '收藏词条')"
            :loading="bookmarkBusy"
            @click="toggleBookmark"
          />
        </view>
      </view>
    </view>
  </PageShell>
</template>

<script>
import { publishEntryBookmarkChange, subscribeEntryBookmarks } from '@/services/entryBookmarkChanges';
import entryStatusLabel from '@/utils/entryStatusLabel';
import { productProfile } from '@/services/productProfile';
import { observeSharedOpen } from '@/services/shareObservation';
import PronunciationForms from '@/components/PronunciationForms.vue';
import AccentRecordings from '@/components/lexicon/AccentRecordings.vue';
import ReadingHeadword from '@/components/lexicon/ReadingHeadword.vue';
import SourceCitations from '@/components/lexicon/SourceCitations.vue';
import {
  accentRank, orderByAccent, preferredReadings, primaryAccent, refreshReadingAccent,
} from '@/utils/readingPreference';
import {
  entryReadingOptions, groupCitations, senseConcepts,
} from '@/components/lexicon/entryPresentation';
import { hanCharacters, readingText, schemeSpelling } from '@/utils/pronunciationAlignment';
import { isHinghwaDialect, readingLocation } from '@/utils/dialectTree';
import { bookSourceLine, briefBookGloss, publicConceptNote } from '@/utils/lexiconPresentation';
import CitySpeechExample from '@/components/CitySpeechExample.vue';
import SenseConcepts from '@/components/SenseConcepts.vue';
import SenseExamples from '@/components/SenseExamples.vue';
import EntryLexicon from '@/components/lexicon/EntryLexicon.vue';
import ReaderText from '@/components/lexicon/ReaderText.vue';
import DiscussionThread from '@/components/DiscussionThread.vue';
import CollectionPicker from '@/components/CollectionPicker.vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import UnavailableContent from '@/components/UnavailableContent.vue';
import DialectLabel from '@/components/DialectLabel.vue';
import EntryRecordingCard from '@/components/EntryRecordingCard.vue';
import PageShell from '@/components/PageShell.vue';
import { clearResumedTask, peekResumedTask, requireAuth } from '@/services/authGuard';
import { returnFromUnavailable } from '@/services/authJourney';
import {
  createUsageAttestation,
  bookmarkEntry,
  entryTitle,
  getEntry,
  listRecordings,
  pageResults,
  unbookmarkEntry,
} from '@/services/entryRecording';
import { notify, notifySuccess } from '@/services/feedback';
import { getLexiconReader, indexReaderItems, openConcept } from '@/services/lexicon';
import { goRecord, openPage, ROUTES } from '@/services/navigation';
import { CAPABILITIES, ensureCapability, stationActionEnabled } from '@/services/capabilities';
import { PRODUCT_EVENTS, trackProductEvent } from '@/services/productAnalytics';
import {
  defaultContentShareMessage, entryShareMessage, qqContentShareMessage, syncContentShareMenu,
} from '@/services/contentShare';
import { canUseNativeMiniProgramShare, isQQMiniProgram } from '@/services/platform';
import { hasShareTarget, WECHAT_SHARE_IMAGE } from '@/services/pageShare';

function normalizedMeaning(value) {
  return typeof value === 'string'
    ? value.normalize('NFKC').toLowerCase().replace(/[\s，,。．.!！?？；;：:、·]/gu, '')
    : '';
}

export default {
  components: {
    AccentRecordings,
    SenseExamples,
    EntryLexicon,
    ReaderText,
    PronunciationForms,
    ReadingHeadword,
    SourceCitations,
    CitySpeechExample,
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
  data() {
    return {
      id: null,
      selectedReading: 0,
      showReadings: false,
      readingDetailsOpen: false,
      anchorCommentId: null,
      anchorRootId: null,
      anchorSenseId: null,
      senseAnchor: '',
      entry: null,
      readerEntryId: null,
      readerSenses: {},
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
      attestedDialects: new Set(),
      bookmarkBusy: false,
      bookmarkRetry: false,
    };
  },
  computed: {
    regionalReading() {
      return productProfile.key === 'pxm'
        || Boolean(this.entry?.pronunciation_variants?.some((row) => row.plan_version));
    },
    orderedVariants() {
      if (!this.regionalReading) return this.entry?.pronunciation_variants || [];
      return preferredReadings(this.entry, this.selectedReading, 0, this.readingAccent);
    },
    readingAccent: primaryAccent,
    readingAccentLabel() { return readingLocation(this.readingAccent); },
    canCompareAccents() {
      return productProfile.key === 'pxm' || isHinghwaDialect(this.entry?.usage_dialect)
        || this.orderedVariants.some(({ dialect }) => isHinghwaDialect(dialect));
    },
    missingAccent() {
      return this.canCompareAccents && isHinghwaDialect(this.readingAccent)
        && !this.orderedVariants.some(({ id, dialect }) => (
          id === this.selectedReading || accentRank(dialect, this.readingAccent)
        ));
    },
    missingAccentNotice() {
      const region = this.heroReading && readingLocation(this.heroReading.dialect, true);
      return region ? `${this.readingAccentLabel}暂无读音资料，这里显示${region}的读法。`
        : `${this.readingAccentLabel}暂无读音资料。`;
    },
    heroReading() { return this.orderedVariants[0]; },
    pronunciationHeading() {
      if (!this.regionalReading) return '各地读音';
      const regions = new Set(this.orderedVariants.map(({ dialect }) => (
        readingLocation(dialect || this.entry.usage_dialect, true)
      )).filter(Boolean));
      return regions.size > 1 ? '各地读音' : '读音';
    },
    compactReading() {
      if (!this.regionalReading || this.entry.planView === false
        || this.orderedVariants.length !== 1) return false;
      const spelling = schemeSpelling(this.heroReading.plan_romanization);
      const characters = hanCharacters(entryTitle(this.entry));
      return spelling.complete
        && (!characters.length || spelling.text.split(' ').length === characters.length);
    },
    connectedIpa() {
      return this.heroReading?.ipa_context === 'connected' ? readingText(this.heroReading.ipa) : '';
    },
    recordingAccent() {
      if (!this.canCompareAccents) return null;
      const requested = this.selectedReading && this.heroReading?.dialect;
      if (isHinghwaDialect(requested)) return requested;
      return isHinghwaDialect(this.readingAccent) ? this.readingAccent : null;
    },
    recordingAccentLabel() { return readingLocation(this.recordingAccent); },
    scopedRecordingDialect() {
      return this.hasMoreRecordings ? this.recordingAccent?.id || null : null;
    },
    availableRecordings() {
      const scoped = this.accentRecordingLoad?.rows || [];
      const existing = new Set(this.recordings.map(({ id }) => id));
      return [...this.recordings, ...scoped.filter(({ id }) => !existing.has(id))];
    },
    displayedRecordings() {
      return orderByAccent(
        this.availableRecordings,
        this.recordingAccent,
        (row) => row.usage_dialect,
      );
    },
    heroRecordings() {
      if (!this.regionalReading) return [];
      const place = this.heroReading?.dialect || this.recordingAccent || this.entry?.usage_dialect;
      if (!place) return [];
      return this.displayedRecordings.filter((row) => row.visibility && row.status === 'published'
        && accentRank(row.usage_dialect, place) === 3);
    },
    heroRecordingLabel() {
      return readingLocation(this.heroRecordings[0]?.usage_dialect, true);
    },
    readingOptions() {
      if (!this.regionalReading || !this.orderedVariants.length) return [];
      return entryReadingOptions(this.orderedVariants, this.entry.usage_dialect);
    },
    canChooseReading() { return this.readingOptions.length > 1; },
    readingToggleLabel() {
      if (this.showReadings) return '收起读音';
      return '换个读音';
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
    heroTokens() {
      if (this.selectedSense) {
        const current = this.readerSenses[this.selectedSense.id]?.gloss;
        return current?.text === this.heroSummary ? current.tokens : [];
      }
      if (!this.singleRegionalSense) return [];
      const gloss = this.readerSenses[this.entry.senses[0].id]?.gloss;
      return gloss?.text === this.heroSummary ? gloss.tokens : [];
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
    visibleSenses() {
      const senses = this.entry?.senses || [];
      if (senses.length > 1 || !this.regionalReading || !this.heroSummary) return senses;
      return senses.filter((sense) => {
        if (!this.isRepeatedHeroSense(sense)) return true;
        return Boolean(sense.usage_note || this.readerExamples(sense).length
          || (sense.concepts?.length && !this.heroConcept));
      });
    },
    bookSourcesLine() { return bookSourceLine(this.entry?.book_sources); },
    showWritings() {
      const forms = this.entry?.writings || [];
      const only = forms[0]?.writing;
      return forms.length && (!this.regionalReading || forms.length > 1
        || only?.text !== this.entry?.display_writing || only?.form_type !== 'uncertain');
    },
    canCorrect() {
      return productProfile.key === 'pxm' && stationActionEnabled('correction');
    },
    pinyinToolEnabled() {
      return productProfile.enabled_tools.includes('pinyin');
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
    shareMessage() {
      if (!hasShareTarget() || this.loading || this.errorMessage) return null;
      const current = this.regionalReading ? this.heroReading : null;
      const basis = this.bookSourcesOpen && Boolean(this.bookSourcesLine);
      const reading = this.selectedReading || current?.id;
      const message = entryShareMessage(
        this.entry,
        reading,
        basis,
        this.selectedSense?.id,
      );
      return message;
    },
  },
  watch: {
    scopedRecordingDialect(id) {
      this.loadAccentRecordings(id);
    },
    shareMessage(message) {
      syncContentShareMenu(this, Boolean(message));
    },
  },
  onLoad(options = {}) {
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
  onShow() {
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
  beforeUnmount() { this.unsubscribeBookmarks?.(); },
  onUnload() {
    this.unsubscribeBookmarks?.();
    this.stopRecordingPlayback();
    this.loadVersion += 1;
    this.accentRecordingLoad = null;
    this.readerEntryId = null;
  },
  // #ifdef MP-WEIXIN || MP-QQ
  onShareAppMessage() {
    if (isQQMiniProgram()) return qqContentShareMessage(this.shareMessage, 'entry');
    const { title, path } = this.shareMessage || defaultContentShareMessage();
    return { title, path, imageUrl: this.shareMessage?.imageUrl || WECHAT_SHARE_IMAGE };
  },
  // #endif
  // #ifdef MP-WEIXIN
  onShareTimeline() {
    const { title, query = 'id=' } = this.shareMessage || defaultContentShareMessage();
    return { title, query, imageUrl: this.shareMessage?.imageUrl || WECHAT_SHARE_IMAGE };
  },
  // #endif
  onHide() {
    this.discussionActive = false;
    this.unsubscribeBookmarks?.();
    this.stopRecordingPlayback();
  },
  methods: {
    openAccents() {
      const shown = this.missingAccent ? this.readingAccent : this.heroReading?.dialect;
      openPage(ROUTES.accents, { left: shown?.qualified_code });
    },
    toggleRecordingList() {
      if (this.recordingsOpen) this.stopRecordingPlayback();
      this.recordingsOpen = !this.recordingsOpen;
    },
    variantLocation: readingLocation,
    senseConcepts,
    chooseReading(id) {
      if (!this.readingOptions.some((option) => option.id === id)) return;
      this.stopRecordingPlayback();
      this.selectedReading = id;
      this.showReadings = false;
      this.recordingsOpen = false;
    },
    compareConcept() {
      if (!this.heroConcept) return;
      this.rememberReaderPlace();
      openConcept(this.heroConcept.id, this.heroConcept.code);
    },
    correctEntry() {
      openPage(ROUTES.heritage, { entry_id: this.entry.id, section: 'correct' });
    },
    stopRecordingPlayback() {
      [this.$refs.heroPlayer, this.$refs.regionalPlayers, this.$refs.recordingCards]
        .flat().forEach((player) => {
          player?.stopPlayback?.();
        });
    },
    hasAccentRecording(variant) {
      const place = variant.dialect?.id;
      return (this.recordingsLoading && !this.recordingPage)
        || this.availableRecordings.some((recording) => recording.usage_dialect?.id === place
          && recording.visibility && recording.status === 'published');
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
    isRepeatedHeroSense(sense) {
      const gloss = this.readerSenses[sense.id]?.gloss?.text || sense.gloss;
      const summary = normalizedMeaning(this.heroSummary);
      return Boolean(summary && normalizedMeaning(gloss) === summary);
    },
    showSenseGloss(sense) {
      return !this.singleRegionalSense || !this.heroSummary || !this.isRepeatedHeroSense(sense);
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
        this.readerSources = {};
      }
      try {
        const reader = await getLexiconReader({ entry_id: entryId, page });
        if (this.readerEntryId !== entryId || this.id !== entryId) return;
        this.readerSenses = { ...this.readerSenses, ...indexReaderItems(reader.senses) };
        this.readerSources = { ...this.readerSources, ...indexReaderItems(reader.sources) };
        if (reader.next) this.loadReader(entryId, page + 1);
      } catch {
        if (page === 1 && this.readerEntryId === entryId) this.readerEntryId = null;
      }
    },
    pickSense(id) {
      this.anchorSenseId = this.anchorSenseId === id ? null : id;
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
      this.readingDetailsOpen = false;
      this.loading = true;
      this.errorMessage = '';
      this.recordings = [];
      this.accentRecordingLoad = null;
      this.recordingPage = 0;
      this.recordingsLoading = false;
      this.recordingsError = '';
      this.hasMoreRecordings = false;
      const recordings = this.loadRecordings(1);
      try {
        const entry = await getEntry(this.id, { include_writing_index: 1 });
        if (version !== this.loadVersion) return;
        this.entry = entry;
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
    continueChain(dialectId) {
      if (!requireAuth('record_recording', {
        page: 'entry_detail', entryId: this.id, ...(dialectId ? { dialectId } : {}),
      })) return;
      goRecord({ entry_id: this.id, ...(dialectId ? { dialect_id: dialectId } : {}) });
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
      openPage(ROUTES.localTools, { dialect, tool: 'pinyin' });
    },
    async attest({ dialectId }) {
      if (!dialectId) return;
      if (!requireAuth('attest_usage', { page: 'entry_detail', entryId: this.id })) return;
      if (!ensureCapability(CAPABILITIES.USAGE_ATTESTATION, 'entry_detail')) return;
      try {
        await createUsageAttestation(this.id, dialectId);
        this.attestedDialects = new Set([...this.attestedDialects, dialectId]);
        this.entry.attestation_count = Number(this.entry.attestation_count || 0) + 1;
        notifySuccess({ title: '已记下你这里也这么说' });
        trackProductEvent(PRODUCT_EVENTS.EVIDENCE_SUBMIT, {
          surface: 'entry_detail',
          result: 'success',
        });
      } catch (error) {
        trackProductEvent(PRODUCT_EVENTS.EVIDENCE_SUBMIT, {
          surface: 'entry_detail',
          result: 'error',
        });
        uni.showToast({ title: error.message || '确认失败，请稍后再试', icon: 'none' });
      }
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

.reading-brief {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-2);
}
.reading-brief__form {
  display: flex;
  align-items: baseline;
  flex-wrap: wrap;
  gap: var(--space-2);
  min-width: 0;
}
.reading-brief__label {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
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
.entry-detail--regional .entry-hero__summary {
  display: grid;
  gap: var(--space-2);
  margin-top: var(--space-2);
  font-size: var(--font-size-base);
}
.entry-detail--regional .entry-hero__meaning {
  display: grid;
  gap: 2px;
  min-width: 0;
}
.entry-detail--regional .entry-hero__gloss {
  color: var(--text-color);
  font-size: var(--font-size-lg);
  font-weight: 700;
  line-height: 1.5;
}
.entry-detail--regional .entry-hero__tools {
  display: flex;
  justify-content: flex-start;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-1);
}
.entry-detail--regional .entry-hero__tools :deep(.base-button) {
  margin: 0;
  --td-button-border-width: 0px;
  --td-button-primary-outline-border-color: transparent;
  --td-button-primary-outline-active-border-color: transparent;
  --td-button-border-radius: var(--radius-sm);
  padding-inline: 6px;
  font-size: 14px;
  min-height: 36px;
  background: transparent;
}
.entry-detail--regional .entry-hero__tools :deep(.entry-hero__compare) {
  margin-right: auto;
}
.entry-hero__options {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  min-width: 0;
}
.entry-hero__options :deep(.base-button) {
  margin: 0;
  height: auto;
  min-height: 38px;
  max-width: 100%;
  white-space: normal;
  overflow-wrap: anywhere;
  padding-block: 6px;
}
.entry-detail--regional .sense-row--single {
  margin-top: 0;
  padding-top: 0;
  border-top: none;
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
.entry-detail--regional .meaning-block:first-child,
.entry-detail--regional .writing-block:first-child {
  border: none;
  padding-top: 0;
  margin-top: 0;
}
.entry-detail--regional .detail-section--recordings { padding-block: 12px; }
.entry-detail--regional .entry-hero { order: -2; }
.entry-detail--regional .detail-section--senses { order: -1; }

/* #ifdef H5 */
.recording-list {
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 250px), 1fr));
}
/* #endif */

.entry-hero,
.detail-section,
.detail-actions {
  padding: 28rpx;
  border-radius: var(--radius-lg);
  background: var(--surface-color);
  border: 1rpx solid var(--border-color);
}

.entry-hero {
  background: var(--accent-subtle-color);
  border-color: transparent;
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
  margin-top: 12rpx;
  font-family: 'Box Rare Han', STSong, SimSun, serif;
  font-size: 54rpx;
  font-weight: 900;
  overflow-wrap: anywhere;
}

.entry-hero__summary {
  margin-top: 14rpx;
  color: var(--text-secondary-color);
  font-size: var(--font-size-lg);
  line-height: 1.65;
}

.entry-hero__share {
  margin-top: 16rpx;
}

.meaning-block,
.writing-block {
  margin-top: 26rpx;
  padding-top: 22rpx;
  border-top: 1rpx solid var(--border-color);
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

.sense-row,
.pronunciation-row {
  display: flex;
  gap: 18rpx;
  margin-top: 20rpx;
  padding-top: 20rpx;
  border-top: 1rpx solid var(--border-color);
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

.sense-row__gloss {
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

.pronunciation-row {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 2fr);
}
.pronunciation-row__forms,
.pronunciation-row__dialect {
  display: grid;
  justify-items: start;
  gap: var(--space-2);
  min-width: 0;
}
.pronunciation-row__forms > .pronunciation-forms {
  width: 100%;
}
.pronunciation-row__status {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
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
.sense-row > view,
.pronunciation-row > view,
.entry-hero__summary {
  min-width: 0;
  overflow-wrap: anywhere;
}
@media (max-width: 560px) {
  .pronunciation-row {
    grid-template-columns: minmax(0, 1fr);
  }
}
.detail-section--evidence { padding-block: 8px; }
.entry-evidence {
  display: grid;
  justify-items: start;
  gap: 10px;
  padding-block: 10px;
}
.entry-evidence__counts { color: var(--text-secondary-color); font-size: 14px; }
.entry-detail--regional .entry-hero { background: var(--surface-color); }
.entry-hero :deep(.accent-recordings--inline) { justify-self: start; }
.detail-section--evidence .base-button { margin: 0; }
</style>
