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
      <view class="concept-panel concept-panel--intro">
        <view
          class="concept-title"
          role="heading"
          aria-level="1"
        >
          {{ concept.label }}
        </view>
        <ReaderText
          v-if="concept.definition"
          class="concept-definition"
          :text="readerDefinition?.text || concept.definition"
          :tokens="readerDefinition?.tokens"
        />
      </view>

      <view class="concept-navigation">
        <text class="concept-section-title">
          {{ view === 'map' ? '说法分布' : '各地怎么说' }}
        </text>
        <BaseButton
          v-if="canBrowseAtlas"
          size="small"
          variant="ghost"
          :text="view === 'list' ? '看地图' : '看各地说法'"
          @click="chooseView(view === 'list' ? 'map' : 'list')"
        />
      </view>
      <RegionCompare
        v-if="compareRequested"
        :key="concept.id"
        :concept-id="concept.id"
        initially-expanded
        @change="compareExpanded = $event"
      />
      <LexiconAtlas
        v-if="canBrowseAtlas && view === 'map'"
        :initial-focus="initialFocus"
        :concept-id="concept.id"
        :expressions="expressions"
        :expressions-busy="busy || atlasLoading"
        :expressions-more="hasMore"
        :expressions-error="error"
        @selection="loadAtlasEntries"
        @focus="setFocus"
        @load-entries="loadAtlasEntries($event, true)"
      />
      <view
        v-if="!canBrowseAtlas || view === 'list'"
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
        <ConceptExpressions
          v-else
          ref="wordPreviews"
          :expressions="expressions"
          :concept-id="concept.id"
          :concept-label="concept.label"
          inline-listening
        />
        <BaseButton
          v-if="hasMore"
          variant="ghost"
          :loading="busy"
          :text="error ? '重试加载' : '查看更多说法'"
          @click="load(page + 1)"
        />
      </view>
      <RegionCompare
        v-if="!compareRequested"
        :key="concept.id"
        :concept-id="concept.id"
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
      <WritingAtlas
        v-if="canBrowseAtlas && view === 'list' && expressions.length"
        :concept-id="concept.id"
        :expressions="expressions"
        :more="hasMore"
        :initial-place="initialFocus.place"
        :loading-more="busy"
        @focus="setFocus"
        @load-more="load(page + 1)"
        @full="chooseView('map')"
      />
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
          官方集盒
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
import { isWechatMiniProgram } from '@/services/platform';
import { showWechatShareMenu } from '@/services/pageShare';
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import PageShell from '@/components/PageShell.vue';
import WritingAtlas from '@/components/lexicon/WritingAtlas.vue';
import ConceptExpressions from '@/components/lexicon/ConceptExpressions.vue';
import LexiconAtlas from '@/components/lexicon/LexiconAtlas.vue';
import RecommendationCards from '@/components/lexicon/RecommendationCards.vue';
import ReaderText from '@/components/lexicon/ReaderText.vue';
import RegionCompare from '@/components/lexicon/RegionCompare.vue';
import { openPage, ROUTES } from '@/services/navigation';
import { productProfile } from '@/services/productProfile';
import { needsAtlasExpressions } from '@/utils/dialectAtlas';
import {
  getConcept, getConceptByCode, getLexiconReader, validConceptCode, LEXICON_ROUTE,
  listExpressions, listRecommendations, openLexiconAtlas, openLexiconTopic,
} from '@/services/lexicon';

export default {
  components: {
    BaseButton,
    BaseLoading,
    ConceptExpressions,
    EmptyState,
    LexiconAtlas,
    PageShell,
    WritingAtlas,
    ReaderText,
    RecommendationCards,
    RegionCompare,
  },
  data() {
    return {
      id: null,
      code: null,
      browseRoute: LEXICON_ROUTE,
      concept: null,
      expressions: [],
      readerConceptId: null,
      readerDefinition: null,
      recommendations: [],
      recommendationsError: false,
      compareExpanded: false,
      compareRequested: false,
      recommendationsBusy: false,
      hasMore: false,
      busy: false,
      error: false,
      page: 0,
      view: 'list',
      mapFocus: null,
      initialFocus: {},
      atlasLoading: false,
      atlasEntryIds: [],
    };
  },
  computed: {
    kinshipTopic() {
      return this.concept?.topics?.find((item) => item.presentation?.kind === 'kinship');
    },
    canBrowseAtlas() { return productProfile.key === 'pxm'; },
  },
  onShow() {
    if (isWechatMiniProgram()) showWechatShareMenu();
  },
  onLoad(options) {
    this.initialFocus = {
      place: typeof options?.place === 'string' ? options.place : '',
      layer: options?.layer === 'recording' ? 'recording' : 'dialect',
    };
    this.compareRequested = options?.compare === '1';
    this.compareExpanded = this.compareRequested;
    if (options?.view === 'map' || options?.mode === 'map') this.chooseView('map');
    if (validConceptCode(options?.code)) {
      this.code = options.code;
      this.load();
    } else if (!options?.code && /^[1-9][0-9]*$/.test(options?.id || '')) {
      this.id = options.id;
      this.load();
    }
  },
  onHide() {
    this.$refs.wordPreviews?.stopPlayback();
  },
  onUnload() {
    this.atlasEntryIds = [];
    this.readerConceptId = null;
  },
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
      openPage(LEXICON_ROUTE, {
        topic_id: this.kinshipTopic.id,
        view: 'kinship',
        dialect: this.kinshipTopic.presentation.dialect,
        ...(validConceptCode(this.concept.code) ? { concept: this.concept.code } : {}),
      });
    },
    chooseView(view) {
      if (view !== this.view && view === 'list' && this.mapFocus?.layer === 'recording') {
        this.initialFocus = {};
        this.mapFocus = null;
      }
      this.view = view;
      if (view === 'map') {
        if (this.atlasEntryIds.length) this.loadAtlasEntries(this.atlasEntryIds);
      }
    },
    async loadAtlasEntries(ids, retryFirstPage = false) {
      this.atlasEntryIds = ids;
      if (this.atlasLoading || this.busy || !ids.length) return;
      this.atlasLoading = true;
      try {
        // Fill the selected location progressively without making the map fetch the whole concept.
        for (let attempt = 0; attempt < 3 && this.view === 'map'; attempt += 1) {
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
      if (!this.concept?.definition) return;
      const conceptId = this.id;
      this.readerConceptId = conceptId;
      try {
        const reader = await getLexiconReader({ concept_id: conceptId, definition_only: 1 });
        if (this.readerConceptId === conceptId) this.readerDefinition = reader.definition;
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
            this.concept = this.code
              ? await getConceptByCode(this.code) : await getConcept(this.id);
            this.id = this.concept.id;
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
  max-width: 46rem;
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
.concept-title {
  font-family: 'Box Rare Han', 'Songti SC', STSong, SimSun, serif;
  font-size: 36px;
  line-height: 1.25;
  font-weight: 800;
}
.concept-definition { font-size: 16px; }
.concept-section-title {
  font-size: var(--font-size-lg);
  font-weight: 700;
}
.concept-navigation,
.concept-explore,
.concept-aliases,
.concept-topics,
.concept-recommendation-error {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: 6px 12px;
}
.concept-navigation { justify-content: space-between; }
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
  .concept-title { font-size: 46px; }
  .concept-panel--expressions { padding-inline: 20px; }
}
</style>
