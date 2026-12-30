<template>
  <PageShell
    title="各地说法"
    :back-fallback="browseRoute"
  >
    <BaseLoading
      v-if="busy && !concept"
      text="正在读取概念…"
    />
    <EmptyState
      v-else-if="!concept"
      title="暂时无法读取这个概念"
      action-text="重试"
      @action="load()"
    />
    <view
      v-else
      class="concept-detail"
    >
      <ConceptComparisonMatrix
        :key="'matrix-' + concept.id"
        ref="matrix"
        :show-atlas="canBrowseAtlas"
        :concept-label="concept.label"
        :initial-focus="initialFocus"
        :concept-id="concept.id"
        :expressions="expressions"
        :busy="busy || atlasLoading"
        :more="hasMore"
        :error="error"
        @selection="loadAtlasEntries"
        @focus="setFocus"
        @load-entries="loadAtlasEntries($event, true)"
        @load-more="load(page + 1)"
      >
        <template #heading="{ tour, toggleTour }">
          <view class="concept-panel concept-panel--intro">
            <view class="concept-heading">
              <view
                class="concept-title"
                role="heading"
                aria-level="1"
              >
                <ReaderText
                  :text="concept.label"
                  :headword="concept.label"
                  :tokens="readerHeading?.tokens"
                />
              </view>
              <BaseButton
                v-if="tour"
                v-bind="tour"
                size="small"
                class="concept-tour"
                @click="toggleTour"
              />
              <!-- #ifdef H5 || MP-WEIXIN || MP-XHS -->
              <LexiconPoster
                v-if="pageVisible && canMakePoster"
                :id="concept.id"
                :key="concept.id"
                kind="concept"
              />
              <!-- #endif -->
            </view>
            <ReaderText
              v-if="concept.definition"
              class="concept-definition"
              :text="readerDefinition?.text || concept.definition"
              :tokens="readerDefinition?.tokens"
              :headword="concept.label"
            />
            <CulturalMediaFigure
              v-if="concept?.media?.url"
              :media="concept.media"
              variant="inline"
            />
          </view>
        </template>
      </ConceptComparisonMatrix>
      <view
        v-if="!expressions.length"
        class="concept-panel concept-panel--expressions"
        aria-label="方言词条"
      >
        <BaseLoading
          v-if="busy && !page"
          text="正在读取方言词条…"
        />
        <EmptyState
          v-else-if="error && !page"
          title="方言词条暂时无法读取"
          action-text="重试词条"
          @action="load()"
        />
        <view
          v-else-if="!expressions.length"
          class="concept-definition"
        >
          这个概念暂无公开的方言说法。
        </view>
      </view>
      <DialectStarMap
        v-if="pageVisible"
        :key="'star-' + concept.id"
        :label="concept.label"
        :expressions="expressions"
        :concepts="recommendations"
      />
      <RegionCompare
        :key="concept.id"
        :concept-id="concept.id"
        :initially-expanded="compareRequested"
        @change="compareExpanded = $event"
      />
      <RecommendationCards
        :recommendations="recommendations"
      />
      <view
        v-if="recommendationsError"
        class="concept-recommendation-error"
      >
        <text>推荐暂时无法读取</text>
        <BaseButton
          text="重试推荐"
          size="small"
          variant="ghost"
          :loading="recommendationsBusy"
          @click="loadRecommendations"
        />
      </view>
      <view
        v-if="concept.aliases?.length || kinshipTopic || canBrowseAtlas"
        class="concept-explore"
      >
        <view
          v-if="concept.aliases?.length"
          class="concept-aliases"
        >
          <text>也可查</text>
          <BaseButton
            v-for="alias in concept.aliases"
            :key="alias"
            :text="alias"
            size="small"
            variant="ghost"
            @click="lookup(alias)"
          />
        </view>
        <BaseButton
          v-if="kinshipTopic"
          text="按亲属关系计算"
          size="small"
          variant="ghost"
          @click="openKinship"
        />
        <BaseButton
          v-if="canBrowseAtlas"
          text="浏览地区总览"
          size="small"
          variant="ghost"
          @click="openAtlas"
        />
      </view>
      <view
        v-if="concept.topics?.length"
        class="concept-topics concept-panel"
      >
        <text class="concept-topic-label">
          集盒
        </text>
        <BaseButton
          v-for="topic in concept.topics"
          :key="topic.id"
          :text="topic.title"
          variant="ghost"
          size="small"
          @click="openTopic(topic.id)"
        />
      </view>
    </view>
  </PageShell>
</template>

<script>
import * as platform from '@/services/platform';
import { showWechatShareMenu } from '@/services/pageShare';
import DialectStarMap from '@/components/atlas/DialectStarMap.vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import PageShell from '@/components/PageShell.vue';
import ConceptComparisonMatrix from '@/components/lexicon/ConceptComparisonMatrix.vue';
import CulturalMediaFigure from '@/components/lexicon/CulturalMediaFigure.vue';
import RecommendationCards from '@/components/lexicon/RecommendationCards.vue';
import ReaderText from '@/components/lexicon/ReaderText.vue';
import RegionCompare from '@/components/lexicon/RegionCompare.vue';
// #ifdef H5 || MP-WEIXIN || MP-XHS
import LexiconPoster from '@/components/lexicon/LexiconPoster.vue';
import { comparisonRows } from '@/services/lexiconPoster';
// #endif
// #ifdef MP-WEIXIN || MP-XHS
import { canUseMiniPosterCanvas } from '@/utils/miniPosterCanvas';
// #endif
import { goCollectionDetail, openPage, ROUTES } from '@/services/navigation';
import { useDialectCapabilities } from '@/services/dialectCapabilities';
import { refreshReadingAccent } from '@/utils/readingPreference';
import { needsAtlasExpressions } from '@/utils/dialectAtlas';
import {
  getConcept, getConceptByCode, getLexiconReader, validConceptCode, LEXICON_ROUTE,
  listExpressions, listRecommendations, openLexiconAtlas, openLexiconTopic,
} from '@/services/lexicon';

export default {
  components: {
    BaseButton,
    BaseLoading,
    EmptyState,
    ConceptComparisonMatrix,
    CulturalMediaFigure,
    DialectStarMap,
    PageShell,
    ReaderText,
    RecommendationCards,
    RegionCompare,
    // #ifdef H5 || MP-WEIXIN || MP-XHS
    LexiconPoster,
    // #endif
  },
  setup() { return { caps: useDialectCapabilities('all') }; },
  data() {
    return {
      id: null,
      code: null,
      browseRoute: LEXICON_ROUTE,
      concept: null,
      pageVisible: false,
      expressions: [],
      readerConceptId: null,
      readerDefinition: null,
      readerHeading: null,
      recommendations: [],
      recommendationsError: false,
      compareExpanded: false,
      compareRequested: false,
      recommendationsBusy: false,
      hasMore: false,
      busy: false,
      error: false,
      page: 0,
      mapFocus: null,
      initialFocus: {},
      atlasLoading: false,
      atlasEntryIds: [],
    };
  },
  computed: {
    // #ifdef H5 || MP-WEIXIN || MP-XHS
    canMakePoster() {
      // #ifdef MP-WEIXIN || MP-XHS
      if (!canUseMiniPosterCanvas()) return false;
      // #endif
      return comparisonRows(this.expressions).length >= 3;
    },
    // #endif
    kinshipTopic() {
      return this.concept?.topics?.find((item) => item.presentation?.kind === 'kinship');
    },
    canBrowseAtlas() { return this.caps.hasAtlas; },
  },
  onShow() {
    this.pageVisible = true;
    refreshReadingAccent();
    const isMini = ('isWechatMiniProgram' in platform && platform.isWechatMiniProgram?.())
      || ('isXhsMiniProgram' in platform && platform.isXhsMiniProgram?.());
    if (isMini) showWechatShareMenu();
  },
  onLoad(options) {
    this.initialFocus = {
      place: typeof options?.place === 'string' ? options.place : '',
      layer: options?.layer === 'recording' ? 'recording' : 'dialect',
    };
    this.compareRequested = options?.compare === '1';
    this.compareExpanded = this.compareRequested;
    if (validConceptCode(options?.code)) {
      this.code = options.code;
      this.load();
    } else if (!options?.code && /^[1-9][0-9]*$/.test(options?.id || '')) {
      this.id = options.id;
      this.load();
    }
  },
  onHide() {
    this.pageVisible = false;
    this.$refs.matrix?.stopPlayback();
  },
  onUnload() {
    this.$refs.matrix?.stopPlayback();
    this.atlasEntryIds = [];
    this.readerConceptId = null;
  },
  beforeUnmount() { this.atlasEntryIds = []; },
  methods: {
    lookup(key) { openPage(ROUTES.search, { key, mode: 'literal' }); },
    setFocus(focus) {
      this.mapFocus = focus;
      this.initialFocus = focus;
    },
    openAtlas: openLexiconAtlas,
    openTopic: openLexiconTopic,
    openKinship() {
      if (!this.kinshipTopic) return;
      goCollectionDetail({
        topic_id: this.kinshipTopic.id,
        preset: 'kinship',
        mode: 'calculator',
        dialect: this.kinshipTopic.presentation.dialect,
        ...(validConceptCode(this.concept.code) ? { concept: this.concept.code } : {}),
      });
    },
    async loadAtlasEntries(ids, retryFirstPage = false) {
      this.atlasEntryIds = ids;
      if (this.atlasLoading || this.busy || !ids.length) return;
      this.atlasLoading = true;
      try {
        // The expressions endpoint only accepts a page. Recheck the latest
        // selection after each response, including changes made mid-request.
        while (this.canBrowseAtlas && this.atlasEntryIds.length) {
          if (!this.hasMore && !(retryFirstPage && !this.page)) break;
          if (!needsAtlasExpressions(this.atlasEntryIds, this.expressions)) break;
          const before = this.page;
          // A page can contain the last senses of an entry started on the preceding page.
          // eslint-disable-next-line no-await-in-loop
          await this.load(before + 1);
          if (before === this.page) break;
        }
      } finally {
        this.atlasLoading = false;
      }
    },
    async loadRecommendations() {
      if (this.recommendationsBusy) return;
      this.recommendationsBusy = true;
      this.recommendationsError = false;
      try {
        const result = await listRecommendations(this.id);
        this.recommendations = result.results;
      } catch {
        this.recommendationsError = true;
      } finally {
        this.recommendationsBusy = false;
      }
    },
    async loadReader() {
      if (!this.concept?.definition && Array.from(this.concept?.label || '').length < 2) return;
      const conceptId = this.id;
      this.readerConceptId = conceptId;
      try {
        const reader = await getLexiconReader({ concept_id: conceptId, definition_only: 1 });
        if (this.readerConceptId === conceptId) {
          this.readerDefinition = reader.definition;
          this.readerHeading = reader.heading;
        }
      } catch {
        // A link index failure must not hide the plain definition.
      }
    },
    async load(page = 1) {
      if ((!this.id && !this.code) || this.busy) return;
      this.busy = true;
      this.error = false;
      try {
        if (page === 1) {
          if (!this.concept) {
            const concept = this.code
              ? await getConceptByCode(this.code) : await getConcept(this.id);
            if (!/^[1-9][0-9]*$/u.test(concept?.id)
              || (!this.code && String(concept.id) !== String(this.id))) {
              this.error = true;
              return;
            }
            this.concept = concept;
            this.id = concept.id;
            this.loadRecommendations();
            this.loadReader();
          }
          const expressions = await listExpressions(this.id, 1);
          this.expressions = expressions.results;
          this.hasMore = Boolean(expressions.next);
        } else {
          const result = await listExpressions(this.id, page);
          this.expressions.push(...result.results);
          this.hasMore = Boolean(result.next);
        }
        this.page = page;
      } catch {
        this.error = true;
      } finally {
        this.busy = false;
        // A map selection may arrive while the first or a manual page is loading.
        if (!this.error && !this.atlasLoading && this.atlasEntryIds.length && this.hasMore) {
          this.loadAtlasEntries(this.atlasEntryIds);
        }
      }
    },
  },
};
</script>

<style scoped>
.concept-detail {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: 14px;
  max-width: 72rem;
  margin-inline: auto;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.concept-panel--intro {
  display: grid;
  gap: 8px;
  padding: 12px 2px 18px;
  border-bottom: 1px solid var(--border-color);
}
.concept-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
}
.concept-title {
  flex: 1 1 auto;
  min-width: 0;
  font-family: 'Box Rare Han', 'Songti SC', STSong, SimSun, serif;
  font-size: calc(var(--font-size-xl) * 1.5);
  line-height: 1.25;
  font-weight: 800;
}
.concept-tour { flex: none; min-height: 36px; }
.concept-definition { font-size: var(--font-size-base); }
.concept-explore,
.concept-aliases,
.concept-topics,
.concept-recommendation-error {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 12px;
}
.concept-panel--expressions {
  padding: 0 12px;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
}
.concept-panel--expressions > :deep(.empty-state),
.concept-panel--expressions > .concept-definition { padding-block: 16px; }
.concept-explore,
.concept-topics,
.concept-recommendation-error {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}
.concept-detail :deep(.base-button) { margin: 0; }
@media (min-width: 700px) {
  .concept-panel--expressions { padding-inline: 20px; }
}
</style>
