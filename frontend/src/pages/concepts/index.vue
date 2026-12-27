<template>
  <PageShell
    :title="heading"
    :back-fallback="browseRoute"
  >
    <view class="lexicon-browser">
      <view
        v-if="['concepts', 'source'].includes(mode)"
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
          :loading="busy && !showDiscovery"
          @click="search"
        />
      </view>
      <view
        v-if="mode === 'concepts'"
        class="lexicon-browser__section-bar"
      >
        <text class="lexicon-browser__section-title">
          {{ conceptSectionTitle }}
        </text>
        <BaseButton
          v-if="showDiscovery && moreDiscoveryTopics"
          text="全部主题"
          size="small"
          variant="ghost"
          @click="openTopicDirectory()"
        />
        <BaseButton
          v-else-if="!showDiscovery"
          toolbar
          icon="arrow-left"
          title="返回主题"
          aria-label="返回主题"
          size="small"
          variant="ghost"
          @click="clearQuery"
        />
      </view>
      <view
        v-if="topicCards.length"
        class="lexicon-topic-grid"
        :class="{ 'lexicon-topic-grid--discovery': showDiscovery }"
        aria-label="官方集盒"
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
            v-if="(mode === 'topics' || showDiscovery) && topic.children?.length"
            class="lexicon-topic-card__children"
          >
            <BaseButton
              v-for="child in topic.children.slice(0, showDiscovery ? 2 : 3)"
              :key="child.id"
              :text="child.title"
              size="small"
              variant="ghost"
              @click="openTopic(child.id)"
            />
          </view>
        </view>
      </view>
      <DialectTreeFilterBar
        v-if="dialects.length || activePrefix"
        v-model="activePrefix"
        :dialects="dialects"
        label="筛选已载入的概念试听"
      />
      <view
        v-if="busy && !page"
      >
        <BaseLoading :text="isTopicDirectory ? '正在读取主题…' : '正在查找…'" />
      </view>
      <EmptyState
        v-else-if="error && !page"
        :title="isTopicDirectory ? '集盒暂时无法读取' : '暂时无法读取资料'"
        action-text="重试"
        @action="load(1)"
      />
      <EmptyState
        v-else-if="!resultRows.length && !topicCards.length"
        :title="emptyTitle"
        :action-text="emptyAction"
        @action="clearQuery"
      />
      <view
        v-if="resultRows.length"
        class="lexicon-browser__rows"
      >
        <view
          v-for="row in resultRows"
          :key="row.id"
          class="lexicon-browser__result"
        >
          <BaseButton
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
          <RegionalSoundPreviews
            v-if="mode === 'concepts' && row.preview_variants?.length"
            class="lexicon-browser__previews"
            :variants="row.preview_variants"
          />
        </view>
      </view>
      <text
        v-if="activePrefix && hasMore"
        class="lexicon-browser__description"
      >
        仅筛选已载入的试听，可继续加载
      </text>
      <BaseButton
        v-if="!showDiscovery && hasMore"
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
          v-if="mode === 'sources'"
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
          v-if="showDiscovery"
          text="浏览全部词义"
          variant="ghost"
          size="small"
          @click="openConceptIndex"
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
import { nativePageShareMessage, publicPageShareMessage } from '@/services/contentShare';
import { useDialectCapabilities } from '@/services/dialectCapabilities';
import { paneShareMessage } from '@/services/layoutState';
import * as platform from '@/services/platform';
import { showWechatShareMenu, WECHAT_SHARE_IMAGE } from '@/services/pageShare';
import BaseButton from '@/components/BaseButton.vue';
import DialectTreeFilterBar from '@/components/DialectTreeFilterBar.vue';
import { matchingPreviews, previewDialects } from '@/components/collections/conceptPreviews';
import BaseField from '@/components/BaseField.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import PageShell from '@/components/PageShell.vue';
import RegionalSoundPreviews from '@/components/lexicon/RegionalSoundPreviews.vue';
import useSmoothList from '@/composables/useSmoothList';
import {
  goCollections, goEntryDetail, ROUTES,
} from '@/services/navigation';
import {
  getLexiconSource, listLexiconSources, listLexiconTopics,
  openConcept, openLexiconAtlas, openLexiconSource, openLexiconTopic, openLexiconTopics,
  searchConcepts,
} from '@/services/lexicon';
import { sourceLocator, sourceTitle } from '@/utils/lexiconPresentation';
import { primaryAccent } from '@/utils/readingPreference';
import { productProfile } from '@/services/productProfile';
import { captureSessionCheck, readAppSession } from '@/services/session';

const DISCOVERY_TOPIC_LIMIT = 4;

function hasNativeMiniShare() {
  return Boolean(
    ('canUseNativeMiniProgramShare' in platform && platform.canUseNativeMiniProgramShare?.())
    || ('isWechatMiniProgram' in platform && platform.isWechatMiniProgram?.())
    || ('isXhsMiniProgram' in platform && platform.isXhsMiniProgram?.()),
  );
}

export default {
  components: {
    BaseButton,
    BaseField,
    BaseLoading,
    EmptyState,
    PageShell,
    RegionalSoundPreviews,
    DialectTreeFilterBar,
  },
  setup() { return { caps: useDialectCapabilities() }; },
  data() {
    return {
      browseRoute: ROUTES.search,
      mode: 'concepts',
      itemId: null,
      query: '',
      submittedQuery: '',
      browseAll: false,
      rows: [],
      activePrefix: '',
      title: '',
      page: 0,
      hasMore: false,
      busy: false,
      error: false,
      version: 0,
      smoothPages: useSmoothList(),
      sessionIsCurrent: null,
      showResources: false,
    };
  },
  computed: {
    catalogScope() {
      const { id } = readAppSession();
      return JSON.stringify([
        productProfile.key, productProfile.default_dialect, id, primaryAccent()?.id,
      ]);
    },
    canBrowseAtlas() { return Boolean(this.caps.hasAtlas); },
    showDiscovery() {
      return this.mode === 'concepts' && !this.submittedQuery && !this.browseAll;
    },
    isTopicDirectory() { return this.mode === 'topics' || this.showDiscovery; },
    moreDiscoveryTopics() {
      return this.rows.length > DISCOVERY_TOPIC_LIMIT || this.hasMore;
    },
    conceptSectionTitle() {
      if (this.showDiscovery) return '按主题找';
      return this.submittedQuery ? `“${this.submittedQuery}”的查找结果` : '全部词义';
    },
    heading() {
      if (this.title) return this.title;
      if (this.mode === 'topics') return '按主题找';
      return this.mode === 'sources' || this.mode === 'source' ? '辞书来源' : '查各地说法';
    },
    topicCards() {
      if (this.showDiscovery) return this.rows.slice(0, DISCOVERY_TOPIC_LIMIT);
      if (this.mode === 'topics') return this.rows;
      return [];
    },
    dialects() {
      return this.mode === 'concepts' && !this.isTopicDirectory ? previewDialects(this.rows) : [];
    },
    resultRows() {
      if (this.isTopicDirectory) return [];
      return this.mode === 'concepts' ? matchingPreviews(this.rows, this.activePrefix) : this.rows;
    },
    searchLabel() {
      if (this.mode === 'source') return '按写法查这本书';
      return '想查什么说法';
    },
    emptyTitle() {
      if (this.activePrefix) {
        return this.hasMore ? '已载入的概念暂无这个方言的试听' : '这个方言范围暂无试听';
      }
      if (this.showDiscovery) return '暂无可浏览的主题';
      if (this.mode === 'topics') return '当前没有开放的官方集盒';
      return '没有找到公开资料';
    },
    emptyAction() {
      return !this.activePrefix && this.submittedQuery && !this.isTopicDirectory ? '清除关键词' : '';
    },
  },
  watch: {
    catalogScope() {
      if (this.sessionIsCurrent) this.load(1);
    },
  },
  onShow() {
    if (this.sessionIsCurrent && !this.sessionIsCurrent()) this.load(1);
    if (hasNativeMiniShare()) showWechatShareMenu();
  },
  // #ifdef MP-WEIXIN || MP-XHS || MP-QQ
  onShareAppMessage() {
    const message = paneShareMessage() || publicPageShareMessage(ROUTES.concepts, {}, this);
    return nativePageShareMessage({
      title: message.title,
      path: message.path,
      imageUrl: message.imageUrl || WECHAT_SHARE_IMAGE,
    });
  },
  // #endif
  // #ifdef MP-WEIXIN
  onShareTimeline() {
    const message = paneShareMessage() || publicPageShareMessage(ROUTES.concepts, {}, this);
    return {
      title: message.title,
      query: message.query || '',
      imageUrl: message.imageUrl || WECHAT_SHARE_IMAGE,
    };
  },
  // #endif
  onLoad(options) {
    const safeId = (value) => /^[1-9][0-9]*$/.test(value || '');
    if (safeId(options?.source_id)) {
      this.mode = 'source';
      this.itemId = options.source_id;
    } else if (options?.mode === 'topics') {
      this.mode = 'topics';
    }
    if (this.mode !== 'topics' && typeof options?.q === 'string') {
      this.query = options.q.slice(0, 120);
      this.submittedQuery = this.query.trim();
    }
    this.load(1);
  },
  onUnload() {
    this.version += 1;
    this.smoothPages.invalidate();
    this.busy = false;
  },
  methods: {
    openAtlas: openLexiconAtlas,
    openCollections: goCollections,
    openTopic: openLexiconTopic,
    openTopicDirectory: openLexiconTopics,
    rowTitle(row) {
      return this.mode === 'sources' ? sourceTitle(row.title) : row.label || row.title || row.headword;
    },
    rowDescription(row) {
      return row.definition || row.description || sourceLocator(row.locator);
    },
    switchMode(mode) {
      if (this.mode === mode) return undefined;
      this.mode = mode;
      this.showResources = mode === 'sources';
      this.title = '';
      if (mode === 'concepts') return this.search();
      return this.load(1);
    },
    openConceptIndex() {
      this.query = '';
      this.submittedQuery = '';
      this.browseAll = true;
      return this.load(1);
    },
    search() {
      this.submittedQuery = this.query.trim();
      this.browseAll = false;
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
      if (this.isTopicDirectory) return listLexiconTopics(page, { roots: 1 });
      switch (this.mode) {
        case 'sources': return listLexiconSources(page);
        case 'source': return getLexiconSource(this.itemId, { q: this.submittedQuery, page });
        default: return searchConcepts({ q: this.submittedQuery, page });
      }
    },
    isCurrentVersion(version) {
      if (version !== this.version) return false;
      if (this.sessionIsCurrent()) return true;
      this.load(1);
      return false;
    },
    async load(page) {
      if (page > 1 && (this.busy || !this.hasMore || page !== this.page + 1
        || !this.isCurrentVersion(this.version))) return;
      if (page === 1) {
        this.version += 1;
        this.sessionIsCurrent = captureSessionCheck();
        this.smoothPages.invalidate();
        this.rows = [];
        this.activePrefix = '';
        this.page = 0;
        this.hasMore = false;
      }
      const { version } = this;
      this.busy = true;
      this.error = false;
      try {
        const result = await (page === 1 ? this.fetchRows(1)
          : this.smoothPages.take(page, () => this.fetchRows(page)));
        if (!this.isCurrentVersion(version) || !result) return;
        const rows = new Map([...this.rows, ...result.results].map((row) => [String(row.id), row]));
        this.rows = [...rows.values()];
        this.title = sourceTitle(result.source?.title) || '';
        this.page = page;
        this.hasMore = Boolean(result.next);
        if (page === 1 && this.hasMore && !this.showDiscovery) {
          this.smoothPages.prefetch(
            2,
            () => this.fetchRows(2),
            () => version === this.version && this.sessionIsCurrent(),
          );
        }
      } catch {
        if (this.isCurrentVersion(version)) this.error = true;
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
.lexicon-browser__navigation,
.lexicon-topic-card__children {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1);
}

.lexicon-browser__section-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-1) var(--space-2);
  min-height: 40px;
}

.lexicon-browser__section-title {
  font-size: var(--font-size-lg);
  font-weight: 700;
  color: var(--text-color);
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

.lexicon-topic-grid--discovery {
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 10rem), 1fr));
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

.lexicon-topic-grid--discovery .lexicon-topic-card__title {
  font-size: var(--font-size-base);
}

.lexicon-topic-card__children {
  padding: 0 var(--space-3) var(--space-2);
}

.lexicon-topic-grid--discovery .lexicon-topic-card__children {
  padding-inline: var(--space-2);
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

.lexicon-browser__row { min-height: 44px; padding-block: var(--space-1); }
.lexicon-browser__previews { padding: 0 var(--space-3) var(--space-2); }

.lexicon-browser__result + .lexicon-browser__result {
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
