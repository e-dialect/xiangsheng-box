<template>
  <view
    class="collection-box"
    :class="{
      'collection-box--wide': wideList,
      'collection-box--gallery': activeMode === 'gallery' && !isKinship,
    }"
  >
    <CollectionHeaderCard
      official
      :title="title"
      :description="topic?.description"
      :media="topic?.media"
      :slug="topic?.slug || ''"
      :preset="preset"
      :presentation="topic?.presentation || null"
      :total="topic?.concept_count"
      :recorded="topic?.recorded_concept_count"
    >
      <template #actions>
        <slot name="actions" />
      </template>
      <view
        v-if="preset !== 'daily-expressions'"
        class="collection-box__modes"
        role="group"
        aria-label="浏览方式"
      >
        <BaseButton
          v-for="option in modes"
          :key="option.value"
          size="extra-small"
          :text="option.label"
          :variant="activeMode === option.value ? 'primary' : 'ghost'"
          :aria-pressed="String(activeMode === option.value)"
          @click="$emit('update:mode', option.value)"
        />
      </view>
    </CollectionHeaderCard>

    <PhraseStream
      v-if="preset === 'daily-expressions'"
      ref="phrases"
    />
    <BaseLoading
      v-else-if="loading"
      text="正在打开集盒…"
    />
    <EmptyState
      v-else-if="error"
      :title="error"
      action-text="重试"
      @action="load"
    />
    <template v-else>
      <view v-if="isKinship">
        <view
          v-show="activeMode === 'calculator'"
          class="collection-box__kinship"
        >
          <KinshipPackView
            v-if="material"
            ref="calculator"
            :key="`${material.version}:${activeDialect}`"
            :material="material"
            :dialect-name="dialectName"
            :initial-concept="initialConcept"
            embedded
            @suggest="suggestKinship"
            @result-change="onKinshipResultChange"
          />
          <view
            v-if="material && kinshipCalculatedRole"
            class="collection-box__kinship-actions"
            aria-label="称谓补录与反馈"
          >
            <text class="collection-box__kinship-prompt">
              {{ kinshipActionPrompt }}
            </text>
            <view class="collection-box__modes">
              <BaseButton
                size="small"
                variant="primary"
                icon="microphone"
                text="录下我们村的叫法"
                @click="recordKinship"
              />
              <BaseButton
                size="small"
                variant="ghost"
                text="反馈称谓线索"
                @click="suggestKinship"
              />
            </view>
          </view>
          <EmptyState
            v-else-if="!material"
            :title="kinshipError ? '亲属称谓计算资料暂时无法读取' : '当前方言暂无亲属称谓计算资料'"
            :action-text="kinshipError ? '重试' : '浏览称谓列表'"
            @action="kinshipError ? load() : $emit('update:mode', 'list')"
          />
        </view>
      </view>
      <view
        v-if="(topic || material) && (!isKinship || activeMode === 'list')"
        class="collection-box__directory"
      >
        <view
          v-if="topic"
          class="collection-box__modes"
        >
          <BaseButton
            v-if="topic.parent_id"
            text="上一级集盒"
            size="extra-small"
            variant="ghost"
            @click="openTopic(topic.parent_id)"
          />
          <BaseButton
            text="全部集盒"
            size="extra-small"
            variant="ghost"
            @click="openLexiconTopics"
          />
        </view>
        <KinshipDirectory
          v-if="isKinship && material"
          ref="directory"
          :content="material.content"
        />
        <text
          v-if="isKinship && material && visibleConcepts.length"
          class="collection-box__name"
        >
          更多收录称谓
        </text>
        <view
          v-if="!isKinship"
          class="collection-box__search"
        >
          <BaseField
            v-model="query"
            name="concept"
            placeholder="在这个集盒里找"
            :maxlength="120"
            clearable
            confirm-type="search"
            @confirm="search"
          />
          <BaseButton
            size="small"
            text="查找"
            variant="ghost"
            @click="search"
          />
        </view>
        <BaseButton
          v-for="child in topic?.children || []"
          :key="child.id"
          :text="child.title"
          variant="ghost"
          @click="openTopic(child.id)"
        />
        <DialectTreeFilterBar
          v-if="!isKinship && !restoring && (dialects.length || activePrefix)"
          v-model="activePrefix"
          :dialects="dialects"
          label="筛选已载入的集盒试听"
        />
        <text
          v-if="activePrefix && nextPage"
          class="collection-box__note"
        >
          仅筛选已载入的试听，可继续加载
        </text>
        <CollectionGalleryGrid
          v-if="activeMode === 'gallery' && !isKinship"
          ref="gallery"
          :concepts="visibleConcepts"
          :topic="topic"
          :preset="preset"
          :active-prefix="activePrefix"
          :expressions="expanded"
          :empty-title="emptyTitle"
          :show-empty="!topic?.children?.length && !material"
          :has-more="Boolean(nextPage && !restoring)"
          :paging="paging"
          :page-failed="pageFailed"
          @open-concept="openGalleryConcept"
          @record="$emit('record', $event)"
          @load-more="loadPage(nextPage)"
        />
        <template v-else>
          <EmptyState
            v-if="!visibleConcepts.length && !topic?.children?.length && !material"
            :title="emptyTitle"
          />
          <view
            class="collection-box__reader"
            :class="{ 'collection-box__reader--wide': current || restoring }"
          >
            <scroll-view
              :scroll-y="wideList"
              class="collection-box__list"
              :scroll-into-view="current ? 'concept-' + current.id : ''"
            >
              <view
                v-for="concept in visibleConcepts"
                :id="'concept-' + concept.id"
                :key="concept.id"
                class="collection-box__card"
                :class="{ 'collection-box__card--active': current?.id === concept.id }"
              >
                <view class="collection-box__heading">
                  <CulturalMediaFigure
                    v-if="concept.media?.url"
                    class="collection-box__thumb"
                    :media="concept.media"
                    variant="thumb"
                  />
                  <view
                    class="collection-box__link"
                    :role="wideList ? 'button' : 'link'"
                    :aria-pressed="wideList ? String(current?.id === concept.id) : undefined"
                    tabindex="0"
                    @click="chooseConcept(concept)"
                    @keydown.enter.space.stop.prevent="chooseConcept(concept)"
                  >
                    <text class="collection-box__name">
                      {{ concept.label }}
                    </text>
                    <text
                      v-if="concept.definition"
                      class="collection-box__note"
                    >
                      {{ concept.definition }}
                    </text>
                    <text
                      v-if="isKinship || activeMode !== 'list'"
                      class="collection-box__compare"
                    >
                      比较各地说法 ›
                    </text>
                  </view>
                  <BaseButton
                    v-if="!wideList && activeMode === 'list' && !isKinship"
                    size="small"
                    variant="ghost"
                    :text="expanded[concept.id] ? '收起词条' : '展开发音卡'"
                    :aria-expanded="String(Boolean(expanded[concept.id]))"
                    @click="toggleExpressions(concept.id)"
                  />
                </view>
                <RegionalSoundPreviews
                  v-if="!wideList && !expanded[concept.id] && concept.preview_variants?.length"
                  class="collection-box__previews"
                  :variants="concept.preview_variants"
                />
                <CollectionConceptPanel
                  v-if="!wideList && expanded[concept.id] && activeMode === 'list' && !isKinship"
                  :key="concept.id + ':' + activePrefix"
                  ref="wordPlayers"
                  :concept="concept"
                  :state="expanded[concept.id]"
                  :sounds="expressionSounds[concept.id]"
                  @retry="loadExpressions(concept.id)"
                />
              </view>
              <BaseButton
                v-if="nextPage && !restoring"
                :text="pageFailed ? '重试加载' : '加载更多'"
                :loading="paging"
                variant="ghost"
                block
                @click="loadPage(nextPage)"
              />
            </scroll-view>
            <EmptyState
              v-if="restoring && pageFailed"
              title="上次阅读的位置暂时无法载入"
              action-text="重试加载"
              @action="loadPage(nextPage)"
            />
            <BaseLoading
              v-else-if="restoring"
              text="正在恢复阅读位置…"
            />
            <CollectionConceptPanel
              v-else-if="current"
              :key="current.id + ':' + activePrefix"
              ref="currentPlayer"
              class="collection-box__current"
              :concept="current"
              :state="expanded[current.id]"
              :sounds="expressionSounds[current.id]"
              :multiple="visibleConcepts.length > 1 || Boolean(nextPage)"
              navigable
              @retry="loadExpressions(current.id)"
              @turn="turnConcept"
              @record="$emit('record', $event)"
            />
          </view>
        </template>
      </view>
    </template>
  </view>
</template>

<script>
import { shallowRef } from 'vue';
import BaseButton from '@/components/BaseButton.vue';
import DialectTreeFilterBar from '@/components/DialectTreeFilterBar.vue';
import RegionalSoundPreviews from '@/components/lexicon/RegionalSoundPreviews.vue';
import { matchesDialect } from '@/utils/dialectTreeAggregation';
import BaseField from '@/components/BaseField.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import { layoutState, rememberTopicSelection } from '@/services/layoutState';
import { wordReadings } from '@/components/lexicon/wordPresentation';
import PhraseStream from '@/components/home/PhraseStream.vue';
import KinshipDirectory from '@/components/localtools/KinshipDirectory.vue';
import KinshipPackView from '@/components/localtools/KinshipPackView.vue';
import { browsingCode } from '@/services/dialectCapabilities';
import {
  getLexiconTopic, listExpressions, listLexiconTopics, openConcept, openLexiconTopics,
} from '@/services/lexicon';
import { loadLocalMaterials } from '@/services/localTools';
import { productProfile } from '@/services/productProfile';
import { captureSessionCheck, readAppSession } from '@/services/session';
import useSmoothList from '@/composables/useSmoothList';
import {
  goRecord, openPage, ROUTES,
} from '@/services/navigation';
import { contentFeedbackParams, kinshipEditor, kinshipMailRoute } from '@/services/contentFeedback';
import { requireAuth } from '@/services/authGuard';
import { primaryAccent } from '@/utils/readingPreference';
import { readingLocation } from '@/utils/dialectTree';
import CulturalMediaFigure from '@/components/lexicon/CulturalMediaFigure.vue';
import { matchingPreviews, previewDialects } from './conceptPreviews';
import CollectionConceptPanel from './CollectionConceptPanel.vue';
import CollectionGalleryGrid from './CollectionGalleryGrid.vue';
import CollectionHeaderCard from './CollectionHeaderCard.vue';

const KINSHIP_MODES = [
  { value: 'calculator', label: '关系计算器' }, { value: 'list', label: '普通列表' },
];
const TOPIC_MODES = [
  { value: 'comparison', label: '跨地概念' },
  { value: 'list', label: '词条发音卡' },
  { value: 'gallery', label: '图鉴画廊' },
];

function isWithin(code, parent) {
  return Boolean(code && parent && (code === parent || code.startsWith(`${parent}.`)));
}

function positiveId(value) {
  if (typeof value === 'number') return Number.isSafeInteger(value) && value > 0 ? value : null;
  if (typeof value === 'string' && /^[1-9]\d{0,17}$/u.test(value)) {
    const parsed = Number(value);
    return Number.isSafeInteger(parsed) ? parsed : null;
  }
  return null;
}

export default {
  components: {
    CollectionHeaderCard,
    CollectionGalleryGrid,
    DialectTreeFilterBar,
    RegionalSoundPreviews,
    CollectionConceptPanel,
    CulturalMediaFigure,
    BaseButton,
    BaseField,
    BaseLoading,
    EmptyState,
    KinshipDirectory,
    KinshipPackView,
    PhraseStream,
  },
  props: {
    topicId: { type: [Number, String], default: null },
    preset: { type: String, default: '' },
    mode: { type: String, default: '' },
    dialect: { type: String, default: '' },
    initialConcept: { type: String, default: '' },
  },
  emits: ['update:mode', 'metadata', 'result-change', 'record'],
  setup() {
    return { kinshipCalculator: shallowRef(null) };
  },
  data() {
    return {
      topic: null,
      material: null,
      dialectName: '',
      resolvedDialect: '',
      resolvedDialectId: null,
      kinshipError: false,
      concepts: [],
      activePrefix: '',
      query: '',
      submittedQuery: '',
      expanded: {},
      selection: '',
      nextPage: null,
      generation: 0,
      smoothPages: useSmoothList(),
      sessionIsCurrent: null,
      loading: true,
      pageRequest: null,
      pageFailed: false,
      error: '',
    };
  },
  computed: {
    paging() { return Boolean(this.pageRequest); },
    emptyTitle() {
      if (this.activePrefix) {
        return this.nextPage ? '已载入的概念暂无这个方言的试听' : '这个方言范围暂无试听';
      }
      return this.submittedQuery ? '没有找到匹配的概念' : '这个集盒暂未收录概念';
    },
    isKinship() {
      return this.preset === 'kinship' || this.topic?.presentation?.kind === 'kinship';
    },
    activeDialect() {
      const published = this.topic?.presentation?.dialect;
      return this.resolvedDialect
        || (this.dialect && (!published || isWithin(this.dialect, published)) ? this.dialect : '')
        || published || browsingCode.value;
    },
    modes() { return this.isKinship ? KINSHIP_MODES : TOPIC_MODES; },
    activeMode() {
      if (this.modes.some(({ value }) => this.mode === value)) return this.mode;
      return this.canSplitList ? 'list' : this.modes[0].value;
    },
    canSplitList() {
      return layoutState.isSplitView
        && !this.isKinship && this.preset !== 'daily-expressions';
    },
    wideList() { return this.canSplitList && this.activeMode === 'list'; },
    selectedConcept() {
      return this.visibleConcepts.find((item) => item.code === this.selection);
    },
    restoring() {
      return Boolean(this.wideList && !this.loading && this.selection
        && !this.selectedConcept && this.nextPage
        && !this.directoryConcepts.some((row) => row.code === this.selection));
    },
    restorePage() {
      return this.restoring && !this.paging && !this.pageFailed ? this.nextPage : null;
    },
    current() {
      // Never write a temporary first row back to the route during restoration.
      if (!this.wideList || this.loading || this.restoring) return null;
      return this.selectedConcept || this.visibleConcepts[0] || null;
    },
    title() {
      if (this.topic?.title) return this.topic.title;
      if (this.isKinship) return '亲属称谓集盒';
      if (this.preset === 'daily-expressions') return '日常寒暄集盒';
      return '集盒目录';
    },
    expressionSounds() {
      const local = primaryAccent();
      return Object.fromEntries(Object.entries(this.expanded).map(([id, data]) => (
        [id, wordReadings(data.rows, {}, local)
          .filter((sound) => matchesDialect(sound.dialect, this.activePrefix))]
      )));
    },
    directoryConcepts() {
      const graphCodes = new Set((this.material?.content?.nodes || []).map(
        ({ concept_code: code }) => code,
      ).filter(Boolean));
      return this.concepts.filter(({ code }) => !graphCodes.has(code));
    },
    dialects() { return previewDialects(this.directoryConcepts); },
    visibleConcepts() {
      return matchingPreviews(this.directoryConcepts, this.activePrefix);
    },
    kinshipCalculatedRole() {
      if (!this.isKinship || this.activeMode !== 'calculator' || !this.material) return null;
      const calc = this.kinshipCalculator;
      if (!calc?.session?.path?.length || !calc.current) return null;
      if (calc.current.personToken === 'p0') return null;
      const { role } = calc;
      if (!role || role.id === this.material.content?.selfId) return null;
      return role;
    },
    kinshipEntryId() {
      const terms = this.kinshipCalculatedRole?.terms || [];
      const bound = terms.find((term) => (
        term?.status === 'bound' && (positiveId(term.sense_entry_id) || positiveId(term.entry_id))
      ));
      if (bound) return positiveId(bound.sense_entry_id) || positiveId(bound.entry_id);
      const linked = terms.find(
        (term) => positiveId(term?.sense_entry_id) || positiveId(term?.entry_id),
      );
      return linked ? (positiveId(linked.sense_entry_id) || positiveId(linked.entry_id)) : null;
    },
    kinshipActionPrompt() {
      const role = this.kinshipCalculatedRole;
      if (!role) return '';
      if (this.kinshipEntryId) {
        return `你们村怎么叫「${role.label}」？录一段真实乡音对照。`;
      }
      const pending = !role.terms?.length || role.terms.some((term) => term?.status === 'rolePending');
      if (pending) {
        return `「${role.label}」当地称谓待核定，欢迎先录下你们村的叫法。`;
      }
      return `「${role.label}」暂缺关联词条录音，欢迎录下你们村的叫法。`;
    },
    routeKey() {
      return JSON.stringify([
        this.topicId, this.preset, this.dialect || browsingCode.value,
        productProfile.key, productProfile.default_dialect, readAppSession().id,
      ]);
    },
  },
  watch: {
    routeKey: { immediate: true, handler: 'load' },
    mode() {
      if (this.loading || !this.sessionIsCurrent?.()) {
        this.load();
        return;
      }
      this.smoothPages.invalidate();
      this.pageRequest = null;
      this.prefetchSecondPage();
    },
    activePrefix() {
      this.stopPlayback();
      // An excluded selection has not gone missing from a later page.
      if (!this.selectedConcept && !this.loading) this.selection = '';
    },
    restorePage(page) {
      if (page) this.loadPage(page);
    },
    current(concept) {
      if (concept && !this.expanded[concept.id]) this.loadExpressions(concept.id);
      if (concept) rememberTopicSelection(this.topicId, this.activeMode, concept.code);
    },
    activeMode() {
      if (this.topic && !this.isKinship) {
        rememberTopicSelection(this.topicId, this.activeMode, this.selection);
      }
      this.stopPlayback();
      this.publishMetadata();
    },
  },
  mounted() {
    this.syncKinshipCalculator();
  },
  updated() {
    this.syncKinshipCalculator();
  },
  beforeUnmount() {
    this.generation += 1;
    this.kinshipCalculator = null;
    this.smoothPages.invalidate();
  },
  methods: {
    openLexiconTopics,
    openGalleryConcept(concept) {
      return openConcept(concept.id, concept.code);
    },
    chooseConcept(concept) {
      if (!this.wideList) return openConcept(concept.id, concept.code);
      this.stopPlayback();
      this.selection = concept.code;
      return undefined;
    },
    async turnConcept(step) {
      if (!this.current || this.paging) return;
      const selected = this.current;
      const prefix = this.activePrefix;
      const index = this.visibleConcepts.indexOf(selected) + step;
      if (index === this.visibleConcepts.length && this.nextPage) {
        await this.loadPage(this.nextPage);
        if (this.current?.id !== selected.id || prefix !== this.activePrefix
          || this.pageFailed) return;
      }
      const count = this.visibleConcepts.length;
      if (count) this.chooseConcept(this.visibleConcepts[(index + count) % count]);
    },
    publishMetadata() {
      this.$emit('metadata', {
        title: this.title,
        mode: this.activeMode,
        dialect: this.activeDialect,
        kinship: this.isKinship,
      });
    },
    stopPlayback() {
      [
        this.$refs.phrases, this.$refs.calculator, this.$refs.directory,
        this.$refs.wordPlayers, this.$refs.currentPlayer, this.$refs.gallery,
      ].flat().forEach((player) => player?.stopPlayback?.());
    },
    async load() {
      this.generation += 1;
      const { generation } = this;
      this.sessionIsCurrent = captureSessionCheck();
      this.smoothPages.invalidate();
      this.stopPlayback();
      this.selection = this.submittedQuery ? '' : this.initialConcept;
      this.error = '';
      this.loading = true;
      this.topic = null;
      this.material = null;
      this.dialectName = '';
      this.resolvedDialect = '';
      this.resolvedDialectId = null;
      this.kinshipCalculator = null;
      this.kinshipError = false;
      this.concepts = [];
      this.activePrefix = '';
      this.expanded = {};
      this.nextPage = null;
      this.pageRequest = null;
      this.pageFailed = false;
      try {
        if (this.topicId) await this.loadPage(1, generation);
        if (!this.isCurrentGeneration(generation)) return;
        if (this.isKinship) {
          if (this.activeDialect === 'all' && !this.topic) {
            const catalog = await listLexiconTopics(1, { roots: 1, page_size: 100 });
            if (!this.isCurrentGeneration(generation)) return;
            const roots = catalog.results || [];
            const found = roots.flatMap((row) => [row, ...(row.children || [])])
              .find((row) => row.presentation?.kind === 'kinship');
            if (found) await this.loadPage(1, generation, found.id);
          }
          if (this.isCurrentGeneration(generation)) await this.loadKinship(generation);
        }
      } catch {
        if (this.isCurrentGeneration(generation)) this.error = '集盒暂时无法读取';
      } finally {
        if (generation === this.generation) {
          this.loading = false;
          this.prefetchSecondPage();
          this.publishMetadata();
        }
      }
    },
    async loadKinship(generation) {
      const possible = [...new Set([
        this.activeDialect, this.topic?.presentation?.dialect, browsingCode.value,
      ].filter((code) => code && code !== 'all'))];
      const findMaterial = async ([code, ...rest]) => {
        if (!code || !this.isCurrentGeneration(generation)) return null;
        try {
          const response = await loadLocalMaterials(code);
          const actual = response.dialect?.qualified_code;
          const material = response.packs?.kinship;
          if (material?.content?.nodes?.length && isWithin(code, actual)
            && (!this.topic || String(material.official_topic?.id) === String(this.topic.id))) {
            return { material, dialect: response.dialect };
          }
        } catch {
          // A different published scope may still have the requested material.
        }
        return findMaterial(rest);
      };
      const result = await findMaterial(possible);
      if (!this.isCurrentGeneration(generation)) return;
      this.material = result?.material || null;
      this.resolvedDialect = result?.dialect?.qualified_code || '';
      this.resolvedDialectId = positiveId(result?.dialect?.id);
      this.dialectName = readingLocation(result?.dialect) || result?.dialect?.name || '';
      this.kinshipError = Boolean(possible.length && !result);
    },
    search() {
      this.submittedQuery = this.query.trim().slice(0, 120);
      return this.load();
    },
    isCurrentGeneration(generation) {
      if (generation !== this.generation) return false;
      if (this.sessionIsCurrent()) return true;
      this.load();
      return false;
    },
    readTopicPage(id, page) {
      const dialect = this.activeDialect === 'all' ? '' : this.activeDialect;
      return getLexiconTopic(id, page, this.submittedQuery, dialect);
    },
    prefetchSecondPage() {
      // Route restoration already consumes the next page as foreground work.
      // Keep its failure visible and its retry explicit.
      if (this.nextPage !== 2 || this.paging || this.restoring || this.pageFailed) return;
      const { generation } = this;
      const id = this.topicId || this.topic?.id;
      this.smoothPages.prefetch(2, () => this.readTopicPage(id, 2), () => (
        generation === this.generation && this.sessionIsCurrent() && !this.restoring
      ));
    },
    async loadPage(page, generation = this.generation, id = this.topicId || this.topic?.id) {
      if (this.paging || (page !== 1 && page !== this.nextPage)
        || !this.isCurrentGeneration(generation)) return;
      const token = Symbol('topic-page');
      this.pageRequest = token;
      const current = () => this.pageRequest === token && this.isCurrentGeneration(generation);
      this.pageFailed = false;
      try {
        const fetchPage = () => this.readTopicPage(id, page);
        const response = await (page === 1 ? fetchPage() : this.smoothPages.take(page, fetchPage));
        if (!current() || !response) return;
        if (response.topic?.id == null || !Array.isArray(response.results)) {
          throw new Error('Invalid topic');
        }
        const rows = new Map(this.concepts.map((row) => [String(row.id), row]));
        const priorCount = rows.size;
        response.results.forEach((row) => rows.set(String(row.id), row));
        if (response.next && rows.size === priorCount) throw new Error('Topic page did not advance');
        if (page === 1) this.topic = response.topic;
        this.concepts = [...rows.values()];
        this.nextPage = response.next ? page + 1 : null;
      } catch (error) {
        if (!current()) return;
        if (page === 1) throw error;
        this.pageFailed = true;
      } finally {
        if (this.pageRequest === token) this.pageRequest = null;
      }
    },
    async loadExpressions(id) {
      const { generation } = this;
      if (!this.isCurrentGeneration(generation)) return;
      const token = Symbol('concept-expressions');
      const current = {
        token, loading: true, error: false, rows: [], next: null,
      };
      this.expanded[id] = current;
      try {
        const response = await listExpressions(id, 1);
        if (!this.isCurrentGeneration(generation) || this.expanded[id]?.token !== token) return;
        this.expanded[id] = {
          token,
          loading: false,
          next: response.next,
          rows: response.results || [],
        };
      } catch {
        if (this.isCurrentGeneration(generation) && this.expanded[id]?.token === token) {
          this.expanded[id] = { ...current, loading: false, error: true };
        }
      }
    },
    toggleExpressions(id) {
      if (this.expanded[id]) delete this.expanded[id];
      else this.loadExpressions(id);
    },
    openTopic(id) {
      openPage(ROUTES.collectionDetail, {
        topic_id: id, ...(this.dialect ? { dialect: this.dialect } : {}),
      });
    },
    syncKinshipCalculator() {
      const calculator = this.$refs.calculator?.$refs?.calculator || null;
      if (this.kinshipCalculator !== calculator) {
        this.kinshipCalculator = calculator;
      }
    },
    onKinshipResultChange(result) {
      this.syncKinshipCalculator();
      this.$emit('result-change', result);
    },
    recordKinship() {
      this.stopPlayback();
      const entryId = this.kinshipEntryId;
      if (entryId) {
        goRecord({
          entry_id: entryId,
          ...(this.resolvedDialectId ? { dialect_id: this.resolvedDialectId } : {}),
        });
        return;
      }
      goRecord();
    },
    suggestKinship() {
      const params = contentFeedbackParams('kinship', this.activeDialect);
      if (!params) return;
      const editor = kinshipEditor(
        params,
        this.material,
        this.kinshipCalculatedRole,
        this.kinshipCalculator?.path,
      );
      if (requireAuth('content_feedback', editor)) {
        openPage(ROUTES.mailSend, kinshipMailRoute(params, editor));
      }
    },
  },
};
</script>

<style scoped>
.collection-box,
.collection-box__directory,
.collection-box__reader {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-3);
  min-width: 0;
}
.collection-box {
  width: 100%;
  max-width: 46rem;
  margin-inline: auto;
}
.collection-box--wide { max-width: 1120px; }
.collection-box--gallery { max-width: 64rem; }
.collection-box__reader--wide { grid-template-columns: minmax(230px, 38fr) minmax(0, 62fr); }
.collection-box__list, .collection-box__current { min-width: 0; }
.collection-box__reader--wide .collection-box__list {
  position: sticky;
  top: 0;
  align-self: start;
  max-height: calc(100vh - var(--app-header-height) - 40px);
  max-height: calc(100dvh - var(--app-header-height) - 40px);
}
.collection-box__card, .collection-box__current {
  overflow-wrap: anywhere;
  padding: var(--space-3);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
  color: var(--text-color);
}
.collection-box__current {
  min-height: min(54vh, 36rem);
  position: sticky;
  top: 0;
  align-self: start;
}
@media (max-width: 1299px) {
  .collection-box__reader--wide { grid-template-columns: minmax(0, 1fr); }
  .collection-box__reader--wide .collection-box__list {
    position: static;
    max-height: min(25vh, 14rem);
  }
  .collection-box__current { position: static; }
}
.collection-box__card { margin-bottom: var(--space-2); padding: 0; }
.collection-box__card :deep(.concept-reader) { padding: 0 var(--space-3) var(--space-3); }
.collection-box__card--active,
.collection-box__card:hover { background: var(--accent-subtle-color); }
.collection-box__card--active { box-shadow: inset 3px 0 0 var(--accent-color); }
.collection-box__link {
  cursor: pointer;
  flex: 1 1 7rem;
  min-width: 0;
  min-height: 44px;
  align-content: center;
  padding: var(--space-1) var(--space-3);
  display: grid;
  gap: var(--space-1);
}
.collection-box__link:focus-visible {
  outline: 2px solid var(--accent-color);
  outline-offset: -2px;
}
.collection-box__heading, .collection-box__modes {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  min-width: 0;
  gap: var(--space-2);
}
.collection-box__heading :deep(.base-button) { margin-inline: var(--space-2); }
.collection-box__thumb {
  flex: none;
  margin-inline-start: var(--space-3);
}
.collection-box__search {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: var(--space-2);
}
.collection-box__kinship {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-2);
  min-width: 0;
}
.collection-box__kinship-actions {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-2);
  min-width: 0;
  padding: var(--space-3);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-color);
  overflow-wrap: anywhere;
}
.collection-box__kinship-prompt {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
  line-height: 1.6;
}
.collection-box__modes :deep(.base-button) { margin-inline: 0; }
.collection-box__previews { padding: 0 var(--space-2) var(--space-2); }
.collection-box__name { font-size: var(--font-size-base); font-weight: 650; }
.collection-box__note { color: var(--text-secondary-color); line-height: 1.6; }
.collection-box__compare { color: var(--accent-color); font-size: var(--font-size-sm); }
</style>
