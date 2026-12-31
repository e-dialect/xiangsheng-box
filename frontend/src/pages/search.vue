<template>
  <AppShell
    title="查词条"
    :scope-label="selectedDialectLabel"
    active="search"
    :product-switch-params="productSwitchParams"
    :restore-scroll-top="restoreScrollTop"
    :restore-scroll-nonce="restoreScrollNonce"
    @scope="openDialectPicker(true)"
    @scroll="scrollResults"
    @scrolltolower="loadMore"
  >
    <view
      class="entry-search"
      :class="{ 'entry-search--split': splitSearch }"
    >
      <view class="entry-search__controls">
        <view
          class="entry-search__bar"
          :class="{ 'entry-search__bar--voice': voiceAvailable }"
        >
          <view class="search-input">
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
              @confirm="confirmKeyword"
            />
          </view>
          <BaseButton
            v-if="voiceAvailable"
            variant="ghost"
            icon="microphone"
            aria-label="听音查字词"
            title="听音查字词"
            :aria-expanded="voiceOpen"
            @click="voiceOpen = !voiceOpen"
          />
          <BaseButton
            block
            icon="search"
            aria-label="搜索"
            title="搜索"
            :loading="loading"
            @click="search()"
          />
        </view>
        <VoiceLookup
          v-if="voiceOpen && voiceAvailable"
          :key="voiceScope"
          :dialect-id="filters.dialectId"
          :dialect-scope="filters.dialectMatch"
          :preferred-id="readingAccent?.id"
          :allow-speech="caps.hasCityTts"
          @open="goEntryDetail"
          @lookup="quickSearch"
          @unavailable="voiceUnavailable"
        />
        <view class="entry-search__toolbar">
          <scroll-view
            class="search-mode-strip"
            scroll-x
            :show-scrollbar="false"
            :scroll-into-view="'mode-' + searchMode"
          >
            <view
              class="search-modes"
              role="group"
              aria-label="搜索方式"
            >
              <view
                v-for="mode in searchModes"
                :id="'mode-' + mode.id"
                :key="mode.id"
                class="search-mode"
                :class="{ 'search-mode--active': mode.id === searchMode }"
                role="button"
                tabindex="0"
                :title="mode.label"
                :aria-pressed="mode.id === searchMode"
                @tap="selectMode(mode.id)"
                @keydown.enter.space.prevent="selectMode(mode.id)"
              >
                {{ mode.short }}
              </view>
            </view>
          </scroll-view>
          <BaseButton
            ref="advancedToggle"
            :variant="openSections.includes('advanced') ? 'primary' : 'ghost'"
            size="small"
            :text="compactSearch ? '' : '专业音系'"
            :toolbar="compactSearch"
            icon="filter"
            :title="advancedHeader"
            :aria-label="advancedHeader"
            :aria-expanded="openSections.includes('advanced')"
            aria-controls="entry-search-filters"
            @click="toggleSection('advanced')"
          />
        </view>
        <view
          v-if="searchMode === 'sound' || appliedFilterChips.length"
          class="entry-search__active"
        >
          <BaseButton
            v-if="searchMode === 'sound'"
            size="small"
            :variant="filters.soundScope === 'cross_accent' ? 'primary' : 'ghost'"
            :aria-pressed="filters.soundScope === 'cross_accent'"
            text="只看跨口音"
            @click="toggleSoundScope"
          />
          <BaseButton
            v-for="chip in appliedFilterChips"
            :key="chip.key"
            variant="light"
            size="small"
            :text="chip.label + ' ×'"
            :aria-label="'移除筛选：' + chip.label"
            @click="clearFilterChip(chip.key)"
          />
          <BaseButton
            v-if="appliedFilterChips.length && !openSections.includes('advanced')"
            variant="ghost"
            size="small"
            text="清空筛选"
            @click="resetAdvancedFilters"
          />
        </view>
        <PreferredAccentBar
          v-if="canChooseAccent"
          :dialects="dialects"
          :dialects-loading="dialectsLoading"
          :owner-scope="dialectOwnerScope"
          @request-dialects="loadDialects"
        />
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
      <DialectSelector
        v-model:visible="dialectPickerVisible"
        :value="filters.dialectId"
        :dialects="dialects"
        :default-dialect="primaryDialect"
        :owner-scope="dialectOwnerScope"
        title="选择地区范围"
        @change="onDialectChange"
      />

      <ProPhonologyDrawer
        v-if="openSections.includes('advanced')"
        :filters="filters"
        :writing-types="writingTypes"
        :caps="caps"
        :dock-target="drawerDock"
        :selected-dialect-label="selectedDialectLabel"
        :dialects-loading="dialectsLoading"
        :dialects-error="dialectsError"
        :has-pending-scope="Boolean(pendingSiteScope)"
        :has-site-default="Boolean(siteDefaultDialect)"
        :using-site-default="usingSiteDefault"
        :active-filters="activeFilters"
        :audio-options="audioOptions"
        :status-options="statusOptions"
        :loading="loading"
        @update-filter="updateFilter"
        @close="closeAdvanced"
        @sound="openSoundLookup"
        @readings="openCharacterReadings"
        @accent="openAccentSettings"
        @synth="synthesizer"
        @reset="resetAdvancedFilters"
        @region="openDialectPicker(false)"
        @clear-region="clearDialect(false)"
        @default-region="selectSiteDefaultDialect"
        @reload="loadDialects"
        @apply="applyAdvancedFilters"
      />

      <view
        v-if="canAnnotate"
        class="search-annotate"
        tabindex="0"
        role="button"
        @tap="openCharacterReadings"
        @keydown.enter.space.prevent="openCharacterReadings"
      >
        <text>查看「{{ filters.keyword.trim() }}」的逐字本调与文白注音</text>
        <text aria-hidden="true">
          ›
        </text>
      </view>
      <DialectTreeFilterBar
        v-if="!loading && (resultDialects.length > 1 || resultPrefix)"
        :dialects="resultDialects"
        :catalog="dialects"
        :model-value="resultPrefix"
        label="按已加载词条的方言筛选"
        @update:model-value="applyResultPrefix"
      />
      <view
        v-if="searchMeta?.inferred_dialect"
        class="entry-search__active"
      >
        <BaseButton
          size="small"
          variant="light"
          :text="'已按问句定位：' + searchMeta.inferred_dialect.name + ' ×'"
          @click="clearInference"
        />
        <BaseButton
          v-for="item in searchMeta.dialect_candidates"
          :key="item.id"
          size="small"
          variant="ghost"
          :text="item.name"
          @click="chooseInferred(item.id)"
        />
      </view>
      <SoundLookup
        v-if="!loading && !errorMessage && (soundOptions.length || appliedFilters?.soundFilter)"
        :key="searchRequestId"
        :rows="soundOptions"
        :dialect="soundDialect"
        :initial-selection="appliedFilters?.soundFilter || {}"
        search-results
        @filter="filterSounds"
        @lookup="lookupSelection"
      />
      <EvidenceAnswers
        v-if="!resultPrefix && searchMeta?.answer_summary?.length"
        :answers="searchMeta.answer_summary"
        @open="goEntryDetail"
      />
      <text
        v-if="approximateTerm"
        class="entry-search__query-note"
      >
        按近音「{{ approximateTerm }}」为你找到以下词条
      </text>
      <ConceptPreview
        v-if="!loading && directMeaning"
        :concept="directMeaning"
        :local="previewAccent"
        :map="caps.hasAtlas"
        :dialect-id="appliedFilters?.dialectId"
        :dialect-scope="appliedFilters?.dialectMatch"
        @open="openMeaning"
      />
      <view
        v-if="!loading && characterSounds.length"
        class="character-samples"
      >
        <view
          class="character-samples__head"
          role="link"
          tabindex="0"
          :aria-label="'查看词条：' + appliedFilters.keyword"
          @tap="openSound(firstSound)"
          @keydown.enter.space.prevent="openSound(firstSound)"
        >
          <text class="character-samples__title">
            {{ appliedFilters.keyword }}
          </text>
          <text aria-hidden="true">
            ›
          </text>
        </view>
        <ReadingIndex
          :key="searchRequestId"
          :sounds="characterSounds"
          :local="previewAccent"
          :active-key="activeSoundKey"
          @switch-language="characterPreview.scopeKey = $event.key"
          @choose="openSound"
        />
        <UsageSignalNote
          v-if="signalNotesVisible && characterNoteId"
          :entry-id="characterNoteId"
        />
      </view>
      <view
        v-else-if="!loading && characterGroup"
        class="character-samples"
      >
        <CompactReadings
          :key="characterGroup.key"
          :entry="characterGroup.entry"
          :related-entries="characterGroup.entries"
          :title="characterGroup.label"
          @open="openResult(characterGroup)"
        />
        <UsageSignalNote
          v-if="signalNotesVisible && characterGroup.entries.length === 1"
          :entry-id="characterGroup.entry.id"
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
        v-else-if="searched && appliedFilters?.soundFilter && !entries.length"
        class="entry-search__state"
      >
        <EmptyState
          title="没有同时符合这些读音条件的词条"
          description="可以放宽一项条件，或查看全部结果。"
        />
      </view>
      <view
        v-else-if="searched && !resultPrefix && !next && !entries.length && !concepts.length
          && !hasExample && !revisedWritings.length"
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
        <BaseButton
          v-if="searchMode === 'sound' && filters.keyword.trim()"
          block
          variant="ghost"
          text="改用综合搜索"
          @click="selectMode('all')"
        />
        <EmptyState
          title="没有找到匹配词条"
          :description="emptySearchHint"
          action-text="录一段，让大家帮忙整理"
          @action="contributeClue"
        />
      </view>
      <EmptyState
        v-else-if="searched && !loading && resultPrefix && !visibleEntries.length
          && !characterSounds.length"
        :title="next ? '已加载词条中暂无这个方言的结果' : '这个方言范围暂无匹配词条'"
      />
      <view
        v-else-if="!searched"
        class="search-discover"
        data-search-state="initial"
      >
        <DelightBentoGrid
          :caps="caps"
          :keyword="filters.keyword"
          :dialect="scopeCode"
          :kinship-topic="officialKinship?.scope === scopeCode ? officialKinship.topic : null"
        />
        <OfficialShelf
          compact
          :dialect="scopeCode"
          @kinship-topic="officialKinship = $event"
        />
      </view>
      <view
        v-else-if="entries.length || hasExample || revisedWritings.length || keywordShare"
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
          toolbar
          icon="share"
          :title="shareButtonText"
          :aria-label="shareButtonText"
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
        v-if="!searched && !filters.keyword
          && (history.length || popular.length || searchSuggestions.length)"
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
        <BaseButton
          v-for="term in searchSuggestions"
          :key="`suggestion-${term}`"
          size="small"
          variant="ghost"
          :text="term"
          @click="searchExample(term)"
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
        v-if="remainingGroups.length || hasExample || extraRevisions.length || next"
        class="entry-results"
        data-search-state="results"
        :aria-busy="loading || loadingMore ? 'true' : 'false'"
      >
        <view
          v-if="hasExample"
          class="entry-result entry-result--example"
          @tap="openExample"
        >
          <view
            class="entry-result__content"
            role="link"
            tabindex="0"
            @keydown.enter.prevent="openExample"
            @keydown.space.prevent="openExample"
          >
            <text class="entry-result__example-title">
              {{ exampleWriting }}
            </text>
            <text class="entry-result__location">
              字例
            </text>
            <text
              aria-hidden="true"
              class="entry-result__chevron"
            >
              ›
            </text>
          </view>
        </view>
        <view
          v-for="item in extraRevisions"
          :key="item.writing"
          class="entry-result"
          @tap="openRevision(item)"
        >
          <view
            class="entry-result__content"
            role="link"
            tabindex="0"
            @keydown.enter.space.prevent="openRevision(item)"
          >
            <text class="entry-result__example-title">
              {{ item.writing }}
            </text>
            <text class="entry-result__location">
              {{ revisionLabel(item) }}
            </text>
            <text
              aria-hidden="true"
              class="entry-result__chevron"
            >
              ›
            </text>
          </view>
        </view>
        <view
          v-for="group in remainingGroups"
          :key="group.key"
          class="entry-result"
          :class="{ 'entry-result--selected': selectedResult(group) }"
          @tap="openResult(group)"
        >
          <view class="entry-result__content">
            <view class="entry-result__preview">
              <ResultHeadword
                :writing="group.label"
                :entry="group.entry"
                :variant="headwordVariants[group.entry.id]"
                :projection="group.projection"
                :allow-speech="caps.hasCityTts"
                :location="group.location"
                :detail-label="`查看${group.entries.length > 1 ? '写法' : '词条'}：${group.label}`"
                :description-id="`result-meaning-${group.entry.id}`"
                @open="openResult(group)"
              />
            </view>
            <view
              :id="`result-meaning-${group.entry.id}`"
              class="entry-result__body"
            >
              <text
                v-if="group.revision"
                class="entry-result__location"
              >
                {{ revisionLabel(group.revision) }}
              </text>
              <text
                v-if="group.gloss"
                class="entry-result__summary"
              >
                {{ group.gloss }}
              </text>
              <text
                v-if="group.entry.match_info?.label"
                class="entry-result__location"
              >
                {{ group.entry.match_info.label }}
              </text>
              <view
                v-if="group.readingMatch"
                class="entry-result__reading"
                data-testid="search-reading-match"
              >
                {{ group.readingMatch }}
              </view>
              <UsageSignalNote
                v-if="signalNotesVisible && (!group.revision
                  || group.revision.entry_id === group.entry.id)"
                :entry-id="group.entry.id"
              />
            </view>
            <text
              class="entry-result__chevron"
              aria-hidden="true"
            >
              ›
            </text>
          </view>
        </view>
        <BaseLoading
          v-if="loadingMore"
          text="继续查找…"
        />
        <BaseButton
          v-else-if="next"
          variant="ghost"
          size="small"
          :text="pageFailed ? '加载失败，重试下一页' : '加载更多词条'"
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
            @click="openRelatedSaying(item)"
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
          v-if="caps.hasReadingScheme"
          variant="ghost"
          size="small"
          text="按声韵调找字"
          @click="openSoundLookup"
        />
      </view>
    </view>
  </AppShell>
</template>

<script>
import { compiledStation } from '@/const/branding';
import materials from 'station-materials.json';
import { observeSharedOpen } from '@/services/shareObservation';
import { captureSessionCheck, readAppSession } from '@/services/session';
import {
  publicSearchShareParams, readPublicSearchFilters, SOURCE_TYPES, writingTypeOptions,
} from '@/services/publicSearchFilters';
import { ref } from 'vue';
import { rememberSearchView, takeSearchViewport } from '@/services/authOrigin';
import sanitizeInitialGloss from '@/utils/initialGloss';
import AppShell from '@/components/AppShell.vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseField from '@/components/BaseField.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import DialectSelector from '@/components/DialectSelector.vue';
import DialectTreeFilterBar from '@/components/DialectTreeFilterBar.vue';
import PreferredAccentBar from '@/components/search/PreferredAccentBar.vue';
import DailyEntry from '@/components/DailyEntry.vue';
import UsageSignalNote from '@/components/UsageSignalNote.vue';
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
import { loadLocalMaterials, readSoundLookupSearch } from '@/services/localTools';
import {
  goCollections, goEntryDetail, goHome, goRecord, openPage, pageUrl, ROUTES,
} from '@/services/navigation';
import { requestAnnotation } from '@/services/characterLookup';
import { hanCharacters, schemeSpelling } from '@/utils/pronunciationAlignment';
import CompactReadings from '@/components/lexicon/CompactReadings.vue';
import OfficialShelf from '@/components/collections/OfficialShelf.vue';
import { layoutState, rememberSearchQuery, paneShareMessage } from '@/services/layoutState';
import {
  browsingCode, browsingDialect, selectBrowsingDialect, useDialectCapabilities,
} from '@/services/dialectCapabilities';
import audioPlayer from '@/services/audioPlayer';
import {
  preferredReadings, primaryAccent, refreshReadingAccent,
} from '@/utils/readingPreference';
import { currentProductName, loadProductProfile, productProfile } from '@/services/productProfile';
import {
  indexReaderItems, listWrittenForms, openConcept, openLexiconTopics, openWrittenForm,
} from '@/services/lexicon';
import { wordReadings } from '@/components/lexicon/wordPresentation';
import { nativePageShareMessage } from '@/services/contentShare';
import * as platform from '@/services/platform';
import {
  canUseSystemShare, hasShareTarget, sharePage, showWechatShareMenu, WECHAT_SHARE_IMAGE,
} from '@/services/pageShare';
import { readingPlace } from '@/utils/readingContext';
import {
  belongsToReadingBranch, findDialectByCode, isHinghwaDialect, readingLocation,
} from '@/utils/dialectTree';
import { matchesDialect } from '@/utils/dialectTreeAggregation';
import useSmoothList from '@/composables/useSmoothList';
import { briefBookGloss } from '@/utils/lexiconPresentation';
import {
  CAPABILITIES, ensureCapability, isCapabilityEnabled, pendingSiteCapabilities,
  supportsReviewedWritingTypes,
} from '@/services/capabilities';
import { notify } from '@/services/feedback';
import { PRODUCT_EVENTS, trackProductEvent } from '@/services/productAnalytics';
import { preferVariant, selectionPriority } from '@/utils/regionalReadings';
import { readingFamilies } from '@/utils/readingFamilies';
import { entryRegisterRows, inheritReadingRegisters } from '@/utils/readingRegisterEvidence';
import { hasVoiceLookup } from '@/services/translation';
import SoundLookup from '@/components/localtools/SoundLookup.vue';
import DelightBentoGrid from './search/components/DelightBentoGrid.vue';
import ProPhonologyDrawer from './search/components/ProPhonologyDrawer.vue';
import ReadingIndex from './search/components/ReadingIndex.vue';
import ResultHeadword from './search/components/ResultHeadword.vue';
import EvidenceAnswers from './search/components/EvidenceAnswers.vue';
import VoiceLookup from './search/components/VoiceLookup.vue';
import ConceptPreview from './search/components/ConceptPreview.vue';

const SEARCH_MODES = [
  {
    id: 'all', short: '综合', label: '综合搜索', hint: '写法、意思或读音', placeholder: '搜汉字、意思（如“外婆”）或无调拼音',
  },
  {
    id: 'literal', short: '字面', label: '按写法找', hint: '写法', placeholder: '输入词的写法',
  },
  {
    id: 'concept', short: '概念', label: '按意思找', hint: '意思', placeholder: '输入要查的意思',
  },
  {
    id: 'sound', short: '读音', label: '按读音找', hint: '方言拼音或国际音标', placeholder: '输入方言拼音或国际音标',
  },
  {
    id: 'example', short: '例句', label: '按例句找', hint: '例句中的词或短语', placeholder: '输入一句话里的几个字',
  },
];

function shareMode(mode, scope) {
  const value = entrySearchMode(mode);
  if (value === 'sound' && scope === 'cross_accent') return { mode: value, sound_scope: scope };
  return value === 'all' ? {} : { mode: value };
}

function writingTypes() {
  return writingTypeOptions(supportsReviewedWritingTypes());
}

function writingTypeAvailable(type, options = writingTypes()) {
  return !type || options.some(({ value }) => value === type);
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
  return code.split('.').length >= 4 && !/未分类|文读/u.test(code);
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

function characterLookup(filters) {
  return ['all', 'literal'].includes(filters.searchMode)
    && hanCharacters(filters.keyword).length === 1
    && activeFilterCount(filters) === Number(Boolean(filters.dialectId));
}

function revisionLinks(items, filters) {
  if (!Array.isArray(items) || !characterLookup(filters)) return [];
  const links = new Map();
  items.forEach((item) => {
    if (item?.corrected_form !== filters.keyword || item.writing === filters.keyword
      || hanCharacters(item.writing).length !== 1 || !Number.isSafeInteger(item.entry_id)
      || item.entry_id < 1) return;
    const existing = links.get(item.writing);
    if (!existing) links.set(item.writing, { ...item });
    else if (item.questionable) existing.questionable = true;
  });
  return [...links.values()];
}

export default {
  components: {
    AppShell,
    CompactReadings,
    OfficialShelf,
    DelightBentoGrid,
    ConceptPreview,
    SoundLookup,
    EvidenceAnswers,
    VoiceLookup,
    ResultHeadword,
    ReadingIndex,
    ProPhonologyDrawer,
    BaseButton,
    BaseField,
    BaseLoading,
    EmptyState,
    DialectSelector,
    DialectTreeFilterBar,
    PreferredAccentBar,
    DailyEntry,
    UsageSignalNote,
  },
  setup() {
    const capabilityScope = ref('');
    return { capabilityScope, caps: useDialectCapabilities(capabilityScope) };
  },
  data() {
    return {
      filters: defaultFilters(),
      appliedFilters: null,
      requestedFilters: null,
      openSections: [],
      drawerDock: null,
      officialKinship: null,
      entries: [],
      resultPrefix: '',
      concepts: [],
      exampleWriting: '',
      revisedWritings: [],
      characterPreview: null,
      signalNotesVisible: true,
      lookupPending: false,
      searchMode: 'all',
      searchModes: SEARCH_MODES,
      focusSearch: false,
      showRelatedSayings: false,
      total: 0,
      page: 1,
      next: null,
      smoothPages: useSmoothList(),
      prefetchOnScroll: false,
      pageFailed: false,
      searchSession: null,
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
      stationDefaultId: null,
      pendingSiteScope: null,
      dialectsError: '',
      dialectPickerVisible: false,
      quickDialectPicker: true,
      searchSuggestions: materials.searchSuggestions || [],
      history: [],
      popular: [],
      popularLoading: false,
      suggestions: [],
      suggestTimer: null,
      suggestSequence: 0,
      submittedKeyword: '',
      searchMeta: null,
      voiceAvailable: false,
      voiceOpen: false,
      voiceProbe: 0,
      searchScrollTop: 0,
      restoreScrollTop: 0,
      restoreScrollNonce: 0,
      returnScrollTop: null,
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
    writingTypes,
    splitSearch() { return layoutState.isSplitView; },
    compactSearch() { return this.splitSearch && layoutState.width < 900; },
    selectedDetail() { return layoutState.detailTarget; },
    catalogById() {
      return new Map(this.dialects.map((row) => [String(row.id), row]));
    },
    resultDialects() {
      const rows = this.entries.flatMap((entry) => this.entryDialects(entry));
      this.indexedSounds.forEach(({ dialect }) => rows.push(this.resultDialect(dialect)));
      return [...new Map(rows.filter(Boolean)
        .map((row) => [row.qualified_code, row])).values()];
    },
    soundOptions() {
      const rows = this.searchMeta?.sound_options || [];
      if (!this.appliedFilters?.soundFilter && this.appliedFilters?.searchMode === 'all'
        && this.total === 1 && rows.length === 1 && rows[0].kind === 'fuzzy_sound') return [];
      if (!this.resultPrefix) return rows;
      return rows.filter(({ dialect }) => this.matchesResultDialect(dialect));
    },
    soundDialect() {
      const region = this.appliedFilters?.soundFilter?.region;
      const option = this.soundOptions.find(({ dialect }) => dialect.id === region);
      return option?.dialect.qualified_code || '';
    },
    visibleEntries() {
      if (!this.resultPrefix) return this.entries;
      return this.entries.filter((entry) => this.entryDialects(entry)
        .some((dialect) => matchesDialect(dialect, this.resultPrefix)));
    },
    writingGroups() {
      const groups = new Map();
      const seen = new Set();
      this.visibleEntries.forEach((entry) => {
        const id = String(entry.id);
        if (seen.has(id)) return;
        seen.add(id);
        const writing = String(entry.display_writing || '').trim();
        // A matched alternate belongs to one identified entry, even when
        // an unrelated homograph also appears in the writing index.
        const key = writing && entry.in_writing_index === true
          && !entry.matched_writing && !entry.match_info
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
        const leadReading = this.headwordVariants[entry.id];
        const projection = this.headwordSelections[entry.id];
        const location = readingPlace(
          projection?.dialect || leadReading?.dialect || entry.usage_dialect,
          projection?.region,
          this.previewAccent,
        );
        const match = this.readingMatches[entry.id];
        const readingMatch = match && [
          match.reason === '跨口音匹配' && match.reason,
          match.location,
          match.spelling,
        ].filter(Boolean).join(' · ');
        return {
          ...group,
          revision: this.revisedWritings.find((item) => item.writing === group.label
            && (entry.in_writing_index || item.entry_id === entry.id)),
          gloss: gloss === group.label ? '' : gloss,
          location,
          projection,
          readingMatch,
        };
      });
    },
    currentScope() { return browsingCode.value; },
    scopeCode() {
      const current = this.dialects.find((item) => (
        String(item.id) === String(this.filters.dialectId)
      ));
      if (current?.qualified_code) return current.qualified_code;
      if (this.browseScopeReady && !this.filters.dialectId && !this.pendingSiteScope) return 'all';
      return this.pendingSiteScope?.code || browsingCode.value;
    },
    canAnnotate() {
      const text = this.filters.keyword.trim();
      return this.caps.hasCharacterReadings && hanCharacters(text).length >= 2;
    },
    hasExample() {
      return Boolean(!this.appliedFilters?.soundFilter && !this.resultPrefix && this.exampleWriting
        && this.exampleWriting === this.appliedFilters?.keyword
        && !this.writingGroups.some((group) => group.label === this.exampleWriting));
    },
    extraRevisions() {
      if (this.resultPrefix || this.appliedFilters?.soundFilter) return [];
      return this.revisedWritings.filter((item) => (
        !this.writingGroups.some((group) => group.revision?.writing === item.writing)
      ));
    },
    previewAccent() {
      if (!this.readingAccent || this.appliedFilters?.dialectMatch === 'exact') return null;
      return this.isDialectInSearchScope(this.readingAccent) ? this.readingAccent : null;
    },
    firstSound() {
      const chosen = this.activeSoundKey || this.characterPreview?.scopeKey;
      return this.characterSounds.find((sound) => sound.key === chosen)
        || readingFamilies(this.characterSounds, this.previewAccent)[0]?.lead;
    },
    indexedSounds() {
      const preview = this.characterPreview;
      if (!preview || preview.writing !== this.appliedFilters?.keyword) return [];
      return wordReadings(preview.results, preview.senses, this.previewAccent).filter((sound) => (
        sound.variant?.id && this.isDialectInSearchScope(sound.dialect)
      ));
    },
    characterSounds() {
      return this.resultPrefix
        ? this.indexedSounds.filter(({ dialect }) => this.matchesResultDialect(dialect))
        : this.indexedSounds;
    },
    characterNoteId() {
      const id = this.characterSounds[0]?.entry?.id;
      // A character index can combine several unrelated dictionary entries.
      return id && this.characterSounds.every((row) => row.entry?.id === id
        && (row.originals || []).every((source) => source.id === id)) ? id : null;
    },
    activeSoundKey() {
      const pane = layoutState.detailTarget;
      if (pane?.key !== 'word' || pane.params.writing !== this.appliedFilters?.keyword) return '';
      return this.characterSounds.find((sound) => sound.originals.some((item) => (
        String(item.id) === String(pane.params.entry)
          && String(item.reading) === String(pane.params.reading)
      )))?.key || '';
    },
    characterGroup() {
      const term = this.submittedKeyword;
      if (!term || hanCharacters(term).length !== 1 || Array.from(term).length !== 1) return null;
      const match = this.writingGroups.find(({ label }) => label === term);
      if ((this.resultPrefix || this.appliedFilters?.dialectId) && match?.entries.some((entry) => (
        entry.pronunciation_variants?.some(({ dialect }) => !this.isDialectInSearchScope(dialect)
          || (this.resultPrefix && !this.matchesResultDialect(dialect)))
      ))) return null;
      const total = match?.entries.reduce((n, row) => (
        n + (row.pronunciation_variants?.length || 0)
      ), 0);
      return total > 1 ? match : null;
    },
    remainingGroups() {
      return this.writingGroups.filter((group) => (this.characterSounds.length
        ? group.key !== `writing:${this.appliedFilters.keyword}` : group !== this.characterGroup));
    },
    resultSummary() {
      const count = this.writingGroups.length + Number(this.hasExample)
        + this.extraRevisions.length;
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
      return { ...match, forms, examples: examples.length <= 26 ? examples : '' };
    },
    relatedSayings() {
      const related = new Map();
      const concepts = this.visibleEntries.flatMap((entry) => entry.concepts || []);
      [...this.concepts, ...concepts].forEach((item) => {
        const key = item.id || item.code;
        if (key && key !== this.directMeaning?.id && !related.has(key)) related.set(key, item);
      });
      return [...related.values()];
    },
    headwordSelections() {
      return Object.fromEntries(this.visibleEntries.map((entry) => {
        const variants = this.resultVariants(entry).filter(Boolean);
        const first = variants[0];
        const local = entry.reading_match || entry.revision?.questionable
          ? null : this.previewAccent;
        if (local && variants.length) {
          return [entry.id, preferVariant(entry.display_writing, variants, local)];
        }
        const useLocal = !this.resultPrefix && this.caps.hasReadingScheme && !entry.reading_match
          && !localAccent(first?.dialect) && this.appliedFilters?.dialectMatch !== 'exact';
        const city = useLocal && variants.find((variant) => localAccent(variant?.dialect)
          && schemeSpelling(variant.plan_romanization).complete);
        return [entry.id, first ? { source: { variant: city || first } } : null];
      }));
    },
    headwordVariants() {
      const variants = inheritReadingRegisters(
        this.visibleEntries.flatMap((entry) => entryRegisterRows(entry)),
      );
      const byVariant = new Map(variants.filter(({ variant }) => variant.id != null).map((row) => (
        [[row.entry.id, row.variant.id].join('/'), row.variant]
      )));
      return Object.fromEntries(this.visibleEntries.map(({ id }) => {
        const selected = this.headwordSelections[id]?.source.variant;
        return [id, byVariant.get([id, selected?.id].join('/')) || selected];
      }));
    },
    readingMatches() {
      return Object.fromEntries(this.visibleEntries.filter((entry) => entry.reading_match
        && (!this.resultPrefix || this.matchesResultDialect(this.matchedDialect(entry))))
        .map((entry) => (
          [entry.id, this.readingMatchPresentation(entry, this.headwordVariants[entry.id])]
        )));
    },
    submittedMode() {
      const { searchMode, soundScope } = this.appliedFilters || {};
      const mode = shareMode(searchMode || this.searchMode, soundScope);
      return this.appliedFilters && !this.appliedFilters.dialectId && this.siteDefaultDialect
        ? { ...mode, dialect: 'all' } : mode;
    },
    activeSearchMode() {
      return SEARCH_MODES.find((mode) => mode.id === this.searchMode) || SEARCH_MODES[0];
    },
    showDailyEntry() {
      return !layoutState.isSplitView && this.browseScopeReady && !this.pendingSiteScope
        && !this.searched
        && !this.filters.keyword && isCapabilityEnabled(CAPABILITIES.ENTRY_SEARCH);
    },
    voiceScope() {
      if (!this.browseScopeReady || this.pendingSiteScope) return '';
      const code = this.filters.dialectId ? this.catalogById.get(String(this.filters.dialectId))
        : productProfile.default_dialect;
      if (!isHinghwaDialect(code)) return '';
      return [this.dialectOwnerScope, this.filters.dialectId, this.filters.dialectMatch].join(':');
    },
    approximateTerm() {
      const near = this.visibleEntries.find((entry) => entry.match_info?.kind === 'homophone_approx');
      return near?.match_info.matched_text || (near && this.searchMeta?.normalized_query);
    },
    interpretedTerm() {
      const term = this.searchMeta?.normalized_query || this.appliedFilters?.keyword;
      return term !== this.submittedKeyword ? term : '';
    },
    shareType() {
      const nativeShare = ('canUseNativeMiniProgramShare' in platform && platform.canUseNativeMiniProgramShare?.())
        || ('isWechatMiniProgram' in platform && platform.isWechatMiniProgram?.())
        || ('isXhsMiniProgram' in platform && platform.isXhsMiniProgram?.());
      return nativeShare ? 'share' : '';
    },
    canSystemShare: canUseSystemShare,
    keywordShare() {
      if (this.appliedFilters?.soundFilter) return null;
      const params = publicSearchShareParams(this.submittedKeyword, this.appliedFilters);
      const filtered = Boolean(params.filters);
      const hasResults = this.entries.length || this.concepts.length || this.hasExample
        || this.revisedWritings.length;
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
      if (this.canAnnotate) return action;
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
    readingAccentLabel() { return readingLocation(this.readingAccent); },
    canChooseAccent() { return this.caps.hasAccents; },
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

    activeFilters() {
      return activeFilterCount(this.filters);
    },
    appliedFilterChips() {
      const filters = this.appliedFilters || this.filters;
      const dialect = this.dialects.find((item) => String(item.id) === String(filters.dialectId));
      const isStationDefault = dialect && String(dialect.id) === String(this.siteDefaultDialect?.id)
        && filters.dialectMatch === 'subtree';
      const location = dialect ? this.entryLocation(dialect) : '指定地区';
      const scope = filters.dialectMatch === 'exact' ? `仅${location}` : location;
      const audio = this.audioOptions.find(({ value }) => (
        value !== '' && value === filters.hasRecording
      ));
      const writing = this.writingTypes.find(({ value }) => value && value === filters.writingType);
      const source = SOURCE_TYPES.find(({ value }) => value && value === filters.sourceType);
      return [
        { key: 'dialectId', label: filters.dialectId && !isStationDefault && scope },
        { key: 'hasRecording', label: audio?.label },
        { key: 'status', label: this.statusOptions.find(({ value }) => value && value === filters.status)?.label },
        { key: 'writingType', label: writing?.label },
        { key: 'sourceType', label: source?.label },
        { key: 'ipa', label: filters.ipa && `IPA ${filters.ipa}` },
        { key: 'romanization', label: filters.romanization && `罗马字 ${filters.romanization}` },
        { key: 'source', label: filters.source && `来源 ${filters.source}` },
        { key: 'concept', label: filters.concept && `词义索引 ${filters.concept}` },
      ].filter(({ label }) => label);
    },
    advancedHeader() {
      const count = this.appliedFilterChips.length;
      return count ? `专业音系与筛选（${count}）` : '专业音系与筛选';
    },
    emptySearchHint() {
      if (this.searchMode === 'sound' && this.submittedKeyword) {
        return '试试去掉声调，或改用综合搜索查写法和意思。已选地区会保留。';
      }
      return this.submittedKeyword
        ? '目前资料还不足以可靠回答这个问题。可以换个写法，或输入你听到的近音。'
        : '换个写法或读音试试，也可以先录下你听到的说法。';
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
    async voiceScope(scope) {
      this.voiceProbe += 1;
      const version = this.voiceProbe;
      this.voiceAvailable = false;
      this.voiceOpen = false;
      if (!scope) return;
      const ready = await hasVoiceLookup(this.filters.dialectId, this.filters.dialectMatch);
      if (version === this.voiceProbe && scope === this.voiceScope) this.voiceAvailable = ready;
    },
    splitSearch() { this.openSections = []; },
    selectedDetail() { this.openSections = []; },
    scopeCode: {
      immediate: true,
      handler(code) { this.capabilityScope = code; },
    },
    currentScope(code) {
      if (!this.browseScopeReady || !code) return;
      const region = findDialectByCode(this.dialects, code);
      if (String(this.filters.dialectId) === String(region?.id || '')) return;
      if (!region && code !== 'all') return;
      this.filters.dialectMatch = 'subtree';
      this.filters.dialectId = region?.id || '';
      this.refreshRegion(this.filters.dialectId);
    },
    dialectOwnerScope() {
      this.refreshSearchIdentity();
    },
    async siteScopeReady(ready) {
      await ready;
      this.browseScopeReady = true;
    },
    'filters.dialectMatch': function invalidateSuggestionScope() {
      clearTimeout(this.suggestTimer);
      this.suggestSequence += 1;
      this.suggestions = [];
    },
    'filters.dialectId': function invalidateSuggestions() {
      clearTimeout(this.suggestTimer);
      this.suggestSequence += 1;
      this.suggestions = [];
    },
    'filters.keyword': function suggestKeyword(value) {
      this.voiceOpen = false;
      clearTimeout(this.suggestTimer);
      if (!value && this.submittedKeyword) {
        audioPlayer.stop();
        this.searchRequestId += 1;
        this.resetSearchPaging();
        this.clearSearchResults();
        this.loadPopularEntries();
      }
      this.suggestSequence += 1;
      const sequence = this.suggestSequence;
      this.suggestions = [];
      if (!['all', 'literal'].includes(this.searchMode)
        || !String(value || '').trim() || String(value).trim() === this.submittedKeyword) return;
      this.suggestTimer = setTimeout(async () => {
        try {
          const term = entryQuestionTerm(value, this.dialects);
          const { dialectId, dialectMatch } = this.filters;
          const items = await suggestEntries(term, dialectId, dialectMatch);
          if (sequence === this.suggestSequence) this.suggestions = pageResults(items);
        } catch (error) {
          if (sequence === this.suggestSequence) this.suggestions = [];
        }
      }, 250);
    },
  },
  onShow() {
    this.signalNotesVisible = true;
    this.history = searchHistory();
    refreshReadingAccent();
    if (this.searchSession && !this.searchSession()) {
      this.refreshSearchIdentity();
      return;
    }
    if (this.returnScrollTop !== null) {
      const top = this.returnScrollTop;
      this.returnScrollTop = null;
      this.restoreScrollNonce += 1;
      this.restoreScrollTop = -1;
      this.$nextTick(() => { this.restoreScrollTop = top; });
    }
  },
  onHide() {
    this.voiceOpen = false;
    this.signalNotesVisible = false;
    // Auth can rebuild the results underneath a detail page before layout.
    // An unmeasured zero must not override the viewport restored by onLoad.
    this.returnScrollTop = this.searchScrollTop > 0 ? this.searchScrollTop : null;
    audioPlayer.stop();
  },
  onUnload() {
    this.voiceProbe += 1;
    this.voiceOpen = false;
    this.signalNotesVisible = false;
    this.searchRequestId += 1;
    // Uni can retain the search view behind a standalone detail even after
    // this hook. Invalidate async work and keep its committed page and filter.
    this.smoothPages.invalidate();
    this.loadingMore = false;
    audioPlayer.stop();
    clearTimeout(this.suggestTimer);
    this.suggestSequence += 1;
  },
  async onLoad(routeOptions = {}) {
    const viewport = takeSearchViewport();
    const options = { ...routeOptions, ...readSoundLookupSearch(routeOptions.sound_lookup) };
    // #ifdef MP-WEIXIN || MP-XHS || MP-QQ
    const isMini = ('canUseNativeMiniProgramShare' in platform && platform.canUseNativeMiniProgramShare?.())
      || ('isWechatMiniProgram' in platform && platform.isWechatMiniProgram?.())
      || ('isXhsMiniProgram' in platform && platform.isXhsMiniProgram?.());
    if (isMini) showWechatShareMenu();
    // #endif
    this.history = searchHistory();
    this.searchMode = entrySearchMode(options.mode);
    this.filters.soundScope = this.searchMode === 'sound' && options.sound_scope === 'cross_accent'
      ? 'cross_accent' : '';
    this.filters.keyword = options.keywords || options.key || '';
    // #ifdef MP-WEIXIN || MP-XHS || MP-QQ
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
    this.siteScopeReady = this.initializeSiteScope(options);
    if (!this.filters.keyword && !filtered) {
      if (routeOptions.focus === '1') {
        if (!this.$nextTick?.(() => { this.focusSearch = true; })) {
          this.focusSearch = true;
        }
      }
      const switchKeys = ['dialect', 'dialect_id', 'has_recording', ...Object.values(SWITCH_FILTERS)];
      if (!switchKeys.some((key) => options[key])) {
        // The popular section is only visible before a search. Deep links
        // should not have to compete with it for the first response.
        this.loadPopularEntries();
        return;
      }
      await this.siteScopeReady;
      const code = productProfile.default_dialect;
      const root = code && code !== 'all' ? findDialectByCode(this.dialects, code) : null;
      const defaultScope = root && String(root.id) === String(this.filters.dialectId)
        && this.filters.dialectMatch === 'subtree';
      if (activeFilterCount(this.filters) <= Number(Boolean(defaultScope))
        && !this.pendingSiteScope) {
        this.loadPopularEntries();
        return;
      }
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
      if (this.isCurrentSearch(requestId)) {
        await this.$nextTick();
        this.restoreScrollTop = viewport.scrollTop;
      }
    }
  },
  // #ifdef MP-WEIXIN || MP-XHS || MP-QQ
  onShareAppMessage() {
    const card = paneShareMessage();
    if (card) return card;
    const { title = `查找词条｜${currentProductName()}`, query } = this.keywordShare || {};
    const path = query ? `${ROUTES.search}?${query}` : ROUTES.search;
    return nativePageShareMessage({ title, path, imageUrl: WECHAT_SHARE_IMAGE });
  },
  // #endif
  // #ifdef MP-WEIXIN
  onShareTimeline() {
    const card = paneShareMessage();
    if (card) return card;
    const { title = `查找词条｜${currentProductName()}`, query = 'sharedKeyword=' } = this.keywordShare || {};
    return { title, query, imageUrl: WECHAT_SHARE_IMAGE };
  },
  // #endif
  methods: {
    synthesizer() { openPage(ROUTES.synthesizer); },
    openAccentSettings() {
      this.rememberResultPosition();
      const code = this.readingAccentLabel ? this.readingAccent.qualified_code : undefined;
      openPage(ROUTES.accents, { left: code });
    },
    voiceUnavailable() {
      this.voiceOpen = false;
      this.voiceAvailable = false;
      notify({ title: '听音服务暂不可用，请输入文字或近音' });
    },
    clearInference() {
      return this.search({ filters: { ...this.requestedFilters, inferDialect: false } });
    },
    chooseInferred(id) {
      this.dialectTouched = true;
      this.filters.dialectId = id;
      this.filters.dialectMatch = 'subtree';
      return this.search({ filters: { ...this.requestedFilters, dialectId: id, dialectMatch: 'subtree' } });
    },
    async loadPopularEntries() {
      if (this.popularLoading || this.popular.length) return;
      this.popularLoading = true;
      try {
        const items = await popularEntries();
        this.popular = pageResults(items);
      } catch {
        this.popular = [];
      } finally {
        this.popularLoading = false;
      }
    },
    contributeClue() {
      this.rememberResultPosition();
      const clue = this.searchMeta?.normalized_query || this.appliedFilters?.keyword;
      const scope = this.searchMeta?.inferred_dialect?.id || this.appliedFilters?.dialectId;
      const intent = this.searchMeta?.intent;
      // Advanced filters can omit search metadata. Keep ambiguous readings as clues.
      const meaning = (this.searchMeta
        ? ['GENERAL_LOOKUP', 'ASK_HOW_TO_SAY'].includes(intent)
        : hanCharacters((clue || '').replace(/[\s，。！？、,.!?]/gu, '')).length > 0)
        && !['ROUTE_PHONETIC', 'ROUTE_HOMOPHONE_HAN', 'ROUTE_MIXED'].includes(this.searchMeta?.route)
        && !['sound', 'literal'].includes(this.appliedFilters?.searchMode);
      const initial = meaning ? sanitizeInitialGloss(clue) : '';
      return goRecord({
        ...(initial ? { initial_gloss: initial } : {}),
        ...(clue ? { clue } : {}),
        ...(scope ? { clue_dialect: scope } : {}),
      }, { standalone: true });
    },
    suggestionLabel(entry) {
      const label = entryTitle(entry);
      const gloss = briefBookGloss(entry.summary, entry.book_sources);
      return [label, entry.plan_romanization, gloss !== label && gloss, entry.match_info?.label]
        .filter(Boolean).join(' · ');
    },
    toggleSoundScope() {
      this.filters.soundScope = this.filters.soundScope ? '' : 'cross_accent';
      if (this.filters.keyword.trim()) return this.search();
      return undefined;
    },
    toggleSection(section) {
      if (this.openSections.includes(section)) {
        this.closeAdvanced();
        return;
      }
      // #ifdef H5
      const frame = this.$refs.advancedToggle?.$el?.closest?.('.split--wide');
      this.drawerDock = frame?.querySelector(':scope > .split__detail') || null;
      // #endif
      this.openSections = [section];
    },
    previewRank(entry) {
      if (entry.reading_match?.variant_id
        && (!this.resultPrefix || this.matchesResultDialect(this.matchedDialect(entry)))) {
        return Number.MAX_SAFE_INTEGER;
      }
      const variant = this.headwordVariants[entry.id];
      const chosen = this.headwordSelections[entry.id];
      const preference = selectionPriority(chosen?.dialect ? chosen : variant, this.previewAccent);
      if (!this.caps.hasReadingScheme) return preference;
      const dialect = variant?.dialect || entry.usage_dialect;
      const gloss = briefBookGloss(entry.summary, entry.book_sources);
      const primary = this.primaryDialect?.id && this.primaryDialect.id === dialect?.id;
      const literary = variant?.reading_type === 'literary' || variant?.reading_label === '文读'
        || (entry.book_sources?.length && entry.book_sources.every((source) => source.reading_type === 'literary'));
      return 8 * preference + 4 * Number(localAccent(dialect)) + 4 * Number(Boolean(gloss))
        + 2 * Number(Boolean(primary)) + Number(schemeSpelling(variant?.plan_romanization).complete)
        - 2 * Number(Boolean(literary));
    },
    selectedResult(group) {
      const pane = layoutState.detailTarget;
      if (pane?.key === 'word') return pane.params.writing === group.label;
      return pane?.key === 'entry' && group.entries.some((e) => String(e.id) === pane.params.id);
    },
    openExample() {
      if (!this.hasExample) return;
      this.rememberResultPosition();
      openWrittenForm(this.exampleWriting);
    },
    revisionLabel(item) {
      return `原书写法 · 正字「${item.corrected_form}」${item.questionable ? ' · 待核' : ''}`;
    },
    openRevision(item) {
      this.rememberResultPosition();
      openWrittenForm(item.writing, { entry: item.entry_id });
    },
    openSound(sound) {
      if (!sound?.variant?.id || !this.isDialectInSearchScope(sound.dialect)
        || (this.resultPrefix && !this.matchesResultDialect(sound.dialect))) return;
      this.rememberResultPosition();
      openWrittenForm(this.appliedFilters.keyword, {
        fromList: true,
        entry: sound.entry.id,
        reading: sound.variant.id,
      });
    },
    openResult(group) {
      if (group.entry.match_info || group.entry.matched_writing || (group.entries.length === 1
        && group.entry.display_writings?.length > 1)) {
        return this.goEntryDetail(group.entry.id, group.entry);
      }
      if (group.revision) return this.openRevision(group.revision);
      const { entry } = group;
      if (entry.in_writing_index !== true) return this.goEntryDetail(entry.id, entry);
      this.rememberResultPosition();
      return openWrittenForm(group.label, {
        fromList: true,
        entry: entry.id,
        reading: (!this.resultPrefix && entry.reading_match?.variant_id)
          || (this.resultPrefix || this.appliedFilters?.dialectMatch === 'exact'
            ? this.headwordVariants[entry.id]?.id : undefined),
      });
    },
    resultDialect(dialect) {
      const row = dialect?.qualified_code ? dialect : this.catalogById?.get(String(dialect?.id));
      const siteScope = productProfile.default_dialect;
      return row?.qualified_code && this.isDialectInSearchScope(row)
        && (!siteScope || siteScope === 'all' || matchesDialect(row, siteScope)) ? row : null;
    },
    matchedDialect(entry) {
      const match = entry.reading_match;
      if (!match) return null;
      return (entry.pronunciation_variants || []).find(({ id, dialect }) => (
        (match.variant_id && String(id) === String(match.variant_id))
        || (match.dialect_id && String(dialect?.id) === String(match.dialect_id))
      ))?.dialect || { id: match.dialect_id };
    },
    entryDialects(entry) {
      if (this.appliedFilters?.soundFilter) {
        return (entry.pronunciation_variants || [])
          .map(({ dialect }) => this.resultDialect(dialect));
      }
      const match = this.matchedDialect(entry);
      // A sound result proves the published match's location. Other readings
      // of the same entry need independent evidence that they match the query.
      if (match && this.appliedFilters?.searchMode === 'sound') {
        return [this.resultDialect(match)];
      }
      return [entry.usage_dialect, ...(entry.pronunciation_variants || [])
        .map(({ dialect }) => dialect)].map(this.resultDialect);
    },
    matchesResultDialect(dialect) {
      return matchesDialect(this.resultDialect(dialect), this.resultPrefix);
    },
    applyResultPrefix(prefix) {
      audioPlayer.stop();
      this.resultPrefix = prefix;
    },
    isDialectInSearchScope(dialect) {
      const dialectId = this.searchMeta?.inferred_dialect?.id || this.appliedFilters?.dialectId;
      const dialectMatch = this.appliedFilters?.dialectMatch;
      if (!dialectId || String(dialect?.id) === String(dialectId)) return true;
      const code = this.dialects.find(({ id }) => String(id) === String(dialectId))?.qualified_code;
      return dialectMatch !== 'exact' && belongsToReadingBranch(dialect, code);
    },
    resultVariants(entry) {
      const scope = this.searchMeta?.inferred_dialect?.id || this.appliedFilters?.dialectId;
      const variants = preferredReadings(entry, 0, scope, this.readingAccent);
      if (!variants.length) return [null];
      if (this.resultPrefix) {
        return variants.filter(({ dialect }) => this.matchesResultDialect(dialect));
      }
      if (this.searchMeta?.inferred_dialect
        || (scope && entry.display_writing === this.appliedFilters.keyword
        && characterLookup(this.appliedFilters))) {
        return variants.filter(({ dialect }) => this.isDialectInSearchScope(dialect));
      }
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
      if (this.caps?.hasReadingScheme || match.plan_version) {
        const plan = schemeSpelling(match.plan_romanization);
        return plan.complete ? `本调 ${plan.text}` : '方案拼音待核';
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
      const location = readingPlace(dialect, '', this.previewAccent);
      const sameDialectId = match.dialect_id
        && String(match.dialect_id) === String(headerDialect?.id);
      const sameLocation = sameDialectId
        || (location && location === readingPlace(headerDialect, '', this.previewAccent));
      const sameVariant = variant?.id && String(variant.id) === String(match.variant_id);
      const headerPlan = schemeSpelling(variant?.plan_romanization);
      const matchPlan = schemeSpelling(match.plan_romanization);
      const usesScheme = this.caps.hasReadingScheme || Boolean(match.plan_version);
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
    openRelatedSaying(item) {
      this.rememberResultPosition();
      this.openConcept(item.id, item.code);
    },
    openMeaning() {
      if (!this.directMeaning) return;
      this.rememberResultPosition();
      this.openConcept(this.directMeaning.id, this.directMeaning.code);
    },
    browseTopics() { openLexiconTopics(); },
    selectMode(mode, { submit = true } = {}) {
      if (this.searchMode === mode) return undefined;
      this.filters.soundScope = '';
      this.searchMode = mode;
      if (!this.filters.keyword.trim()) this.focusSearch = true;
      this.suggestions = [];
      this.suggestSequence += 1;
      clearTimeout(this.suggestTimer);
      const scoped = this.activeFilters > Number(this.usingSiteDefault);
      if (submit && (this.searched || this.filters.keyword.trim() || scoped)) return this.search();
      return undefined;
    },
    async initializeSiteScope(options) {
      const explicitDialect = typeof options.dialect === 'string';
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
      if (this.filters.dialectId && !explicitDialect) return;
      let code = options.dialect;
      if (!explicitDialect) {
        // A region build fixes this default at compile time. Only the
        // shared client can receive its first search scope at runtime.
        const station = compiledStation
          ? productProfile : await loadProductProfile();
        code = browsingCode.value || station.default_dialect;
      }
      if (!code || code === 'all') return;
      this.pendingSiteScope = { code, exact: options.dialect_scope === 'exact' };
      await catalog;
      this.resolveSiteScope();
      if (!explicitDialect && !browsingDialect.value && !this.dialectTouched
        && this.filters.dialectMatch === 'subtree') {
        this.stationDefaultId = this.filters.dialectId;
      }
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
    filterSounds(soundFilter) {
      if (!this.appliedFilters || (!soundFilter && !this.appliedFilters.soundFilter)) return;
      if (typeof uni.hideKeyboard === 'function') uni.hideKeyboard();
      this.search({
        filters: { ...this.appliedFilters, soundFilter },
        resultPrefix: this.resultPrefix,
      });
    },
    async lookupSelection({ initial, final, tone }) {
      const dialect = this.soundDialect;
      if (!dialect || this.lookupPending) return;
      const requestId = this.searchRequestId;
      const current = () => this.signalNotesVisible && this.isCurrentSearch(requestId)
        && dialect === this.soundDialect;
      this.lookupPending = true;
      try {
        const coverage = await loadLocalMaterials(dialect);
        if (!current()) return;
        if (coverage?.dialect?.qualified_code !== dialect
          || !coverage.packs?.pinyin?.content?.sound_rows?.length) {
          notify({ title: '当地暂无选字例表，可继续筛选词条' });
          return;
        }
        openPage(ROUTES.phonologyFilter, {
          tool: 'sounds', dialect, initial, final, tone,
        });
      } catch {
        if (current()) notify({ title: '例表暂时无法加载，请稍后重试' });
      } finally {
        this.lookupPending = false;
      }
    },
    openSoundLookup() {
      const { dialect } = this.productSwitchParams;
      const params = { tool: 'sounds', dialect: dialect === 'all' ? '' : dialect };
      openPage(ROUTES.phonologyFilter, params);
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
      const reading = (!this.resultPrefix && entry?.reading_match?.variant_id)
        || (entry && this.headwordVariants[id]?.id);
      if (reading && (entry.reading_match || this.appliedFilters?.dialectId || this.resultPrefix
        || this.appliedFilters?.soundFilter)) {
        openPage(ROUTES.entryDetail, { id, reading });
      } else goEntryDetail(id);
    },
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
        ...(filters.rawQuery && filters.rawQuery !== filters.keyword
          ? { raw_q: filters.rawQuery } : {}),
        ...(filters.implicitStationRoot && filters.dialectId ? { implicit_station_root: 1 } : {}),
        ...(filters.inferDialect === false ? { infer_dialect: 0 } : {}),
        ...(['all', 'sound'].includes(mode) && /^[a-zⁿʔ?0-9¹²³⁴⁵⁶⁷]+$/i.test(filters.keyword || '')
          ? { include_sound_options: 1 } : {}),
        ...(filters.soundFilter ? {
          sound_region: filters.soundFilter.region,
          sound_initial: filters.soundFilter.initial,
          sound_final: filters.soundFilter.final,
          sound_tone: filters.soundFilter.tone,
        } : {}),
        include_writing_index: 1,
      };
    },
    searchExample(keyword) {
      this.quickSearch(keyword);
    },
    quickSearch(keyword) {
      this.filters.keyword = keyword;
      this.selectMode('all', { submit: false });
      this.filters.soundScope = '';
      this.search();
    },
    resetAdvancedFilters() {
      this.dialectTouched = true;
      const { keyword } = this.filters;
      this.filters = { ...defaultFilters(), keyword };
      this.search();
    },
    updateFilter({ key, value }) {
      this.filters[key] = value;
    },
    clearFilterChip(key) {
      const cleared = { [key]: '' };
      if (key === 'dialectId') {
        this.clearDialect(false);
        cleared.dialectMatch = 'subtree';
      } else {
        this.filters[key] = '';
      }
      const previous = this.requestedFilters || this.appliedFilters;
      if (previous) this.search({ filters: { ...previous, ...cleared } });
    },
    closeAdvanced() {
      this.openSections = [];
      // #ifdef H5
      this.$nextTick?.(() => this.$refs.advancedToggle?.$el?.focus?.());
      // #endif
    },
    applyAdvancedFilters() {
      this.closeAdvanced();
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
    async loadCharacterPreview(requestId, filters) {
      const { keyword, dialectId } = filters;
      if (!characterLookup(filters) || !this.entries.some((entry) => (
        entry.in_writing_index && entry.display_writing === keyword
      ))) return;
      const preferred = this.readingAccent;
      const rank = preferred?.id && this.isDialectInSearchScope(preferred)
        ? preferred.id : dialectId;
      try {
        const data = await listWrittenForms(keyword, {
          view: 'readings', ...(rank ? { preferred_dialect_id: rank } : {}),
        });
        if (!this.isCurrentSearch(requestId) || data?.writing !== keyword
          || !Array.isArray(data.results)) return;
        this.characterPreview = {
          writing: keyword,
          results: data.results.filter((row) => row.writing === keyword),
          senses: indexReaderItems(data.senses),
        };
      } catch {
        // The matching search cards remain usable without the optional index.
      }
    },
    clearSearchResults() {
      this.searchMeta = null;
      this.searched = false;
      this.loading = false;
      this.errorMessage = '';
      this.entries = [];
      this.concepts = [];
      this.exampleWriting = '';
      this.revisedWritings = [];
      this.characterPreview = null;
      this.total = 0;
      this.submittedKeyword = '';
      this.appliedFilters = null;
      this.requestedFilters = null;
      rememberSearchQuery();
    },
    scrollResults({ scrollTop }) {
      const downward = scrollTop > this.searchScrollTop;
      this.searchScrollTop = scrollTop;
      if (downward && this.prefetchOnScroll) this.prefetchSecondPage();
    },
    prefetchSecondPage() {
      this.prefetchOnScroll = false;
      const filters = this.appliedFilters;
      const requestId = this.searchRequestId;
      if (!filters || !this.next || this.page !== 1 || this.loadingMore) return;
      this.smoothPages.prefetch(
        2,
        () => listEntries(this.requestParams(2, filters)),
        () => requestId === this.searchRequestId && this.searchSession()
          && writingTypeAvailable(filters.writingType),
      );
    },
    resetSearchPaging() {
      this.prefetchOnScroll = false;
      this.smoothPages.invalidate();
      this.next = null;
      this.loadingMore = false;
      this.pageFailed = false;
      this.resultPrefix = '';
    },
    refreshSearchIdentity() {
      this.searchRequestId += 1;
      this.searchSession = null;
      this.returnScrollTop = null;
      this.resetSearchPaging();
      clearTimeout(this.suggestTimer);
      this.suggestSequence += 1;
      this.suggestions = [];
      this.entries = [];
      this.concepts = [];
      this.exampleWriting = '';
      this.revisedWritings = [];
      this.characterPreview = null;
      if (this.requestedFilters) this.search({ filters: this.requestedFilters });
    },
    isCurrentSearch(requestId) {
      if (requestId !== this.searchRequestId) return false;
      if (!this.searchSession || this.searchSession()) return true;
      this.refreshSearchIdentity();
      return false;
    },
    confirmKeyword(event) {
      // BaseField forwards either the confirmed text or TDesign's enter detail.
      const value = typeof event === 'string' ? event : event?.value;
      if (typeof value === 'string') this.filters.keyword = value;
      return this.search();
    },
    async search(options) {
      this.voiceOpen = false;
      this.searchMeta = null;
      const requestId = this.searchRequestId + 1;
      this.searchRequestId = requestId;
      this.searchSession = captureSessionCheck();
      this.resetSearchPaging();
      this.resultPrefix = options?.resultPrefix || '';
      audioPlayer.stop();
      this.showRelatedSayings = false;
      const prior = this.requestedFilters || this.filters;
      const request = options?.regionOnly ? {
        ...prior,
        dialectId: this.filters.dialectId,
        dialectMatch: this.filters.dialectId ? prior.dialectMatch : 'subtree',
      } : { ...(options?.filters || this.filters) };
      if (options?.regionOnly) delete request.soundFilter;
      request.searchMode = entrySearchMode(request.searchMode || this.searchMode);
      this.requestedFilters = request;
      if (this.siteScopeReady) await this.siteScopeReady;
      // A shared link can arrive while App.onLaunch is still loading capabilities.
      if (!writingTypeAvailable(request.writingType, writingTypeOptions())) {
        await pendingSiteCapabilities();
      }
      if (!this.isCurrentSearch(requestId)) return;
      if (!writingTypeAvailable(request.writingType)) {
        if (this.filters.writingType === request.writingType) this.filters.writingType = '';
        request.writingType = '';
        notify({ title: '当前服务暂不支持此写法筛选，已移除该条件' });
        if (!request.keyword?.trim() && !activeFilterCount(request) && !this.pendingSiteScope) {
          this.clearSearchResults();
          return;
        }
      }
      this.resolveSiteScope();
      if (this.pendingSiteScope) {
        this.searched = true;
        this.searchUnavailable = false;
        this.loading = false;
        this.loadingMore = false;
        this.entries = [];
        this.concepts = [];
        this.exampleWriting = '';
        this.revisedWritings = [];
        this.characterPreview = null;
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
      this.submittedKeyword = String(request.rawQuery || request.keyword || '').trim();
      const filters = {
        ...request,
        rawQuery: this.submittedKeyword,
        implicitStationRoot: !this.dialectTouched && this.stationDefaultId === request.dialectId
          && !browsingDialect.value && request.dialectMatch === 'subtree',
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
        this.exampleWriting = '';
        this.revisedWritings = [];
        this.characterPreview = null;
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
        if (!this.isCurrentSearch(requestId)) return;
        this.searchMeta = response?.search_meta || null;
        this.entries = pageResults(response);
        this.concepts = filters.soundFilter ? [] : response?.concepts || [];
        this.exampleWriting = response?.example_writing === filters.keyword
          ? response.example_writing : '';
        this.total = Number(response?.count ?? this.entries.length);
        this.next = response?.next || null;
        this.page = 1;
        this.appliedFilters = filters;
        if (this.next) {
          // A syllable choice immediately replaces the unfiltered page.
          // Wait for downward movement before spending a request on page two.
          if (this.searchMeta?.sound_options?.length && !filters.soundFilter) {
            this.prefetchOnScroll = true;
          } else this.prefetchSecondPage();
        }
        this.revisedWritings = revisionLinks(response?.revised_writings, filters);
        this.characterPreview = null;
        this.loadCharacterPreview(requestId, filters);
        rememberSearchQuery({
          ...publicSearchShareParams(this.submittedKeyword, filters), ...this.submittedMode,
        });
        observeSharedOpen(
          pageUrl(ROUTES.search, {
            ...publicSearchShareParams(this.submittedKeyword, filters),
            ...shareMode(filters.searchMode, filters.soundScope),
          }),
        );
        trackProductEvent(PRODUCT_EVENTS.ENTRY_SEARCH, {
          surface: 'search',
          result: this.total || this.hasExample || this.revisedWritings.length ? 'success' : 'empty',
          metadata: {
            result_bucket: resultBucket(this.total),
            filter_count: activeFilterCount(filters),
          },
        });
      } catch (error) {
        if (!this.isCurrentSearch(requestId)) return;
        this.entries = [];
        this.concepts = [];
        this.exampleWriting = '';
        this.revisedWritings = [];
        this.characterPreview = null;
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
      this.prefetchOnScroll = false;
      const requestId = this.searchRequestId;
      if (!this.isCurrentSearch(requestId)) return;
      const page = this.page + 1;
      const filters = this.appliedFilters;
      // Never append an unfiltered page to results from a newer backend.
      if (!writingTypeAvailable(filters.writingType)) {
        await this.search({ filters });
        return;
      }
      this.loadingMore = true;
      this.pageFailed = false;
      try {
        const response = await this.smoothPages.take(page, () => (
          listEntries(this.requestParams(page, filters))
        ));
        if (!this.isCurrentSearch(requestId) || !response) return;
        const merged = new Map([...this.entries, ...pageResults(response)]
          .map((entry) => [String(entry.id), entry]));
        this.entries = [...merged.values()];
        this.next = response?.next || null;
        this.page = page;
      } catch (error) {
        if (this.isCurrentSearch(requestId)) this.pageFailed = true;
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
      selectBrowsingDialect(this.dialects.find((row) => String(row.id) === String(value)));
      if (this.quickDialectPicker) this.refreshRegion(value);
    },
    clearDialect(quick = true) {
      this.dialectTouched = true;
      this.filters.dialectId = '';
      selectBrowsingDialect({ qualified_code: 'all', name: '不限地区' });
      this.filters.dialectMatch = 'subtree';
      if (quick) this.refreshRegion('');
    },
    selectSiteDefaultDialect() {
      if (!this.siteDefaultDialect) return;
      this.dialectTouched = true;
      selectBrowsingDialect(null);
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
    openCharacterReadings() {
      const text = this.filters.keyword.trim();
      requestAnnotation(text);
      openPage(ROUTES.characterReadings, { text });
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

.entry-search--split { width: 100%; max-width: none; }

.entry-search__controls {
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

.entry-search__bar--voice { grid-template-columns: minmax(0, 1fr) auto auto; }

.entry-search__bar :deep(.base-field-item) {
  padding-block: 0;
}

.entry-search__active,
.entry-search__example,
.entry-search__suggestions,
.entry-search__footer {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-1);
}

.entry-search__active,
.entry-search__query-note {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}

.entry-search__prompt,
.entry-search__state,
.entry-results {
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
}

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
  padding-inline: 14px;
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

.entry-results,
.entry-search__related,
.entry-search__related-list {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  min-width: 0;
}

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

.entry-result {
  display: grid;
  min-width: 0;
  gap: var(--space-1);
  padding: var(--space-2) var(--space-3);
}

.entry-result--selected {
  background: var(--accent-subtle-color);
  box-shadow: inset 3px 0 0 var(--accent-color);
}
.search-annotate {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  cursor: pointer;
  color: var(--accent-color);
  background: var(--accent-subtle-color);
  border-radius: var(--radius-md);
  padding: var(--space-3);
  font-weight: 600;
  font-size: var(--font-size-sm);
  line-height: 1.6;
}
.search-annotate:focus-visible {
  outline: 2px solid var(--accent-color);
  outline-offset: 2px;
}
.entry-result + .entry-result {
  border-top: 1px solid var(--border-color);
}

.entry-result__content {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: var(--space-2);
  min-height: 54px;
  cursor: pointer;
}

.entry-result__example-title {
  font: 700 var(--font-size-xl)/1.4 'Box Rare Han', 'Songti SC', STSong, serif;
}
.entry-result__body,
.entry-result__content > .entry-result__location {
  grid-column: 1 / -1;
  grid-row: 2;
  overflow-wrap: anywhere;
}
.entry-result__body:empty { display: none; }
.entry-result:hover { background: var(--accent-subtle-color); }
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
  overflow-wrap: anywhere;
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

.entry-search--split { width: 100%; max-width: none; }

.entry-search__controls {
  position: sticky; top: 0; z-index: 6; padding-block: 6px 8px; margin-bottom: -4px;
  background: var(--page-color); border-bottom: 1px solid var(--border-color);
}
.search-input {
  display: grid; grid-template-columns: minmax(0, 1fr) auto; align-items: center;
  border: 1px solid var(--border-color); border-radius: 13px;
  background: var(--surface-color); min-width: 0; padding: 1px 4px; overflow: hidden;
}
.search-input:focus-within { border-color: var(--accent-color); }
.search-input :deep(.base-field-control) { border: none; }
.search-input :deep(.t-input) { padding: 6px 8px; }
.search-input :deep(.t-form__item) { margin-bottom: 0; }
.search-input :deep(.base-field) { min-width: 0; }
.entry-search__toolbar {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  gap: var(--space-1);
  align-items: center;
}
.search-mode-strip { min-width: 0; width: 100%; white-space: nowrap; }
.search-modes { display: flex; align-items: center; gap: 2px; }
.search-mode {
  flex: 1 0 auto;
  display: flex;
  align-items: center;
  justify-content: center;
  box-sizing: border-box;
  min-height: 38px;
  cursor: pointer;
  padding: 4px 8px;
  border-radius: 24px;
  font-size: var(--font-size-sm);
  color: var(--text-secondary-color);
}
@media (max-width: 899px) {
  .entry-search--split .search-mode { padding-inline: 4px; }
  .entry-search--split :deep(.shortcuts .base-button.base-button--text) {
    padding-inline: 2px;
    font-size: var(--font-size-xs);
    line-height: 1.3;
  }
}
.search-mode:hover { background: var(--accent-subtle-color); }
.search-mode--active, .search-mode--active:hover {
  background: var(--accent-color);
  color: var(--on-accent-color);
  font-weight: 650;
}
.search-mode:focus-visible { outline: 2px solid currentColor; outline-offset: -4px; }
.search-discover, .character-samples {
  display: grid;
  grid-template-columns: minmax(0,1fr);
  gap: var(--space-3);
}
.character-samples__head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  min-height: 44px;
  cursor: pointer;
  font-size: var(--font-size-sm);
  color: var(--accent-color);
}
.character-samples__head:focus-visible { outline: 2px solid var(--accent-color); }
.character-samples__title {
  font: 700 calc(var(--font-size-xl) * 1.5)/1.3 'Box Rare Han', 'Songti SC', STSong, serif;
  color: var(--text-color);
}
.character-samples {
  gap: 6px;
  background: var(--surface-color);
  padding: 14px;
  border-radius: var(--radius-lg);
}
</style>
