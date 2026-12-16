<template>
  <AppShell
    title="查找词条"
    active="search"
    :product-switch-params="productSwitchParams"
    :restore-scroll-top="restoreScrollTop"
    @scroll="searchScrollTop = $event.scrollTop"
    @scrolltolower="loadMore"
  >
    <view class="entry-search">
      <view class="entry-search__controls">
        <view class="entry-search__bar">
          <BaseField
            v-model="filters.keyword"
            name="keyword"
            aria-role="searchbox"
            :aria-label="activeSearchMode.hint"
            :placeholder="activeSearchMode.placeholder"
            :focus="focusSearch"
            :maxlength="120"
            confirm-type="search"
            clearable
            @blur="focusSearch = false"
            @confirm="search()"
          />
          <BaseButton
            block
            text="搜索"
            :loading="loading"
            @click="search()"
          />
        </view>
        <view class="entry-search__toolbar">
          <BaseButton
            variant="ghost"
            size="small"
            class="entry-search__region"
            :text="quickDialectLabel"
            aria-label="选择搜索地区"
            @click="openDialectPicker(true)"
          />
          <BaseButton
            :variant="openSections.includes('advanced') ? 'primary' : 'ghost'"
            size="small"
            icon="filter"
            :text="advancedHeader"
            :aria-expanded="openSections.includes('advanced')"
            aria-controls="entry-search-filters"
            @click="toggleSection('advanced')"
          />
          <BaseButton
            :variant="openSections.includes('tools') ? 'primary' : 'ghost'"
            size="small"
            text="更多查找"
            :aria-expanded="openSections.includes('tools')"
            aria-controls="entry-search-tools"
            @click="toggleSection('tools')"
          />
        </view>
        <view
          v-if="searchMode !== 'all' || appliedFilterLabels.length"
          class="entry-search__active"
        >
          <BaseButton
            v-if="searchMode !== 'all'"
            variant="ghost"
            size="small"
            :text="searchModeChip"
            :aria-label="`取消${activeSearchMode.label}，恢复综合搜索`"
            @click="selectMode('all')"
          />
          <text v-if="appliedFilterLabels.length">
            已筛选：{{ appliedFilterLabels.join('、') }}
          </text>
          <BaseButton
            v-if="appliedFilterLabels.length && !openSections.includes('advanced')"
            variant="ghost"
            size="small"
            text="清空筛选"
            @click="resetAdvancedFilters"
          />
        </view>
      </view>

      <view
        v-if="suggestions.length"
        class="entry-search__suggestions"
        aria-label="词条联想"
      >
        <BaseButton
          v-for="entry in suggestions"
          :key="entry.id"
          size="small"
          variant="ghost"
          :text="suggestionLabel(entry)"
          @click="goEntryDetail(entry.id)"
        />
      </view>
      <view
        v-if="openSections.includes('tools')"
        id="entry-search-tools"
        class="entry-search__panel entry-search__tools"
        aria-label="更多查找"
      >
        <view class="entry-search__tool-group">
          <text class="entry-search__tool-label">
            搜索方式
          </text>
          <view class="filter-choice">
            <BaseButton
              v-for="mode in searchModes"
              :key="mode.id"
              size="small"
              :variant="mode.id === searchMode ? 'primary' : 'ghost'"
              :aria-pressed="mode.id === searchMode"
              :text="mode.label"
              @click="selectMode(mode.id)"
            />
            <BaseButton
              v-if="searchMode === 'sound'"
              size="small"
              :variant="filters.soundScope === 'cross_accent' ? 'primary' : 'ghost'"
              :aria-pressed="filters.soundScope === 'cross_accent'"
              text="只看跨口音"
              @click="toggleSoundScope"
            />
          </view>
        </view>
        <view class="entry-search__tool-group">
          <text class="entry-search__tool-label">
            其他入口
          </text>
          <view class="filter-choice">
            <BaseButton
              v-if="showOfficialTopics"
              variant="ghost"
              size="small"
              text="官方集盒"
              @click="browseTopics"
            />
            <BaseButton
              variant="ghost"
              size="small"
              text="查各地说法"
              @click="browseConcepts"
            />
            <BaseButton
              variant="ghost"
              size="small"
              text="逐字查音"
              @click="openCharacterReadings"
            />
            <BaseButton
              variant="ghost"
              size="small"
              text="按声母、韵母和声调查字"
              @click="openSoundLookup"
            />
            <BaseButton
              v-if="canChooseAccent"
              variant="ghost"
              size="small"
              :text="readingAccentLabel ? `优先口音：${readingAccentLabel}` : '设置优先口音'"
              @click="openAccentSettings"
            />
            <BaseButton
              variant="ghost"
              size="small"
              :text="showOfficialTopics ? '自定义集盒' : '主题集盒'"
              @click="openCollections()"
            />
          </view>
        </view>
      </view>
      <DialectSelector
        v-model:visible="dialectPickerVisible"
        :value="filters.dialectId"
        :dialects="dialects"
        :default-dialect="primaryDialect"
        :owner-scope="dialectOwnerScope"
        title="选择地区范围"
        @change="onDialectChange"
      />

      <t-picker
        :visible="writingPickerVisible"
        :value="[filters.writingType]"
        title="选择写法类型"
        @change="onWritingTypeChange"
        @close="writingPickerVisible = false"
      >
        <t-picker-item :options="writingTypes" />
      </t-picker>

      <t-picker
        :visible="sourcePickerVisible"
        :value="[filters.sourceType]"
        title="选择证据来源"
        @change="onSourceTypeChange"
        @close="sourcePickerVisible = false"
      >
        <t-picker-item :options="sourceTypes" />
      </t-picker>

      <view
        v-if="openSections.includes('advanced')"
        id="entry-search-filters"
        class="filter-stack entry-search__panel"
        aria-label="筛选条件"
      >
        <view
          v-if="activeFilters"
          class="filter-stack__summary"
        >
          <text>已选 {{ activeFilters }} 项条件</text>
          <BaseButton
            size="extra-small"
            variant="ghost"
            text="清空筛选"
            @click="resetAdvancedFilters"
          />
        </view>
        <t-cell
          title="地区范围"
          :note="selectedDialectLabel"
          arrow
          hover
          @click="openDialectPicker(false)"
        />
        <BaseLoading
          v-if="dialectsLoading"
          text="正在读取地区列表…"
        />
        <EmptyState
          v-else-if="dialectsError"
          :title="dialectsError"
          description="仍可先按写法、意思或读音查词；已选的筛选条件会保留。"
          action-text="重新加载地区"
          @action="loadDialects"
        />
        <view
          v-if="filters.dialectId || pendingSiteScope || siteDefaultDialect"
          class="filter-choice"
        >
          <BaseButton
            v-if="filters.dialectId"
            size="small"
            :variant="filters.dialectMatch === 'subtree' ? 'primary' : 'ghost'"
            text="包含下级地区"
            @click="filters.dialectMatch = 'subtree'"
          />
          <BaseButton
            v-if="filters.dialectId"
            size="small"
            :variant="filters.dialectMatch === 'exact' ? 'primary' : 'ghost'"
            text="仅这个范围"
            @click="filters.dialectMatch = 'exact'"
          />
          <BaseButton
            v-if="filters.dialectId || pendingSiteScope"
            size="small"
            variant="ghost"
            text="不限地区"
            @click="clearDialect(false)"
          />
          <BaseButton
            v-if="siteDefaultDialect && !usingSiteDefault"
            size="small"
            variant="ghost"
            text="使用本站默认"
            @click="selectSiteDefaultDialect"
          />
        </view>

        <view class="filter-group">
          <text class="filter-group__label">
            录音状态
          </text>
          <view class="filter-choice">
            <BaseButton
              v-for="item in audioOptions"
              :key="item.label"
              size="small"
              :variant="filters.hasRecording === item.value ? 'primary' : 'ghost'"
              :text="item.label"
              @click="filters.hasRecording = item.value"
            />
          </view>
        </view>

        <BaseButton
          variant="ghost"
          size="small"
          text="更多筛选条件"
          :aria-expanded="showExpertFilters"
          aria-controls="entry-search-expert-filters"
          @click="showExpertFilters = !showExpertFilters"
        />
        <view
          v-if="showExpertFilters"
          id="entry-search-expert-filters"
          class="filter-stack filter-stack__extra"
        >
          <view class="filter-group">
            <text class="filter-group__label">
              整理状态
            </text>
            <view class="filter-choice">
              <BaseButton
                v-for="item in statusOptions"
                :key="item.value"
                size="small"
                :variant="filters.status === item.value ? 'primary' : 'ghost'"
                :text="item.label"
                @click="filters.status = item.value"
              />
            </view>
          </view>

          <t-cell
            title="写法类型"
            :note="writingTypeLabel"
            arrow
            hover
            @click="writingPickerVisible = true"
          />
          <t-cell
            title="证据来源"
            :note="sourceTypeLabel"
            arrow
            hover
            @click="sourcePickerVisible = true"
          />

          <BaseField
            v-model="filters.ipa"
            name="ipa"
            label="IPA"
            placeholder="输入完整或部分 IPA"
          />
          <BaseField
            v-model="filters.romanization"
            name="romanization"
            label="罗马字"
            placeholder="输入真实记录的罗马字"
          />
          <BaseField
            v-model="filters.source"
            name="source"
            label="来源"
            placeholder="方言志、田野记录或贡献说明"
          />
          <BaseField
            v-model="filters.concept"
            name="concept"
            label="词义索引代码"
            placeholder="例如 WALK"
          />
        </view>
        <BaseButton
          block
          text="应用筛选"
          :loading="loading"
          @click="applyAdvancedFilters"
        />
      </view>

      <text
        v-if="searched && !loading && !errorMessage && interpretedTerm"
        class="entry-search__query-note"
        role="status"
      >
        按「{{ interpretedTerm }}」查找词条
      </text>
      <view
        v-if="loading && !entries.length"
        class="entry-search__state"
        data-search-state="loading"
        aria-live="polite"
      >
        <BaseLoading text="正在查找词条…" />
      </view>
      <view
        v-else-if="errorMessage && !entries.length"
        class="entry-search__state"
        data-search-state="error"
        role="alert"
      >
        <EmptyState
          :title="errorMessage"
          :description="errorDescription"
          :action-text="errorActionText"
          @action="handleErrorAction"
        />
      </view>
      <view
        v-else-if="searched && !entries.length && !concepts.length"
        class="entry-search__state"
        data-search-state="empty"
      >
        <BaseButton
          v-if="activeFilters"
          block
          variant="ghost"
          text="清空筛选，重新查找"
          @click="resetAdvancedFilters"
        />
        <EmptyState
          title="没有找到匹配词条"
          description="换一个写法、意思或读音再试；也可以先录下你听到的说法。"
          action-text="录一段，让大家帮忙整理"
          @action="goRecord"
        />
      </view>
      <view
        v-else-if="!searched"
        class="entry-search__prompt"
        data-search-state="initial"
      >
        <view
          v-if="searchSuggestions.length"
          class="entry-search__example"
        >
          <text class="entry-search__prompt-title">
            试着查
          </text>
          <view class="entry-search__suggestions">
            <BaseButton
              v-for="suggestion in searchSuggestions"
              :key="suggestion"
              size="small"
              variant="ghost"
              :text="suggestion"
              @click="searchExample(suggestion)"
            />
          </view>
        </view>
        <view class="entry-search__shortcuts">
          <BaseButton
            block
            variant="light"
            shape="rectangle"
            icon="view-list"
            text="按主题找"
            @click="browseTopics"
          />
          <BaseButton
            block
            variant="light"
            shape="rectangle"
            icon="sound"
            text="按读音找"
            @click="startSoundSearch"
          />
        </view>
      </view>
      <view
        v-else-if="entries.length || keywordShare"
        class="entry-results__summary"
        data-search-state="summary"
        aria-live="polite"
      >
        <text class="entry-results__summary-title">
          {{ resultSummary }}
        </text>
        <BaseButton
          v-if="keywordShare"
          class="entry-results__share"
          size="small"
          variant="ghost"
          :open-type="shareType"
          :text="shareButtonText"
          @click="shareKeyword"
        />
      </view>

      <DailyEntry
        v-if="showDailyEntry"
        :key="`daily-${filters.dialectId}-${filters.dialectMatch}`"
        :dialect-id="filters.dialectId"
        :dialect-scope="filters.dialectMatch"
      />

      <view
        v-if="!searched && !filters.keyword && (history.length || popular.length)"
        class="entry-search__suggestions"
        aria-label="搜索辅助"
      >
        <text v-if="history.length">
          最近查过
        </text>
        <BaseButton
          v-for="term in history"
          :key="term"
          size="small"
          variant="ghost"
          :text="term"
          @click="quickSearch(term)"
        />
        <BaseButton
          v-if="history.length"
          size="small"
          variant="ghost"
          text="清空历史"
          @click="clearHistory"
        />
        <text v-if="popular.length">
          大家在听
        </text>
        <BaseButton
          v-for="entry in popular"
          :key="entry.id"
          size="small"
          variant="ghost"
          :text="entryTitle(entry)"
          @click="goEntryDetail(entry.id)"
        />
      </view>

      <view
        v-if="!loading && directMeaning"
        class="meaning-result"
      >
        <t-cell
          :title="`「${directMeaning.label}」各地怎么说`"
          :description="directMeaning.examples || '比较各地说法，查看分布地图'"
          :bordered="false"
          custom-style="background: transparent; padding: var(--space-3);"
          role="button"
          tabindex="0"
          :aria-label="`查看${directMeaning.label}的各地说法和地图`"
          arrow
          hover
          @click="openMeaning"
          @keydown.enter.space.prevent="openMeaning"
        />
      </view>
      <view
        v-if="entries.length"
        class="entry-results"
        data-search-state="results"
        :aria-busy="loading || loadingMore ? 'true' : 'false'"
      >
        <view
          v-for="group in writingGroups"
          :key="group.key"
          class="entry-result"
          :class="{ 'entry-result--wide': group.wide }"
        >
          <view
            class="entry-result__content"
            role="button"
            tabindex="0"
            :aria-label="`查看${group.entries.length > 1 ? '写法' : '词条'}：${group.label}`"
            :aria-describedby="`result-meaning-${group.entry.id}`"
            @tap="openResult(group)"
            @keydown.enter.prevent="openResult(group)"
            @keydown.space.prevent="openResult(group)"
          >
            <view class="entry-result__preview">
              <ReadingHeadword
                v-if="hasRegionalReading(group.entry)"
                compact
                hide-source
                hide-attribution
                :writing="group.label"
                :entry="group.entry"
                :variant="headwordVariants[group.entry.id]"
                :keep-aligned-row="group.keepAlignedRow"
              />
              <view v-else>
                <view
                  v-if="group.fallbackReading"
                  class="entry-result__reading-label"
                >
                  {{ group.fallbackReading }}
                </view>
                <text class="entry-result__title">
                  {{ group.label }}
                </text>
              </view>
            </view>
            <view
              :id="`result-meaning-${group.entry.id}`"
              class="entry-result__body"
            >
              <text
                v-if="group.gloss"
                class="entry-result__summary"
              >
                {{ group.gloss }}
              </text>
              <text
                v-if="group.location"
                class="entry-result__location"
              >
                {{ group.location }}
              </text>
              <view
                v-if="group.readingMatch"
                class="entry-result__reading"
                data-testid="search-reading-match"
              >
                {{ group.readingMatch }}
              </view>
            </view>
            <text
              class="entry-result__chevron"
              aria-hidden="true"
            >
              ›
            </text>
          </view>
          <SearchResultAudio
            v-if="group.audioEntry"
            :entry-id="group.audioEntry.id"
            :dialect-id="group.audioDialectId"
            :scope-id="appliedFilters?.dialectId"
            :scope-match="appliedFilters?.dialectMatch"
            :label="group.label"
          />
        </view>
        <BaseLoading
          v-if="loadingMore"
          text="继续查找…"
        />
        <BaseButton
          v-else-if="next"
          variant="ghost"
          size="small"
          text="加载更多词条"
          :disabled="loading"
          @click="loadMore"
        />
      </view>

      <view
        v-if="searched && !loading && relatedSayings.length"
        class="entry-search__related"
        data-testid="search-concepts"
      >
        <BaseButton
          v-if="entries.length"
          size="small"
          variant="ghost"
          text="查看相关的各地说法"
          :aria-expanded="showRelatedSayings"
          aria-controls="related-sayings"
          @click="showRelatedSayings = !showRelatedSayings"
        />
        <view
          v-if="showRelatedSayings || !entries.length"
          id="related-sayings"
          class="entry-search__related-list"
          aria-label="相关的各地说法"
        >
          <BaseButton
            v-for="item in relatedSayings"
            :key="item.id || item.code"
            class="entry-search__related-item"
            variant="light"
            shape="rectangle"
            block
            :text="item.label || item.code"
            @click="openConcept(item.id, item.code)"
          >
            <view class="entry-search__related-copy">
              <text>{{ item.label || item.code }}</text>
              <text
                v-if="item.definition"
                class="entry-search__related-note"
              >
                {{ item.definition }}
              </text>
            </view>
          </BaseButton>
        </view>
      </view>
      <view
        v-if="searched && !loading"
        class="entry-search__footer"
      >
        <BaseButton
          variant="ghost"
          size="small"
          text="按主题找"
          @click="browseTopics"
        />
        <BaseButton
          variant="ghost"
          size="small"
          text="按声韵调查字"
          @click="openSoundLookup"
        />
      </view>
    </view>
  </AppShell>
</template>

<script>
import materials from 'station-materials.json';
import { observeSharedOpen } from '@/services/shareObservation';
import { readAppSession } from '@/services/session';
import {
  publicSearchShareParams, readPublicSearchFilters, SOURCE_TYPES, WRITING_TYPES,
} from '@/services/publicSearchFilters';
import TCell from '@tdesign/uniapp/cell/cell.vue';
import TPicker from '@tdesign/uniapp/picker/picker.vue';
import TPickerItem from '@tdesign/uniapp/picker-item/picker-item.vue';
import { rememberSearchView, takeSearchViewport } from '@/services/authOrigin';
import AppShell from '@/components/AppShell.vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseField from '@/components/BaseField.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import DialectSelector from '@/components/DialectSelector.vue';
import DailyEntry from '@/components/DailyEntry.vue';
import {
  buildEntrySearchParams,
  entrySearchMode,
  dialectLabel,
  entryTitle,
  listEntries,
  pageResults,
} from '@/services/entryRecording';
import {
  suggestEntries, popularEntries, searchHistory, rememberSearch, clearSearchHistory,
} from '@/services/entrySearchAssist';
import entryQuestionTerm from '@/services/entrySearchQuestion';
import { listAllDialects } from '@/services/guantou';
import { readSoundLookupSearch } from '@/services/localTools';
import {
  goCollections, goEntryDetail, goHome, goRecord, openPage, pageUrl, ROUTES,
} from '@/services/navigation';
import { hanCharacters, schemeSpelling } from '@/utils/pronunciationAlignment';
import ReadingHeadword from '@/components/lexicon/ReadingHeadword.vue';
import {
  accentRank, preferredReadings, primaryAccent, refreshReadingAccent,
} from '@/utils/readingPreference';
import { currentProductName, loadProductProfile, productProfile } from '@/services/productProfile';
import { openConcept, openLexiconTopics, openWrittenForm } from '@/services/lexicon';
import { isWechatMiniProgram } from '@/services/platform';
import {
  canUseSystemShare, hasShareTarget, sharePage, showWechatShareMenu, WECHAT_SHARE_IMAGE,
} from '@/services/pageShare';
import { findDialectByCode, isHinghwaDialect, readingLocation } from '@/utils/dialectTree';
import { briefBookGloss } from '@/utils/lexiconPresentation';
import { CAPABILITIES, ensureCapability, isCapabilityEnabled } from '@/services/capabilities';
import { PRODUCT_EVENTS, trackProductEvent } from '@/services/productAnalytics';
import SearchResultAudio, { stopSearchResultAudio } from './search/SearchResultAudio.vue';

const SEARCH_MODES = [
  {
    id: 'all', label: '综合搜索', hint: '写法、意思或读音', placeholder: '输入写法、意思或读音',
  },
  {
    id: 'literal', label: '按写法找', hint: '写法', placeholder: '输入词的写法',
  },
  {
    id: 'concept', label: '按意思找', hint: '意思', placeholder: '输入要查的意思',
  },
  {
    id: 'sound', label: '按读音找', hint: '方言拼音或国际音标', placeholder: '输入方言拼音或国际音标',
  },
  {
    id: 'example', label: '按例句找', hint: '例句中的词或短语', placeholder: '输入一句话里的几个字',
  },
];

function shareMode(mode, scope) {
  const value = entrySearchMode(mode);
  if (value === 'sound' && scope === 'cross_accent') return { mode: value, sound_scope: scope };
  return value === 'all' ? {} : { mode: value };
}

const SWITCH_FILTERS = {
  writingType: 'writing_type',
  sourceType: 'source_type',
  status: 'status',
  ipa: 'ipa',
  romanization: 'romanization',
  source: 'source',
  concept: 'concept',
};

function defaultFilters() {
  return {
    keyword: '',
    soundScope: '',
    dialectId: '',
    dialectMatch: 'subtree',
    writingType: '',
    sourceType: '',
    status: '',
    ipa: '',
    romanization: '',
    source: '',
    concept: '',
    hasRecording: '',
  };
}

function resultBucket(count) {
  if (count <= 0) return '0';
  if (count <= 5) return '1-5';
  if (count <= 20) return '6-20';
  return '21+';
}

function localAccent(dialect) {
  const code = dialect?.qualified_code || '';
  return /^闽\.莆仙\.[^.]+\.[^.]+/u.test(code) && !/未分类|文读/u.test(code);
}

function activeFilterCount(filters) {
  const advancedKeys = [
    'dialectId',
    'writingType',
    'sourceType',
    'status',
    'ipa',
    'romanization',
    'source',
    'concept',
    'hasRecording',
  ];
  return advancedKeys.filter((key) => (
    filters[key] !== '' && filters[key] !== null && filters[key] !== undefined
  )).length;
}

export default {
  components: {
    AppShell,
    ReadingHeadword,
    BaseButton,
    BaseField,
    BaseLoading,
    EmptyState,
    DialectSelector,
    DailyEntry,
    TCell,
    TPicker,
    TPickerItem,
    SearchResultAudio,
  },
  data() {
    return {
      filters: defaultFilters(),
      appliedFilters: null,
      requestedFilters: null,
      openSections: [],
      showExpertFilters: false,
      entries: [],
      concepts: [],
      searchMode: 'all',
      searchModes: SEARCH_MODES,
      focusSearch: false,
      showRelatedSayings: false,
      total: 0,
      page: 1,
      next: null,
      searched: false,
      loading: false,
      loadingMore: false,
      errorMessage: '',
      searchUnavailable: false,
      searchRequestId: 0,
      dialects: [],
      dialectsLoading: false,
      siteScopeReady: null,
      browseScopeReady: false,
      dialectTouched: false,
      pendingSiteScope: null,
      dialectsError: '',
      dialectPickerVisible: false,
      quickDialectPicker: true,
      writingPickerVisible: false,
      sourcePickerVisible: false,
      writingTypes: WRITING_TYPES,
      sourceTypes: SOURCE_TYPES,
      searchSuggestions: materials.searchSuggestions || [],
      history: [],
      popular: [],
      suggestions: [],
      suggestTimer: null,
      suggestSequence: 0,
      submittedKeyword: '',
      searchScrollTop: 0,
      restoreScrollTop: 0,
      audioOptions: [
        { label: '不限', value: '' },
        { label: '有录音', value: true },
        { label: '待补音', value: false },
      ],
      statusOptions: [
        { label: '不限', value: '' },
        { label: '初稿', value: 'draft' },
        { label: '已整理', value: 'reviewed' },
        { label: '有分歧', value: 'disputed' },
      ],
    };
  },
  computed: {
    writingGroups() {
      const groups = new Map();
      const seen = new Set();
      this.entries.forEach((entry) => {
        const id = String(entry.id);
        if (seen.has(id)) return;
        seen.add(id);
        const writing = String(entry.display_writing || '').trim();
        const key = writing && entry.in_writing_index === true
          ? `writing:${writing}` : `entry:${entry.id}`;
        const rank = this.previewRank(entry);
        if (!groups.has(key)) {
          groups.set(key, {
            key, label: entryTitle(entry), entry, entries: [], rank,
          });
        }
        const group = groups.get(key);
        group.entries.push(entry);
        if (rank > group.rank) {
          group.entry = entry;
          group.rank = rank;
        }
      });
      return [...groups.values()].map((group) => {
        const { entry } = group;
        const gloss = briefBookGloss(entry.summary, entry.book_sources)
          || entry.concepts?.[0]?.label;
        const { length } = Array.from(group.label);
        const leadReading = this.headwordVariants[entry.id];
        const location = readingLocation(leadReading?.dialect || entry.usage_dialect);
        const audioEntry = entry.recording_count > 0 ? entry : group.entries.find((item) => (
          item.recording_count > 0
        ));
        const audioDialect = audioEntry && (this.headwordVariants[audioEntry.id]?.dialect
          || audioEntry.usage_dialect);
        const audioDialectId = audioDialect && this.isDialectInSearchScope(audioDialect)
          ? audioDialect.id : '';
        const match = this.readingMatches[entry.id];
        const readingMatch = match && [
          match.reason === '跨口音匹配' && match.reason,
          match.location,
          match.spelling,
        ].filter(Boolean).join(' · ');
        return {
          ...group,
          gloss: gloss === group.label ? '' : gloss,
          wide: length >= 3,
          keepAlignedRow: length >= 3 && length <= 4,
          location,
          audioEntry,
          audioDialectId,
          readingMatch,
          fallbackReading: leadReading?.base_romanization
            || leadReading?.surface_romanization || leadReading?.ipa,
        };
      });
    },
    resultSummary() {
      const count = this.writingGroups.length;
      if (!count) return '各地说法';
      return this.next ? `已显示 ${count} 个结果` : `找到 ${count} 个结果`;
    },
    directMeaning() {
      const term = this.appliedFilters?.keyword?.trim();
      if (!term || !['all', 'concept'].includes(this.appliedFilters?.searchMode)) return null;
      const match = this.concepts.find((item) => item.label === term)
        || this.concepts.find((item) => item.aliases?.includes(term));
      if (!match || !match.id || !match.label) return null;
      const forms = this.writingGroups.filter((group) => group.entries.some((entry) => (
        entry.concepts?.some((item) => item.id === match.id)
      ))).map((group) => group.label);
      const examples = [...new Set(forms)].slice(0, 4).join('、');
      return { ...match, examples: examples.length <= 26 ? examples : '' };
    },
    relatedSayings() {
      const related = new Map();
      const concepts = this.entries.flatMap((entry) => entry.concepts || []);
      [...this.concepts, ...concepts].forEach((item) => {
        const key = item.id || item.code;
        if (key && key !== this.directMeaning?.id && !related.has(key)) related.set(key, item);
      });
      return [...related.values()];
    },
    headwordVariants() {
      return Object.fromEntries(this.entries.map((entry) => {
        const variants = this.resultVariants(entry);
        const first = variants[0];
        if (this.useReadingAccent(entry)) {
          const local = variants.find((row) => accentRank(row?.dialect, this.readingAccent));
          return [entry.id, local || first];
        }
        const useLocal = this.showOfficialTopics && !entry.reading_match
          && !localAccent(first?.dialect) && this.appliedFilters?.dialectMatch !== 'exact';
        const local = useLocal && variants.find((variant) => localAccent(variant?.dialect)
          && schemeSpelling(variant.plan_romanization).complete);
        return [entry.id, local || first];
      }));
    },
    readingMatches() {
      return Object.fromEntries(this.entries.filter((entry) => entry.reading_match).map((entry) => (
        [entry.id, this.readingMatchPresentation(entry, this.headwordVariants[entry.id])]
      )));
    },
    submittedMode() {
      const { searchMode, soundScope } = this.appliedFilters || {};
      return shareMode(searchMode || this.searchMode, soundScope);
    },
    activeSearchMode() {
      return SEARCH_MODES.find((mode) => mode.id === this.searchMode) || SEARCH_MODES[0];
    },
    searchModeChip() {
      const soundScope = this.filters.soundScope === 'cross_accent' ? ' · 只看跨口音' : '';
      return `${this.activeSearchMode.label}${soundScope} ×`;
    },
    showDailyEntry() {
      return this.browseScopeReady && !this.pendingSiteScope && !this.searched
        && !this.filters.keyword && isCapabilityEnabled(CAPABILITIES.ENTRY_SEARCH);
    },
    interpretedTerm() {
      const term = this.appliedFilters?.keyword;
      return term !== this.submittedKeyword ? term : '';
    },
    shareType() { return isWechatMiniProgram() ? 'share' : ''; },
    canSystemShare: canUseSystemShare,
    keywordShare() {
      const params = publicSearchShareParams(this.submittedKeyword, this.appliedFilters);
      const filtered = Boolean(params.filters);
      const hasResults = this.entries.length || this.concepts.length;
      if (!hasShareTarget() || this.loading || this.errorMessage || !hasResults
        || (!this.submittedKeyword && !filtered)) return null;
      const characters = Array.from(this.submittedKeyword);
      const keyword = characters.length > 24
        ? `${characters.slice(0, 23).join('')}…` : this.submittedKeyword;
      const mode = this.submittedMode;
      const path = pageUrl(ROUTES.search, { ...params, ...mode });
      const query = pageUrl('', {
        ...mode, sharedKeyword: params.key, filters: params.filters,
      }).slice(1);
      return {
        title: `查词｜${keyword || '筛选结果'} · ${currentProductName()}`, path, query, filtered,
      };
    },
    shareButtonText() {
      const action = this.shareType || this.canSystemShare ? '分享' : '复制';
      const subject = this.keywordShare?.filtered ? '查词结果' : '关键词';
      return `${action}${subject}${action === '复制' ? '链接' : ''}`;
    },
    productSwitchParams() {
      const { filters } = this;
      const pending = !this.dialectTouched && !filters.dialectId ? this.pendingSiteScope : null;
      const pendingMatch = pending?.exact ? 'exact' : '';
      const dialect = this.dialects.find((item) => String(item.id) === String(filters.dialectId));
      return {
        keywords: filters.keyword,
        ...shareMode(this.searchMode, filters.soundScope),
        dialect: dialect?.qualified_code || pending?.code || (filters.dialectId ? '' : 'all'),
        dialect_id: dialect ? '' : filters.dialectId,
        dialect_scope: filters.dialectId ? filters.dialectMatch : pendingMatch,
        ...Object.fromEntries(Object.entries(SWITCH_FILTERS).map(([field, key]) => (
          [key, filters[field]]
        ))),
        has_recording: typeof filters.hasRecording === 'boolean' ? filters.hasRecording : '',
      };
    },
    primaryDialect() {
      return readAppSession().user?.primary_dialect || null;
    },
    readingAccent: primaryAccent,
    readingAccentLabel() {
      return isHinghwaDialect(this.readingAccent) ? readingLocation(this.readingAccent) : '';
    },
    canChooseAccent() {
      return this.showOfficialTopics || this.dialects.some(isHinghwaDialect)
        || Boolean(this.readingAccentLabel);
    },
    dialectOwnerScope() {
      return readAppSession().id || 'guest';
    },
    siteDefaultDialect() {
      const code = productProfile.default_dialect;
      return code && code !== 'all' ? findDialectByCode(this.dialects, code) : null;
    },
    usingSiteDefault() {
      return Boolean(this.siteDefaultDialect
        && String(this.siteDefaultDialect.id) === String(this.filters.dialectId)
        && this.filters.dialectMatch === 'subtree');
    },
    selectedDialectLabel() {
      const dialect = this.dialects.find(
        (item) => String(item.id) === String(this.filters.dialectId),
      );
      if (dialect) return this.entryLocation(dialect);
      if (this.pendingSiteScope) return this.dialectsLoading ? '正在读取地区' : '指定地区待确认';
      return this.filters.dialectId ? '已指定地区' : '不限地区';
    },
    quickDialectLabel() {
      return this.usingSiteDefault ? `搜索范围：${this.selectedDialectLabel}` : this.selectedDialectLabel;
    },
    showOfficialTopics() { return productProfile.key === 'pxm'; },
    writingTypeLabel() {
      return WRITING_TYPES.find((item) => item.value === this.filters.writingType)?.label || '不限';
    },
    sourceTypeLabel() {
      return SOURCE_TYPES.find((item) => item.value === this.filters.sourceType)?.label || '不限';
    },
    activeFilters() {
      return activeFilterCount(this.filters);
    },
    appliedFilterLabels() {
      const filters = this.appliedFilters || this.filters;
      const dialect = this.dialects.find((item) => String(item.id) === String(filters.dialectId));
      const isStationDefault = dialect && String(dialect.id) === String(this.siteDefaultDialect?.id)
        && filters.dialectMatch === 'subtree';
      const location = dialect ? this.entryLocation(dialect) : '指定地区';
      const scope = filters.dialectMatch === 'exact' ? `仅${location}` : location;
      const audio = this.audioOptions.find(({ value }) => (
        value !== '' && value === filters.hasRecording
      ));
      const writing = WRITING_TYPES.find(({ value }) => value && value === filters.writingType);
      const source = SOURCE_TYPES.find(({ value }) => value && value === filters.sourceType);
      return [
        filters.dialectId && !isStationDefault && scope,
        audio?.label,
        this.statusOptions.find(({ value }) => value && value === filters.status)?.label,
        writing?.label,
        source?.label,
        filters.ipa && `IPA ${filters.ipa}`,
        filters.romanization && `罗马字 ${filters.romanization}`,
        filters.source && `来源 ${filters.source}`,
        filters.concept && `词义索引 ${filters.concept}`,
      ].filter(Boolean);
    },
    advancedHeader() {
      const count = this.appliedFilterLabels.length;
      return count ? `筛选（${count}）` : '筛选';
    },
    errorActionText() {
      return this.searchUnavailable ? '返回听乡音' : '重新查询';
    },
    errorDescription() {
      return this.searchUnavailable
        ? '听乡音和个人资料仍可正常使用。'
        : '检查网络后再试，已经输入的关键词和筛选条件都会保留。';
    },
  },
  watch: {
    dialectOwnerScope() {
      clearTimeout(this.suggestTimer);
      this.suggestSequence += 1;
      this.suggestions = [];
      this.entries = [];
      this.concepts = [];
      this.next = null;
      if (this.requestedFilters) this.search({ filters: this.requestedFilters });
    },
    async siteScopeReady(ready) {
      await ready;
      this.browseScopeReady = true;
    },
    'filters.keyword': function suggestKeyword(value) {
      clearTimeout(this.suggestTimer);
      this.suggestSequence += 1;
      const sequence = this.suggestSequence;
      this.suggestions = [];
      if (!['all', 'literal'].includes(this.searchMode)
        || !String(value || '').trim() || String(value).trim() === this.submittedKeyword) return;
      this.suggestTimer = setTimeout(async () => {
        try {
          const items = await suggestEntries(entryQuestionTerm(value, this.dialects));
          if (sequence === this.suggestSequence) this.suggestions = pageResults(items);
        } catch (error) {
          if (sequence === this.suggestSequence) this.suggestions = [];
        }
      }, 250);
    },
  },
  onShow() {
    this.history = searchHistory();
    refreshReadingAccent();
  },
  onHide: stopSearchResultAudio,
  onUnload() {
    stopSearchResultAudio();
    clearTimeout(this.suggestTimer);
    this.suggestSequence += 1;
  },
  async onLoad(routeOptions = {}) {
    const viewport = takeSearchViewport();
    const options = { ...routeOptions, ...readSoundLookupSearch(routeOptions.sound_lookup) };
    // #ifdef MP-WEIXIN
    if (isWechatMiniProgram()) showWechatShareMenu();
    // #endif
    this.history = searchHistory();
    this.searchMode = entrySearchMode(options.mode);
    this.filters.soundScope = this.searchMode === 'sound' && options.sound_scope === 'cross_accent'
      ? 'cross_accent' : '';
    this.filters.keyword = options.keywords || options.key || '';
    // #ifdef MP-WEIXIN
    if (typeof options.sharedKeyword === 'string') {
      try {
        this.filters.keyword = decodeURIComponent(options.sharedKeyword);
      } catch (error) {
        this.filters.keyword = '';
      }
    }
    // #endif
    const sharedFilters = readPublicSearchFilters(options.filters);
    Object.assign(this.filters, sharedFilters);
    const filtered = Object.keys(sharedFilters).length > 0;
    this.siteScopeReady = this.initializeSiteScope(options, filtered);
    if (!this.filters.keyword && !filtered) {
      const switchKeys = ['dialect', 'dialect_id', 'has_recording', ...Object.values(SWITCH_FILTERS)];
      if (!switchKeys.some((key) => options[key])) {
        // The popular section is only visible before a search. Deep links
        // should not have to compete with it for the first response.
        popularEntries()
          .then((items) => { this.popular = pageResults(items); })
          .catch(() => { this.popular = []; });
        return;
      }
      await this.siteScopeReady;
      if (!activeFilterCount(this.filters) && !this.pendingSiteScope) return;
    }
    await this.search();
    if (viewport) {
      const requestId = this.searchRequestId;
      while (this.next && this.page < viewport.pageCount && requestId === this.searchRequestId) {
        const previous = this.page;
        // Pages use the cursor returned by the preceding request.
        // eslint-disable-next-line no-await-in-loop
        await this.loadMore();
        if (this.page === previous) break;
      }
      if (requestId === this.searchRequestId) {
        await this.$nextTick();
        this.restoreScrollTop = viewport.scrollTop;
      }
    }
  },
  // #ifdef MP-WEIXIN
  onShareAppMessage() {
    const { title = `查找词条｜${currentProductName()}`, query } = this.keywordShare || {};
    const path = query ? `${ROUTES.search}?${query}` : ROUTES.search;
    return { title, path, imageUrl: WECHAT_SHARE_IMAGE };
  },
  onShareTimeline() {
    const { title = `查找词条｜${currentProductName()}`, query = 'sharedKeyword=' } = this.keywordShare || {};
    return { title, query, imageUrl: WECHAT_SHARE_IMAGE };
  },
  // #endif
  methods: {
    openAccentSettings() {
      this.rememberResultPosition();
      const code = this.readingAccentLabel ? this.readingAccent.qualified_code : undefined;
      openPage(ROUTES.accents, { left: code });
    },
    useReadingAccent(entry) {
      if (!isHinghwaDialect(this.readingAccent) || entry.reading_match
        || this.appliedFilters?.dialectMatch === 'exact') return false;
      return this.showOfficialTopics || isHinghwaDialect(entry.usage_dialect)
        || entry.pronunciation_variants?.some(({ dialect }) => isHinghwaDialect(dialect));
    },
    suggestionLabel(entry) {
      const label = entryTitle(entry);
      const gloss = briefBookGloss(entry.summary, entry.book_sources);
      return gloss && gloss !== label ? `${label} · ${gloss}` : label;
    },
    hasRegionalReading(entry) {
      return this.showOfficialTopics
        || entry.pronunciation_variants?.some((row) => row.plan_version);
    },
    toggleSoundScope() {
      this.filters.soundScope = this.filters.soundScope ? '' : 'cross_accent';
      if (this.filters.keyword.trim()) return this.search();
      return undefined;
    },
    toggleSection(section) {
      this.openSections = this.openSections.includes(section) ? [] : [section];
    },
    previewRank(entry) {
      if (entry.reading_match?.variant_id) return 100;
      const variant = this.headwordVariants[entry.id];
      const preference = accentRank(variant?.dialect, this.readingAccent);
      if (!this.showOfficialTopics) return preference;
      const dialect = variant?.dialect || entry.usage_dialect;
      const gloss = briefBookGloss(entry.summary, entry.book_sources);
      const primary = this.primaryDialect?.id && this.primaryDialect.id === dialect?.id;
      const literary = variant?.reading_type === 'literary' || variant?.reading_label === '文读'
        || (entry.book_sources?.length && entry.book_sources.every((source) => source.reading_type === 'literary'));
      return 8 * preference + 4 * Number(localAccent(dialect)) + 4 * Number(Boolean(gloss))
        + 2 * Number(Boolean(primary)) + Number(schemeSpelling(variant?.plan_romanization).complete)
        - 2 * Number(Boolean(literary));
    },
    openResult(group) {
      const { entry } = group;
      if (group.entries.length === 1) return this.goEntryDetail(entry.id, entry);
      this.rememberResultPosition();
      return openWrittenForm(group.label, {
        entry: entry.id,
        reading: entry.reading_match?.variant_id || (this.appliedFilters?.dialectMatch === 'exact'
          ? this.headwordVariants[entry.id]?.id : undefined),
      });
    },
    isDialectInSearchScope(dialect) {
      const { dialectId, dialectMatch } = this.appliedFilters || {};
      if (!dialectId || String(dialect?.id) === String(dialectId)) return true;
      const code = this.dialects.find(({ id }) => String(id) === String(dialectId))?.qualified_code;
      return dialectMatch !== 'exact' && code && dialect?.qualified_code?.startsWith(`${code}.`);
    },
    resultVariants(entry) {
      const scope = this.appliedFilters?.dialectId;
      const variants = preferredReadings(entry, 0, scope, this.readingAccent);
      if (!variants.length) return [null];
      return variants.filter(({ dialect }, index) => (
        index === 0 || this.isDialectInSearchScope(dialect)
      ));
    },
    readingMatchLabel(match) {
      if (match.kind === 'original' && match.plan_version) return '原书检索命中';
      return {
        plan: '方案匹配',
        untoned: '无调匹配',
        cross_accent: '跨口音匹配',
      }[match.kind] || '';
    },
    readingSpelling(match) {
      if (productProfile.key === 'pxm' || match.plan_version) {
        const plan = schemeSpelling(match.plan_romanization);
        return plan.complete ? `乡音社本调拼音 ${plan.text}` : '方案拼音待核';
      }
      return Array.from(new Set([
        match.base_romanization, match.surface_romanization,
      ].filter(Boolean))).join(' · ');
    },
    readingMatchPresentation(entry, variant) {
      const match = entry.reading_match;
      const matchedVariant = (entry.pronunciation_variants || []).find((row) => (
        match.variant_id && String(row.id) === String(match.variant_id)
      ));
      const dialect = matchedVariant?.dialect || this.dialects.find((row) => (
        match.dialect_id && String(row.id) === String(match.dialect_id)
      )) || { name: match.dialect_name };
      const headerDialect = variant?.dialect || entry.usage_dialect;
      const location = readingLocation(dialect);
      const sameDialectId = match.dialect_id
        && String(match.dialect_id) === String(headerDialect?.id);
      const sameLocation = sameDialectId
        || (location && location === readingLocation(headerDialect));
      const sameVariant = variant?.id && String(variant.id) === String(match.variant_id);
      const headerPlan = schemeSpelling(variant?.plan_romanization);
      const matchPlan = schemeSpelling(match.plan_romanization);
      const usesScheme = productProfile.key === 'pxm' || Boolean(match.plan_version);
      const hanCount = hanCharacters(entryTitle(entry)).length;
      const aligned = !hanCount || headerPlan.text.split(' ').length === hanCount;
      const sameSpelling = usesScheme && (sameVariant || sameLocation) && headerPlan.text
        && aligned && headerPlan.text === matchPlan.text && matchPlan.complete;
      return {
        reason: this.readingMatchLabel(match),
        location: sameLocation ? '' : location,
        spelling: sameSpelling || (sameVariant && usesScheme && !matchPlan.complete)
          ? '' : this.readingSpelling(match),
        ipa: match.ipa || '',
      };
    },
    openConcept,
    openMeaning() {
      if (!this.directMeaning) return;
      this.rememberResultPosition();
      this.openConcept(this.directMeaning.id, this.directMeaning.code);
    },
    browseTopics() { openLexiconTopics(); },
    startSoundSearch() {
      this.selectMode('sound');
      this.focusSearch = true;
    },
    selectMode(mode, { submit = true } = {}) {
      if (this.searchMode === mode) return undefined;
      this.filters.soundScope = '';
      this.searchMode = mode;
      this.suggestions = [];
      this.suggestSequence += 1;
      clearTimeout(this.suggestTimer);
      const scoped = this.activeFilters > Number(this.usingSiteDefault);
      if (submit && (this.searched || this.filters.keyword.trim() || scoped)) return this.search();
      return undefined;
    },
    browseConcepts() {
      openPage(ROUTES.concepts, { q: this.filters.keyword.trim() });
    },
    async initializeSiteScope(options, filtered = false) {
      const explicitDialect = typeof options.dialect === 'string';
      const sharedSearch = filtered
        || typeof options.sharedKeyword === 'string' || typeof options.key === 'string';
      Object.entries(SWITCH_FILTERS).forEach(([field, key]) => {
        if (typeof options[key] === 'string') this.filters[field] = options[key];
      });
      if (options.has_recording === 'true' || options.has_recording === 'false') {
        this.filters.hasRecording = options.has_recording === 'true';
      }
      const catalog = this.loadDialects();
      if (!explicitDialect && /^[1-9]\d*$/.test(options.dialect_id || '')) {
        this.filters.dialectId = options.dialect_id;
        this.filters.dialectMatch = options.dialect_scope === 'exact' ? 'exact' : 'subtree';
        return;
      }
      if (sharedSearch && !explicitDialect) return;
      let code = options.dialect;
      if (!explicitDialect) {
        // A region build fixes this default at compile time. Only the
        // shared client can receive its first search scope at runtime.
        const station = import.meta.env.VITE_BOX_STATION
          ? productProfile : await loadProductProfile();
        code = station.default_dialect;
      }
      if (!code || code === 'all') return;
      this.pendingSiteScope = { code, exact: options.dialect_scope === 'exact' };
      await catalog;
      this.resolveSiteScope();
    },
    resolveSiteScope() {
      if (!this.pendingSiteScope) return;
      if (this.filters.dialectId || this.dialectTouched) {
        this.pendingSiteScope = null;
        return;
      }
      const { code, exact } = this.pendingSiteScope;
      const dialect = findDialectByCode(this.dialects, code);
      if (!dialect) return;
      this.filters.dialectId = dialect.id;
      this.filters.dialectMatch = exact ? 'exact' : 'subtree';
      this.pendingSiteScope = null;
    },
    async loadDialects() {
      if (this.dialectsLoading) return;
      this.dialectsLoading = true;
      this.dialectsError = '';
      try {
        const dialects = await listAllDialects();
        if (dialects.length) this.dialects = dialects;
        else this.dialectsError = '暂时没有可选地区';
      } catch (error) {
        this.dialectsError = '地区列表暂时无法读取';
      } finally {
        this.dialectsLoading = false;
      }
    },
    goCollections,
    openSoundLookup() {
      const { dialect } = this.productSwitchParams;
      openPage(ROUTES.localTools, { tool: 'sounds', dialect: dialect === 'all' ? '' : dialect });
    },
    shareKeyword() {
      // #ifdef H5 || APP-PLUS
      return sharePage(this.keywordShare, this.keywordShare?.filtered ? '查词结果链接已复制' : '关键词链接已复制');
      // #endif
    },
    clearHistory() { clearSearchHistory(); this.history = []; },
    entryLocation(dialect) { return readingLocation(dialect) || dialectLabel(dialect); },
    entryTitle,
    rememberResultPosition() {
      const keyword = this.submittedKeyword || this.filters.keyword;
      const params = publicSearchShareParams(keyword, this.appliedFilters);
      rememberSearchView(
        { ...params, ...this.submittedMode },
        this.searchScrollTop,
        this.page,
      );
    },
    goEntryDetail(id, entry) {
      this.rememberResultPosition();
      const reading = entry?.reading_match?.variant_id || (entry && this.headwordVariants[id]?.id);
      if (reading && (entry.reading_match || this.appliedFilters?.dialectId)) {
        openPage(ROUTES.entryDetail, { id, reading });
      } else goEntryDetail(id);
    },
    goRecord,
    requestParams(page, filters = this.filters) {
      const mode = entrySearchMode(filters.searchMode || this.searchMode);
      return {
        ...buildEntrySearchParams({
          ...filters,
          searchMode: mode,
          includeConcepts: Boolean(filters.keyword) && ['all', 'concept'].includes(mode),
          page,
          pageSize: 20,
        }),
        include_writing_index: 1,
      };
    },
    searchExample(keyword) {
      this.selectMode('all', { submit: false });
      this.quickSearch(keyword);
    },
    quickSearch(keyword) {
      this.filters.keyword = keyword;
      this.search();
    },
    resetAdvancedFilters() {
      this.dialectTouched = true;
      const { keyword } = this.filters;
      this.filters = { ...defaultFilters(), keyword };
      this.search();
    },
    applyAdvancedFilters() {
      this.openSections = [];
      return this.search();
    },
    async handleErrorAction() {
      if (this.searchUnavailable) {
        goHome(true);
        return;
      }
      if (this.pendingSiteScope) {
        if (this.dialectsLoading) return;
        const requestId = this.searchRequestId;
        await this.loadDialects();
        if (this.searchRequestId !== requestId) return;
      }
      await this.search({ filters: this.requestedFilters });
    },
    async search(options) {
      const requestId = this.searchRequestId + 1;
      this.searchRequestId = requestId;
      stopSearchResultAudio();
      this.showRelatedSayings = false;
      const prior = this.requestedFilters || this.filters;
      const request = options?.regionOnly ? {
        ...prior,
        dialectId: this.filters.dialectId,
        dialectMatch: this.filters.dialectId ? prior.dialectMatch : 'subtree',
      } : { ...(options?.filters || this.filters) };
      request.searchMode = entrySearchMode(request.searchMode || this.searchMode);
      this.requestedFilters = request;
      if (this.siteScopeReady) await this.siteScopeReady;
      if (requestId !== this.searchRequestId) return;
      this.resolveSiteScope();
      if (this.pendingSiteScope) {
        this.searched = true;
        this.searchUnavailable = false;
        this.loading = false;
        this.loadingMore = false;
        this.entries = [];
        this.concepts = [];
        this.total = 0;
        this.next = null;
        this.errorMessage = '指定的地区暂时无法读取，请重试或手动选择地区';
        return;
      }
      // Route defaults can arrive with the catalogue after the initial search starts.
      if (!this.dialectTouched && !request.dialectId) {
        request.dialectId = this.filters.dialectId;
        request.dialectMatch = this.filters.dialectMatch;
      }
      this.loadingMore = false;
      this.submittedKeyword = String(request.keyword || '').trim();
      const filters = {
        ...request,
        keyword: ['all', 'concept'].includes(request.searchMode)
          ? entryQuestionTerm(this.submittedKeyword, this.dialects)
          : this.submittedKeyword,
      };
      rememberSearch(this.submittedKeyword);
      this.history = searchHistory();
      this.suggestions = [];
      clearTimeout(this.suggestTimer);
      this.suggestSequence += 1;
      if (!ensureCapability(CAPABILITIES.ENTRY_SEARCH, 'search')) {
        this.searched = true;
        this.entries = [];
        this.concepts = [];
        this.total = 0;
        this.next = null;
        this.loading = false;
        this.searchUnavailable = true;
        this.errorMessage = '词条查询正在维护，请稍后再试';
        return;
      }
      this.searchUnavailable = false;
      this.loading = true;
      this.errorMessage = '';
      this.searched = true;
      try {
        const response = await listEntries(this.requestParams(1, filters));
        if (requestId !== this.searchRequestId) return;
        this.entries = pageResults(response);
        this.concepts = response?.concepts || [];
        this.total = Number(response?.count ?? this.entries.length);
        this.next = response?.next || null;
        this.page = 1;
        this.appliedFilters = filters;
        observeSharedOpen(
          pageUrl(ROUTES.search, {
            ...publicSearchShareParams(this.submittedKeyword, filters),
            ...shareMode(filters.searchMode, filters.soundScope),
          }),
        );
        trackProductEvent(PRODUCT_EVENTS.ENTRY_SEARCH, {
          surface: 'search',
          result: this.total ? 'success' : 'empty',
          metadata: {
            result_bucket: resultBucket(this.total),
            filter_count: activeFilterCount(filters),
          },
        });
      } catch (error) {
        if (requestId !== this.searchRequestId) return;
        this.entries = [];
        this.concepts = [];
        this.total = 0;
        this.next = null;
        this.errorMessage = '词条查询失败，请稍后重试';
        trackProductEvent(PRODUCT_EVENTS.ENTRY_SEARCH, {
          surface: 'search',
          result: 'error',
          metadata: {
            result_bucket: '0',
            filter_count: activeFilterCount(filters),
          },
        });
      } finally {
        if (requestId === this.searchRequestId) this.loading = false;
      }
    },
    async loadMore() {
      if (!this.next || this.loading || this.loadingMore || !this.appliedFilters) return;
      const requestId = this.searchRequestId;
      this.loadingMore = true;
      try {
        const page = this.page + 1;
        const response = await listEntries(this.requestParams(page, this.appliedFilters));
        if (requestId !== this.searchRequestId) return;
        this.entries = [...this.entries, ...pageResults(response)];
        this.next = response?.next || null;
        this.page = page;
      } catch (error) {
        if (requestId === this.searchRequestId) {
          uni.showToast({ title: '暂时无法继续加载', icon: 'none' });
        }
      } finally {
        if (requestId === this.searchRequestId) this.loadingMore = false;
      }
    },
    openDialectPicker(quick) {
      this.quickDialectPicker = quick;
      this.dialectPickerVisible = true;
    },
    onDialectChange(context = {}) {
      this.dialectTouched = true;
      const value = context.value || '';
      this.filters.dialectId = value;
      if (this.quickDialectPicker) this.refreshRegion(value);
    },
    clearDialect(quick = true) {
      this.dialectTouched = true;
      this.filters.dialectId = '';
      this.filters.dialectMatch = 'subtree';
      if (quick) this.refreshRegion('');
    },
    selectSiteDefaultDialect() {
      if (!this.siteDefaultDialect) return;
      this.dialectTouched = true;
      this.filters.dialectId = this.siteDefaultDialect.id;
      this.filters.dialectMatch = 'subtree';
    },
    refreshRegion(value) {
      if (!this.requestedFilters && !this.searched) return;
      const latest = this.requestedFilters || this.appliedFilters;
      if (this.errorMessage || String(latest?.dialectId ?? '') !== String(value)) {
        this.search({ regionOnly: true });
      }
    },
    onWritingTypeChange(context = {}) {
      this.filters.writingType = context.value?.[0] || '';
      this.writingPickerVisible = false;
    },
    onSourceTypeChange(context = {}) {
      this.filters.sourceType = context.value?.[0] || '';
      this.sourcePickerVisible = false;
    },
    openCharacterReadings() {
      openPage(ROUTES.characterReadings, { text: this.filters.keyword });
    },
  },
};
</script>

<style scoped>
.entry-search {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  max-width: 54rem;
  min-width: 0;
  margin-inline: auto;
  gap: var(--space-3);
  overflow-wrap: anywhere;
}

.entry-search__controls,
.entry-search__tool-group {
  display: grid;
  min-width: 0;
  gap: var(--space-2);
}

.entry-search__bar {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: var(--space-2);
}

.entry-search__bar :deep(.base-field-item) {
  padding-block: 0;
}

.entry-search__toolbar,
.entry-search__active,
.entry-search__example,
.entry-search__suggestions,
.entry-search__footer,
.filter-stack__summary,
.filter-choice {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-1);
}

.entry-search__active,
.entry-search__query-note,
.entry-search__tool-label,
.filter-stack__summary,
.filter-group__label {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}

.entry-search__panel,
.entry-search__prompt,
.entry-search__state,
.entry-results {
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
}

.entry-search__panel,
.entry-search__prompt {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-3);
}

.entry-search__prompt-title {
  margin-inline-end: var(--space-1);
  font-weight: 650;
}

.entry-search__shortcuts {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--space-2);
}

.entry-search__shortcuts :deep(.base-button) {
  color: var(--text-color);
  background: var(--accent-subtle-color);
  border-radius: var(--radius-md);
  min-height: 48px;
}

.entry-search :deep(.base-button) {
  max-width: 100%;
  min-width: 0;
  min-height: 40px;
  height: auto;
  margin-inline: 0;
  box-sizing: border-box;
  white-space: normal;
}

.entry-search :deep(.t-button__content),
.entry-search :deep(.t-cell__note) {
  min-width: 0;
  overflow-wrap: anywhere;
  white-space: normal;
}

.entry-search__bar :deep(.base-button) {
  min-height: 44px;
}

.entry-search__state :deep(.empty-state) {
  padding: var(--space-4) var(--space-2);
}

.meaning-result {
  overflow: hidden;
  background: var(--accent-subtle-color);
  border-radius: var(--radius-md);
}

.entry-results__summary {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
}

.entry-results__summary-title {
  font-size: var(--font-size-sm);
  font-weight: 650;
}

.filter-stack,
.filter-group,
.entry-results,
.entry-search__related,
.entry-search__related-list {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  min-width: 0;
}

.filter-group,
.filter-stack__extra,
.entry-search__related {
  justify-items: start;
  gap: var(--space-2);
}

.entry-search__related-list {
  width: 100%;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-color);
}

.entry-search__related-item {
  padding-inline: var(--space-3);
  color: var(--text-color);
  background: transparent;
}

.entry-search__related-item :deep(.t-button__content) {
  width: 100%;
}

.entry-search__related-copy {
  display: grid;
  gap: var(--space-1);
  padding-block: var(--space-1);
  text-align: start;
}

.entry-search__related-note {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}

@media (min-width: 768px) {
  .filter-stack {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }

  .filter-stack > :not(.base-field),
  .filter-stack__extra > :not(.base-field) {
    grid-column: 1 / -1;
  }
}

.filter-stack__summary {
  justify-content: space-between;
}

.entry-result {
  display: grid;
  min-width: 0;
  gap: var(--space-1);
  padding: var(--space-2) var(--space-3);
}

.entry-result + .entry-result {
  border-top: 1px solid var(--border-color);
}

.entry-result__content {
  display: grid;
  grid-template-columns: minmax(78px, 32%) minmax(0, 1fr) auto;
  align-items: center;
  gap: var(--space-2);
  min-height: 48px;
  cursor: pointer;
}

.entry-result--wide .entry-result__content {
  grid-template-columns: minmax(0, 1fr) auto;
  row-gap: var(--space-1);
}

.entry-result--wide .entry-result__body {
  grid-column: 1 / -1;
  grid-row: 2;
}

.entry-result__chevron {
  grid-column: -2 / -1;
  grid-row: 1;
  font-size: 24px;
  color: var(--accent-color);
}

.entry-result__preview,
.entry-result__body {
  min-width: 0;
}

.entry-result__body {
  display: grid;
  gap: 4px;
}

.entry-result__title {
  font-family: 'Box Rare Han', 'Songti SC', STSong, SimSun, serif;
  font-size: var(--font-size-xl);
  font-weight: 800;
}

.entry-result__summary {
  color: var(--text-color);
  font-size: var(--font-size-base);
  line-height: 1.5;
  display: -webkit-box;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
  overflow: hidden;
}

.entry-result__location,
.entry-result__reading {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}

.entry-result__reading-label {
  color: var(--accent-color);
  font-size: var(--font-size-sm);
  font-weight: 650;
}

.entry-result__content:focus-visible {
  outline: 2px solid var(--accent-color);
  outline-offset: 2px;
}
</style>
