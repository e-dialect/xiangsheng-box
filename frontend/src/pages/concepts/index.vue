<template>
  <PageShell
    :title="heading"
    :back-fallback="backFallback"
  >
    <view class="lexicon-browser">
      <view
        v-if="mode === 'topic'"
        class="lexicon-browser__path"
      >
        <BaseButton
          text="全部主题"
          size="small"
          variant="ghost"
          @click="backToTopics"
        />
        <BaseButton
          v-if="currentTopic?.parent_id"
          text="上一级主题"
          size="small"
          variant="ghost"
          @click="openParent"
        />
      </view>
      <text
        v-if="mode === 'topic' && description"
        class="lexicon-browser__topic-intro"
      >
        {{ description }}
      </text>
      <view
        v-if="isKinshipTopic"
        class="lexicon-browser__tabs"
        role="group"
        aria-label="亲属称谓查阅方式"
      >
        <BaseButton
          text="浏览称谓"
          size="small"
          :variant="shelfView === 'list' ? 'primary' : 'ghost'"
          :aria-pressed="shelfView === 'list' ? 'true' : 'false'"
          @click="switchShelfView('list')"
        />
        <BaseButton
          text="按亲戚关系找"
          size="small"
          :variant="shelfView === 'kinship' ? 'primary' : 'ghost'"
          :aria-pressed="shelfView === 'kinship' ? 'true' : 'false'"
          @click="switchShelfView('kinship')"
        />
      </view>
      <view
        v-if="showKinshipView"
        class="lexicon-kinship"
      >
        <BaseLoading
          v-if="kinshipLoading"
          text="正在读取亲戚计算资料…"
        />
        <EmptyState
          v-else-if="kinshipError"
          title="亲戚计算资料暂时无法读取"
          description="可以重试，或先浏览本集盒里的称谓词条。"
          action-text="重试"
          @action="ensureKinshipMaterial"
        />
        <KinshipPackView
          v-else-if="kinshipMaterial"
          embedded
          :material="kinshipMaterial"
          :dialect-name="kinshipDialectName"
          :initial-concept="kinshipConcept"
          @result-change="kinshipResult = $event"
          @suggest="suggestKinship"
        />
        <EmptyState
          v-else
          title="暂未发布亲戚计算资料"
          description="可以浏览称谓词条，或补充当地称谓。"
          action-text="补充当地称谓"
          @action="suggestKinship"
        />
      </view>
      <view
        v-if="topicCards.length"
        class="lexicon-topic-grid"
        :aria-label="mode === 'topics' ? '官方集盒' : '下一级主题'"
      >
        <view
          v-for="topic in topicCards"
          :key="topic.id"
          class="lexicon-topic-card"
        >
          <BaseButton
            class="lexicon-topic-card__button"
            :text="topic.title"
            :aria-label="`打开${topic.title}集盒`"
            shape="rectangle"
            variant="light"
            block
            @click="openTopic(topic.id)"
          >
            <view class="lexicon-topic-card__content">
              <text class="lexicon-topic-card__title">
                {{ topic.title }}
              </text>
              <text
                v-if="topic.description"
                class="lexicon-browser__description"
              >
                {{ topic.description }}
              </text>
              <text
                class="lexicon-browser__chevron"
                aria-hidden="true"
              >
                ›
              </text>
            </view>
          </BaseButton>
          <view
            v-if="mode === 'topics' && topic.children?.length"
            class="lexicon-topic-card__children"
          >
            <BaseButton
              v-for="child in topic.children.slice(0, 3)"
              :key="child.id"
              :text="child.title"
              size="small"
              variant="ghost"
              @click="openTopic(child.id)"
            />
          </view>
        </view>
      </view>
      <view
        v-if="['concepts', 'topic', 'source'].includes(mode) && !showKinshipView"
        class="lexicon-browser__search"
      >
        <BaseField
          v-model="query"
          name="query"
          aria-role="searchbox"
          :aria-label="searchLabel"
          :placeholder="mode === 'concepts' ? '输入要查的意思' : searchLabel"
          :maxlength="120"
          confirm-type="search"
          clearable
          @confirm="search"
        />
        <BaseButton
          text="查找"
          :loading="busy"
          @click="search"
        />
      </view>
      <view
        v-if="!showKinshipView && busy && !page"
      >
        <BaseLoading :text="mode === 'topics' ? '正在读取官方集盒…' : '正在查找…'" />
      </view>
      <EmptyState
        v-else-if="!showKinshipView && error && !page"
        :title="mode === 'topics' || mode === 'topic' ? '集盒暂时无法读取' : '暂时无法读取资料'"
        action-text="重试"
        @action="load(1)"
      />
      <EmptyState
        v-else-if="!showKinshipView && !resultRows.length && !topicCards.length"
        :title="emptyTitle"
        :action-text="submittedQuery ? '清除关键词' : ''"
        @action="clearQuery"
      />
      <view
        v-if="!showKinshipView && resultRows.length"
        class="lexicon-browser__rows"
      >
        <BaseButton
          v-for="row in resultRows"
          :key="row.id"
          class="lexicon-browser__row"
          :text="rowTitle(row)"
          variant="light"
          shape="rectangle"
          block
          @click="select(row)"
        >
          <view class="lexicon-topic-card__content">
            <text class="lexicon-browser__row-title">
              {{ rowTitle(row) }}
            </text>
            <text
              v-if="rowDescription(row)"
              class="lexicon-browser__description"
            >
              {{ rowDescription(row) }}
            </text>
            <text
              class="lexicon-browser__chevron"
              aria-hidden="true"
            >
              ›
            </text>
          </view>
        </BaseButton>
      </view>
      <BaseButton
        v-if="!showKinshipView && hasMore"
        :text="error ? '重试加载' : '查看更多'"
        :loading="busy"
        variant="ghost"
        @click="load(page + 1)"
      />
      <view
        v-if="!itemId"
        class="lexicon-browser__navigation"
      >
        <BaseButton
          v-if="mode !== 'topics'"
          text="按主题找"
          variant="ghost"
          size="small"
          @click="switchMode('topics')"
        />
        <BaseButton
          v-if="mode !== 'concepts'"
          text="查各地说法"
          variant="ghost"
          size="small"
          @click="switchMode('concepts')"
        />
        <BaseButton
          text="更多资料"
          variant="ghost"
          size="small"
          :aria-expanded="showResources"
          aria-controls="lexicon-resources"
          @click="showResources = !showResources"
        />
      </view>
      <view
        v-if="!itemId && showResources"
        id="lexicon-resources"
        class="lexicon-browser__navigation"
      >
        <BaseButton
          v-if="mode !== 'sources'"
          text="辞书来源"
          variant="ghost"
          size="small"
          @click="switchMode('sources')"
        />
        <BaseButton
          v-if="canBrowseAtlas"
          text="地区总览"
          variant="ghost"
          size="small"
          @click="openAtlas"
        />
        <BaseButton
          text="自定义集盒"
          size="small"
          variant="ghost"
          @click="openCollections()"
        />
      </view>
    </view>
  </PageShell>
</template>

<script>
import { isWechatMiniProgram } from '@/services/platform';
import { showWechatShareMenu } from '@/services/pageShare';
import BaseButton from '@/components/BaseButton.vue';
import BaseField from '@/components/BaseField.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import KinshipPackView from '@/components/localtools/KinshipPackView.vue';
import PageShell from '@/components/PageShell.vue';
import {
  goCollections, goEntryDetail, openPage, pageUrl, ROUTES,
} from '@/services/navigation';
import { productProfile } from '@/services/productProfile';
import { requireAuth } from '@/services/authGuard';
import { contentFeedbackParams } from '@/services/contentFeedback';
import { loadLocalMaterials } from '@/services/localTools';
import {
  getLexiconSource, getLexiconTopic, listLexiconSources, listLexiconTopics,
  openConcept, openLexiconAtlas, openLexiconSource, openLexiconTopic, openLexiconTopics,
  searchConcepts,
} from '@/services/lexicon';
import { sourceLocator, sourceTitle } from '@/utils/lexiconPresentation';
import { readingLocation } from '@/utils/dialectTree';

const DIALECT_CODE = /^[A-Za-z0-9_\u3400-\u9fff.-]{1,120}$/u;

function readDialectCode(value) {
  if (typeof value !== 'string') return '';
  let code = value;
  try {
    code = decodeURIComponent(value);
  } catch {
    return '';
  }
  return DIALECT_CODE.test(code) && code.split('.').every(Boolean) ? code : '';
}

function isDialectWithin(code, parent) {
  return Boolean(code && parent && (code === parent || code.startsWith(`${parent}.`)));
}

function isMaterialForTarget(result, target, topicId) {
  const actual = result?.dialect?.qualified_code;
  const material = result?.packs?.kinship;
  const validActual = typeof actual === 'string'
    && DIALECT_CODE.test(actual) && actual.split('.').every(Boolean);
  const isTargetOrParent = validActual
    && (actual === target || target.startsWith(`${actual}.`));
  return isTargetOrParent
    && String(material?.official_topic?.id || '') === String(topicId);
}

async function resolveKinshipMaterial(candidates, topicId, isCurrent) {
  const [dialect, ...remaining] = candidates;
  if (!dialect || !isCurrent()) return null;
  try {
    const result = await loadLocalMaterials(dialect);
    if (!isCurrent()) return null;
    if (isMaterialForTarget(result, dialect, topicId)) return { result };
  } catch {
    // Continue to the next published fallback.
  }
  return resolveKinshipMaterial(remaining, topicId, isCurrent);
}

export default {
  components: {
    BaseButton, BaseField, BaseLoading, EmptyState, KinshipPackView, PageShell,
  },
  data() {
    return {
      browseRoute: ROUTES.search,
      mode: 'concepts',
      itemId: null,
      query: '',
      submittedQuery: '',
      rows: [],
      title: '',
      description: '',
      currentTopic: null,
      shelfView: 'list',
      kinshipConcept: '',
      requestedKinshipDialect: '',
      kinshipResult: null,
      kinshipMaterial: null,
      kinshipDialect: '',
      kinshipDialectName: '',
      kinshipLoading: false,
      kinshipError: false,
      kinshipRequestId: 0,
      page: 0,
      hasMore: false,
      busy: false,
      error: false,
      version: 0,
      showResources: false,
    };
  },
  computed: {
    canBrowseAtlas() { return productProfile.key === 'pxm'; },
    isKinshipTopic() {
      return this.mode === 'topic' && this.currentTopic?.presentation?.kind === 'kinship';
    },
    showKinshipView() { return this.isKinshipTopic && this.shelfView === 'kinship'; },
    heading() {
      if (this.title) return this.title;
      if (this.mode === 'topics' || this.mode === 'topic') return '按主题找';
      return this.mode === 'sources' || this.mode === 'source' ? '辞书来源' : '查各地说法';
    },
    backFallback() {
      if (this.mode !== 'topic') return this.browseRoute;
      const params = this.currentTopic?.parent_id
        ? { topic_id: this.currentTopic.parent_id } : { mode: 'topics' };
      return pageUrl(ROUTES.concepts, params);
    },
    topicCards() {
      if (this.mode === 'topics') return this.rows;
      if (this.mode === 'topic' && !this.submittedQuery) return this.currentTopic?.children || [];
      return [];
    },
    resultRows() { return this.mode === 'topics' ? [] : this.rows; },
    searchLabel() {
      if (this.mode === 'source') return '按写法查这本书';
      return this.mode === 'topic' ? '在这个主题里找' : '想查什么说法';
    },
    emptyTitle() {
      if (this.mode === 'topics') return '当前没有开放的官方集盒';
      if (this.mode === 'topic') {
        return this.submittedQuery ? '这个主题里没有找到匹配结果' : '这个主题暂无公开内容';
      }
      return '没有找到公开资料';
    },
  },
  onShow() {
    if (isWechatMiniProgram()) showWechatShareMenu();
  },
  onLoad(options) {
    const safeId = (value) => /^[1-9][0-9]*$/.test(value || '');
    if (safeId(options?.source_id)) {
      this.mode = 'source';
      this.itemId = options.source_id;
    } else if (safeId(options?.topic_id)) {
      this.mode = 'topic';
      this.itemId = options.topic_id;
      this.shelfView = options?.view === 'kinship' ? 'kinship' : 'list';
    } else if (options?.mode === 'topics') {
      this.mode = 'topics';
    }
    this.kinshipConcept = /^[A-Za-z0-9_-]{1,80}$/.test(options?.concept || '')
      ? options.concept : '';
    this.requestedKinshipDialect = readDialectCode(options?.dialect);
    if (this.mode !== 'topics' && typeof options?.q === 'string') {
      this.query = options.q.slice(0, 120);
      this.submittedQuery = this.query.trim();
    }
    this.load(1);
  },
  onUnload() {
    this.version += 1;
    this.kinshipRequestId += 1;
  },
  methods: {
    openAtlas: openLexiconAtlas,
    openCollections: goCollections,
    openTopic: openLexiconTopic,
    switchShelfView(view) {
      if (!this.isKinshipTopic || !['list', 'kinship'].includes(view)) return;
      this.shelfView = view;
      if (view === 'kinship') this.ensureKinshipMaterial();
    },
    async ensureKinshipMaterial() {
      if (!this.isKinshipTopic || this.kinshipLoading) return;
      const expectedTopicId = String(this.currentTopic.id);
      if (String(this.kinshipMaterial?.official_topic?.id || '') === expectedTopicId
        && this.kinshipDialect) return;
      this.kinshipRequestId += 1;
      const requestId = this.kinshipRequestId;
      const topicDialect = readDialectCode(this.currentTopic.presentation?.dialect);
      const productDialect = readDialectCode(
        productProfile.local_tools_dialect || productProfile.default_dialect,
      );
      const requestedDialect = this.requestedKinshipDialect;
      const candidates = [];
      if (isDialectWithin(requestedDialect, topicDialect)) {
        candidates.push(requestedDialect);
      }
      if (topicDialect) candidates.push(topicDialect);
      if (productDialect) candidates.push(productDialect);
      const uniqueCandidates = [...new Set(candidates)];
      this.kinshipMaterial = null;
      this.kinshipDialect = '';
      this.kinshipDialectName = '';
      if (!uniqueCandidates.length) {
        this.kinshipError = true;
        return;
      }
      this.kinshipLoading = true;
      this.kinshipError = false;
      try {
        // Try the shared accent, then the published topic accent, then the station default.
        const resolved = await resolveKinshipMaterial(
          uniqueCandidates,
          expectedTopicId,
          () => requestId === this.kinshipRequestId,
        );
        if (requestId !== this.kinshipRequestId) return;
        if (resolved) {
          const { result } = resolved;
          this.kinshipMaterial = result.packs.kinship;
          this.kinshipDialect = result.dialect.qualified_code;
          this.kinshipDialectName = readingLocation(result.dialect)
            || result.dialect.name || result.dialect.qualified_code;
        }
      } finally {
        if (requestId === this.kinshipRequestId) {
          this.kinshipLoading = false;
          this.kinshipError = !this.kinshipMaterial;
        }
      }
    },
    suggestKinship() {
      const params = contentFeedbackParams('kinship', this.kinshipDialect);
      if (params && requireAuth('content_feedback', params)) openPage(ROUTES.mailSend, params);
    },
    backToTopics() { openLexiconTopics({ replace: true }); },
    openParent() { openLexiconTopic(this.currentTopic.parent_id, { replace: true }); },
    rowTitle(row) {
      return this.mode === 'sources' ? sourceTitle(row.title) : row.label || row.title || row.headword;
    },
    rowDescription(row) {
      return row.definition || row.description || sourceLocator(row.locator);
    },
    switchMode(mode) {
      if (this.mode === mode) return;
      this.mode = mode;
      this.showResources = mode === 'sources';
      this.title = '';
      this.description = '';
      if (mode === 'concepts') this.submittedQuery = this.query.trim();
      this.load(1);
    },
    search() {
      this.submittedQuery = this.query.trim();
      return this.load(1);
    },
    clearQuery() {
      this.query = '';
      return this.search();
    },
    select(row) {
      switch (this.mode) {
        case 'sources':
          openLexiconSource(row.id);
          break;
        case 'source':
          goEntryDetail(row.entry_id);
          break;
        default:
          openConcept(row.id, row.code);
      }
    },
    fetchRows(page) {
      switch (this.mode) {
        case 'sources': return listLexiconSources(page);
        case 'topics': return listLexiconTopics(page, { roots: 1 });
        case 'source': return getLexiconSource(this.itemId, { q: this.submittedQuery, page });
        case 'topic': return getLexiconTopic(this.itemId, page, this.submittedQuery);
        default: return searchConcepts({ q: this.submittedQuery, page });
      }
    },
    async load(page) {
      if (page > 1 && this.busy) return;
      this.version += 1;
      const { version } = this;
      if (page === 1) {
        this.rows = [];
        this.page = 0;
        this.hasMore = false;
      }
      this.busy = true;
      this.error = false;
      try {
        const result = await this.fetchRows(page);
        if (version !== this.version) return;
        this.rows.push(...result.results);
        this.title = sourceTitle(result.source?.title) || result.topic?.title || '';
        this.description = result.topic?.description || '';
        this.currentTopic = result.topic || null;
        if (this.isKinshipTopic && this.shelfView === 'kinship') this.ensureKinshipMaterial();
        this.page = page;
        this.hasMore = Boolean(result.next);
      } catch {
        if (version === this.version) this.error = true;
      } finally {
        if (version === this.version) this.busy = false;
      }
    },
  },
};
</script>

<style scoped>
.lexicon-browser {
  display: grid;
  max-width: 48rem;
  margin-inline: auto;
  gap: var(--space-3);
  overflow-wrap: anywhere;
}

.lexicon-browser__tabs,
.lexicon-browser__path,
.lexicon-browser__navigation,
.lexicon-topic-card__children {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1);
}

.lexicon-browser :deep(.base-button) {
  min-width: 0;
  max-width: 100%;
  height: auto;
  min-height: 40px;
  margin: 0;
  white-space: normal;
}

.lexicon-browser :deep(.t-button__content) {
  min-width: 0;
  overflow-wrap: anywhere;
  white-space: normal;
}

.lexicon-browser__topic-intro,
.lexicon-browser__description {
  color: var(--text-secondary-color);
  line-height: 1.55;
}

.lexicon-topic-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 18rem), 1fr));
  gap: var(--space-2);
}

.lexicon-topic-card,
.lexicon-browser__rows {
  display: grid;
  min-width: 0;
  align-content: start;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-color);
}

.lexicon-topic-card__button,
.lexicon-browser__row {
  width: 100%;
  min-height: 56px;
  padding: var(--space-2) var(--space-3);
  border-radius: var(--radius-md);
  color: var(--text-color);
  background: transparent;
}

.lexicon-topic-card__button :deep(.t-button__content),
.lexicon-browser__row :deep(.t-button__content) {
  width: 100%;
}

.lexicon-topic-card__content {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  width: 100%;
  min-width: 0;
  gap: var(--space-1) var(--space-2);
  text-align: start;
}

.lexicon-topic-card__content > :not(.lexicon-browser__chevron) {
  grid-column: 1;
}

.lexicon-topic-card__title,
.lexicon-browser__row-title {
  font-size: var(--font-size-base);
  font-weight: 700;
}

.lexicon-topic-card__title {
  font-size: var(--font-size-lg);
}

.lexicon-topic-card__children {
  padding: 0 var(--space-3) var(--space-2);
}

.lexicon-browser__description {
  font-size: var(--font-size-sm);
}

.lexicon-browser__chevron {
  grid-column: 2;
  grid-row: 1;
  color: var(--accent-color);
  font-size: 24px;
}

.lexicon-browser__row + .lexicon-browser__row {
  border-top: 1px solid var(--border-color);
  border-top-left-radius: 0;
  border-top-right-radius: 0;
}

.lexicon-browser__search {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: var(--space-2);
}

.lexicon-browser__search :deep(.base-field-item) {
  padding-block: 0;
}
</style>
