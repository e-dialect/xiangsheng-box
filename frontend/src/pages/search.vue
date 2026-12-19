<template>
  <AppShell
    title="查词条"
    :scope-label="selectedDialectLabel"
    active="search"
    :product-switch-params="productSwitchParams"
    :restore-scroll-top="restoreScrollTop"
    @scope="openDialectPicker(true)"
    @scroll="searchScrollTop = $event.scrollTop"
    @scrolltolower="loadMore"
  >
    <view class="entry-search">
      <view class="entry-search__controls">
        <view class="entry-search__bar">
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
              @confirm="search()"
            />
            <view
              v-if="caps.hasVoiceLookup || caps.hasVoiceModel"
              class="search-mic"
              role="button"
              tabindex="0"
              aria-label="听音找字"
              title="听音找字"
              @tap="openVoice"
              @keydown.enter.space.prevent="openVoice"
            >
              <view
                class="search-mic__icon"
                aria-hidden="true"
              />
            </view>
          </view>
          <BaseButton
            block
            icon="search"
            aria-label="搜索"
            title="搜索"
            :loading="loading"
            @click="search()"
          />
        </view>
        <view class="entry-search__toolbar">
          <view
            v-for="mode in searchModes.slice(0, 3)"
            :key="mode.id"
            class="search-mode"
            :class="{ 'search-mode--active': mode.id === searchMode }"
            role="button"
            tabindex="0"
            :aria-pressed="mode.id === searchMode"
            @tap="selectMode(mode.id)"
            @keydown.enter.space.prevent="selectMode(mode.id)"
          >
            {{ mode.short }}
          </view>
          <BaseButton
            :variant="openSections.includes('advanced') ? 'primary' : 'ghost'"
            size="small"
            toolbar
            icon="filter"
            :title="advancedHeader"
            :aria-label="advancedHeader"
            :aria-expanded="openSections.includes('advanced')"
            aria-controls="entry-search-filters"
            @click="toggleSection('advanced')"
          />
          <BaseButton
            :variant="openSections.includes('tools') ? 'primary' : 'ghost'"
            size="small"
            toolbar
            icon="more"
            title="更多查找方式"
            aria-label="更多查找方式"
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
              v-for="mode in searchModes.slice(3)"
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
        <view class="filter-choice">
          <BaseButton
            variant="ghost"
            size="small"
            text="浏览集盒"
            @click="browseTopics"
          />
          <BaseButton
            variant="ghost"
            size="small"
            text="各地说法"
            @click="browseConcepts"
          />
          <BaseButton
            v-if="caps.hasAtlas"
            variant="ghost"
            size="small"
            text="方言地图"
            @click="atlas"
          />
          <BaseButton
            v-if="caps.hasCharacterReadings"
            variant="ghost"
            size="small"
            text="逐字注音"
            @click="openCharacterReadings"
          />
          <BaseButton
            v-if="caps.hasReadingScheme"
            variant="ghost"
            size="small"
            text="按音查字"
            @click="openSoundLookup"
          />
          <BaseButton
            v-if="caps.hasTtsVoices"
            variant="ghost"
            size="small"
            icon="voice-synthetic"
            text="合成"
            title="打开语音合成工具"
            aria-label="打开语音合成工具"
            @click="synthesizer"
          />
          <BaseButton
            v-if="canChooseAccent"
            variant="ghost"
            size="small"
            text="口音对比"
            @click="openAccentSettings"
          />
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
          role="button"
          tabindex="0"
          :aria-label="'地区范围，当前' + selectedDialectLabel"
          :note="selectedDialectLabel"
          arrow
          hover
          @keydown.enter.space.prevent="openDialectPicker(false)"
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
            role="button"
            tabindex="0"
            :aria-label="'写法类型，当前' + writingTypeLabel"
            :note="writingTypeLabel"
            arrow
            hover
            @keydown.enter.space.prevent="writingPickerVisible = true"
            @click="writingPickerVisible = true"
          />
          <t-cell
            title="证据来源"
            role="button"
            tabindex="0"
            :aria-label="'证据来源，当前' + sourceTypeLabel"
            :note="sourceTypeLabel"
            arrow
            hover
            @keydown.enter.space.prevent="sourcePickerVisible = true"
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

      <BaseButton
        v-if="canAnnotate && !entries.length && !directMeaning"
        variant="light"
        size="small"
        text="逐字注音与文白读 ›"
        @click="openCharacterReadings"
      />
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
        v-else-if="searched && !entries.length && !concepts.length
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
        <EmptyState
          title="没有找到匹配词条"
          description="换个写法或读音试试，也可以先录下你听到的说法。"
          action-text="录一段，让大家帮忙整理"
          @action="goRecord()"
        />
      </view>
      <view
        v-else-if="!searched"
        class="search-discover"
        data-search-state="initial"
      >
        <OfficialShelf
          compact
          :dialect="scopeCode"
        />
        <view
          v-if="!openSections.includes('tools')"
          class="search-lenses"
          role="group"
          aria-label="查词工具"
        >
          <view class="filter-choice">
            <BaseButton
              v-if="caps.hasReadingScheme"
              variant="light"
              size="small"
              text="声母 · 韵母 · 声调"
              @click="openSoundLookup"
            />
            <BaseButton
              v-if="caps.hasCharacterReadings"
              variant="light"
              size="small"
              text="逐字注音"
              @click="openCharacterReadings"
            />
            <BaseButton
              v-if="canChooseAccent"
              variant="light"
              size="small"
              text="口音对比"
              @click="openAccentSettings"
            />
            <BaseButton
              v-if="caps.hasAtlas"
              variant="light"
              size="small"
              text="方言地图"
              @click="atlas"
            />
            <BaseButton
              v-if="caps.hasTtsVoices"
              variant="light"
              size="small"
              icon="voice-synthetic"
              text="合成"
              title="打开语音合成工具"
              aria-label="打开语音合成工具"
              @click="synthesizer"
            />
            <BaseButton
              v-if="!caps.hasReadingScheme"
              variant="light"
              size="small"
              text="按读音找"
              @click="startSoundSearch"
            />
            <BaseButton
              variant="light"
              size="small"
              text="各地说法"
              @click="browseConcepts"
            />
          </view>
        </view>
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
        <view
          v-if="canAnnotate && (entries.length || directMeaning)"
          role="button"
          tabindex="0"
          class="search-annotate"
          aria-label="查看逐字本调与文白读"
          @tap="openCharacterReadings"
          @keydown.enter.space.prevent="openCharacterReadings"
        >
          逐字注音
        </view>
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
          :class="{ 'entry-result--wide': group.wide,
                    'entry-result--selected': selectedResult(group) }"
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
                :keep-aligned-row="group.keepAlignedRow"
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
        v-if="searched && !loading && !openSections.includes('tools')"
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
import { ref } from 'vue';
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
import CompactReadings from '@/components/lexicon/CompactReadings.vue';
import OfficialShelf from '@/components/collections/OfficialShelf.vue';
import { layoutState, rememberSearchQuery, paneShareMessage } from '@/services/layoutState';
import { browsingCode, selectBrowsingDialect, useDialectCapabilities } from '@/services/dialectCapabilities';
import audioPlayer from '@/services/audioPlayer';
import {
  preferredReadings, primaryAccent, refreshReadingAccent,
} from '@/utils/readingPreference';
import { currentProductName, loadProductProfile, productProfile } from '@/services/productProfile';
import {
  indexReaderItems, listWrittenForms, openConcept, openLexiconTopics, openWrittenForm,
} from '@/services/lexicon';
import { wordReadings } from '@/components/lexicon/wordPresentation';
import { isWechatMiniProgram } from '@/services/platform';
import {
  canUseSystemShare, hasShareTarget, sharePage, showWechatShareMenu, WECHAT_SHARE_IMAGE,
} from '@/services/pageShare';
import { inZone } from '@/utils/puxianTaxonomy';
import { readingPlace } from '@/utils/readingContext';
import { findDialectByCode, readingLocation } from '@/utils/dialectTree';
import { briefBookGloss } from '@/utils/lexiconPresentation';
import { CAPABILITIES, ensureCapability, isCapabilityEnabled } from '@/services/capabilities';
import { PRODUCT_EVENTS, trackProductEvent } from '@/services/productAnalytics';
import { preferVariant, selectionPriority } from '@/utils/regionalReadings';
import { readingFamilies } from '@/utils/readingFamilies';
import { entryRegisterRows, inheritReadingRegisters } from '@/utils/readingRegisterEvidence';
import ReadingIndex from './search/components/ReadingIndex.vue';
import ResultHeadword from './search/components/ResultHeadword.vue';
import ConceptPreview from './search/components/ConceptPreview.vue';

const SEARCH_MODES = [
  {
    id: 'all', short: '综合', label: '综合搜索', hint: '写法、意思或读音', placeholder: '输入写法、意思或读音',
  },
  {
    id: 'literal', short: '字面', label: '按写法找', hint: '写法', placeholder: '输入词的写法',
  },
  {
    id: 'concept', short: '概念', label: '按意思找', hint: '意思', placeholder: '输入要查的意思',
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
    ConceptPreview,
    ResultHeadword,
    ReadingIndex,
    BaseButton,
    BaseField,
    BaseLoading,
    EmptyState,
    DialectSelector,
    DailyEntry,
    TCell,
    TPicker,
    TPickerItem,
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
      showExpertFilters: false,
      entries: [],
      concepts: [],
      exampleWriting: '',
      revisedWritings: [],
      characterPreview: null,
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
          wide: length >= 3 || (length === 2 && (
            (leadReading?.plan_romanization?.length || 0) > 12
          )),
          keepAlignedRow: length >= 3 && length <= 4,
          location,
          projection,
          readingMatch,
          fallbackReading: leadReading?.base_romanization
            || leadReading?.surface_romanization || leadReading?.ipa,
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
      const count = hanCharacters(text).length;
      return this.caps.hasCharacterReadings && count >= 2 && count <= 32 && !this.hasExample
        && !this.loading && !this.entries.some((entry) => entry.display_writing === text);
    },
    hasExample() {
      return Boolean(this.exampleWriting && this.exampleWriting === this.appliedFilters?.keyword
        && !this.writingGroups.some((group) => group.label === this.exampleWriting));
    },
    extraRevisions() {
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
    characterSounds() {
      const preview = this.characterPreview;
      if (!preview || preview.writing !== this.appliedFilters?.keyword) return [];
      return wordReadings(preview.results, preview.senses, this.previewAccent).filter((sound) => (
        sound.variant?.id && this.isDialectInSearchScope(sound.dialect)
      ));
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
      if (this.appliedFilters?.dialectId && match?.entries.some((entry) => (
        entry.pronunciation_variants?.some((item) => !this.isDialectInSearchScope(item.dialect))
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
      const concepts = this.entries.flatMap((entry) => entry.concepts || []);
      [...this.concepts, ...concepts].forEach((item) => {
        const key = item.id || item.code;
        if (key && key !== this.directMeaning?.id && !related.has(key)) related.set(key, item);
      });
      return [...related.values()];
    },
    headwordSelections() {
      return Object.fromEntries(this.entries.map((entry) => {
        const variants = this.resultVariants(entry).filter(Boolean);
        const first = variants[0];
        const local = entry.reading_match || entry.revision?.questionable
          ? null : this.previewAccent;
        if (local && variants.length) {
          return [entry.id, preferVariant(entry.display_writing, variants, local)];
        }
        const useLocal = this.caps.hasReadingScheme && !entry.reading_match
          && !localAccent(first?.dialect) && this.appliedFilters?.dialectMatch !== 'exact';
        const city = useLocal && variants.find((variant) => localAccent(variant?.dialect)
          && schemeSpelling(variant.plan_romanization).complete);
        return [entry.id, first ? { source: { variant: city || first } } : null];
      }));
    },
    headwordVariants() {
      const variants = inheritReadingRegisters(
        this.entries.flatMap((entry) => entryRegisterRows(entry)),
      );
      const byVariant = new Map(variants.filter(({ variant }) => variant.id != null).map((row) => (
        [[row.entry.id, row.variant.id].join('/'), row.variant]
      )));
      return Object.fromEntries(this.entries.map(({ id }) => {
        const selected = this.headwordSelections[id]?.source.variant;
        return [id, byVariant.get([id, selected?.id].join('/')) || selected];
      }));
    },
    readingMatches() {
      return Object.fromEntries(this.entries.filter((entry) => entry.reading_match).map((entry) => (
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
    searchModeChip() {
      const soundScope = this.filters.soundScope === 'cross_accent' ? ' · 只看跨口音' : '';
      return `${this.activeSearchMode.label}${soundScope} ×`;
    },
    showDailyEntry() {
      return !layoutState.isSplitView && this.browseScopeReady && !this.pendingSiteScope
        && !this.searched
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
      clearTimeout(this.suggestTimer);
      this.suggestSequence += 1;
      this.suggestions = [];
      this.entries = [];
      this.concepts = [];
      this.exampleWriting = '';
      this.revisedWritings = [];
      this.characterPreview = null;
      this.next = null;
      if (this.requestedFilters) this.search({ filters: this.requestedFilters });
    },
    async siteScopeReady(ready) {
      await ready;
      this.browseScopeReady = true;
    },
    'filters.keyword': function suggestKeyword(value) {
      clearTimeout(this.suggestTimer);
      if (!value && this.submittedKeyword) {
        audioPlayer.stop();
        this.searchRequestId += 1;
        this.searched = false;
        this.loading = false;
        this.errorMessage = '';
        this.entries = [];
        this.concepts = [];
        this.exampleWriting = '';
        this.revisedWritings = [];
        this.characterPreview = null;
        this.next = null;
        this.submittedKeyword = '';
        this.appliedFilters = null;
        this.requestedFilters = null;
        rememberSearchQuery();
      }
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
  onHide() { audioPlayer.stop(); },
  onUnload() {
    this.searchRequestId += 1;
    audioPlayer.stop();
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
    this.siteScopeReady = this.initializeSiteScope(options);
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
    const card = paneShareMessage();
    if (card) return card;
    const { title = `查找词条｜${currentProductName()}`, query } = this.keywordShare || {};
    const path = query ? `${ROUTES.search}?${query}` : ROUTES.search;
    return { title, path, imageUrl: WECHAT_SHARE_IMAGE };
  },
  onShareTimeline() {
    const card = paneShareMessage();
    if (card) return card;
    const { title = `查找词条｜${currentProductName()}`, query = 'sharedKeyword=' } = this.keywordShare || {};
    return { title, query, imageUrl: WECHAT_SHARE_IMAGE };
  },
  // #endif
  methods: {
    openVoice() { openPage(ROUTES.voiceLookup, { dialect: this.scopeCode }); },
    atlas() { openPage(ROUTES.dialectAtlas); },
    synthesizer() { openPage(ROUTES.synthesizer); },
    openAccentSettings() {
      this.rememberResultPosition();
      const code = this.readingAccentLabel ? this.readingAccent.qualified_code : undefined;
      openPage(ROUTES.accents, { left: code });
    },
    suggestionLabel(entry) {
      const label = entryTitle(entry);
      const gloss = briefBookGloss(entry.summary, entry.book_sources);
      return gloss && gloss !== label ? `${label} · ${gloss}` : label;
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
      if (entry.reading_match?.variant_id) return Number.MAX_SAFE_INTEGER;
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
      if (!sound?.variant?.id || !this.isDialectInSearchScope(sound.dialect)) return;
      this.rememberResultPosition();
      openWrittenForm(this.appliedFilters.keyword, {
        fromList: true,
        entry: sound.entry.id,
        reading: sound.variant.id,
      });
    },
    openResult(group) {
      if (group.revision) return this.openRevision(group.revision);
      const { entry } = group;
      if (entry.in_writing_index !== true) return this.goEntryDetail(entry.id, entry);
      this.rememberResultPosition();
      return openWrittenForm(group.label, {
        fromList: true,
        entry: entry.id,
        reading: entry.reading_match?.variant_id || (this.appliedFilters?.dialectMatch === 'exact'
          ? this.headwordVariants[entry.id]?.id : undefined),
      });
    },
    isDialectInSearchScope(dialect) {
      const { dialectId, dialectMatch } = this.appliedFilters || {};
      if (!dialectId || String(dialect?.id) === String(dialectId)) return true;
      const code = this.dialects.find(({ id }) => String(id) === String(dialectId))?.qualified_code;
      return dialectMatch !== 'exact' && code && (inZone(dialect, code)
        || dialect?.qualified_code?.startsWith(`${code}.`));
    },
    resultVariants(entry) {
      const scope = this.appliedFilters?.dialectId;
      const variants = preferredReadings(entry, 0, scope, this.readingAccent);
      if (!variants.length) return [null];
      if (scope && entry.display_writing === this.appliedFilters.keyword
        && characterLookup(this.appliedFilters)) {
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
        const station = import.meta.env.VITE_BOX_STATION
          ? productProfile : await loadProductProfile();
        code = browsingCode.value || station.default_dialect;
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
      openPage(ROUTES.phonologyFilter, { tool: 'sounds', dialect: dialect === 'all' ? '' : dialect });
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
        if (requestId !== this.searchRequestId || data?.writing !== keyword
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
    async search(options) {
      const requestId = this.searchRequestId + 1;
      this.searchRequestId = requestId;
      audioPlayer.stop();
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
        if (requestId !== this.searchRequestId) return;
        this.entries = pageResults(response);
        this.concepts = response?.concepts || [];
        this.exampleWriting = response?.example_writing === filters.keyword
          ? response.example_writing : '';
        this.total = Number(response?.count ?? this.entries.length);
        this.next = response?.next || null;
        this.page = 1;
        this.appliedFilters = filters;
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
        if (requestId !== this.searchRequestId) return;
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

.entry-result--selected {
  background: var(--accent-subtle-color);
  box-shadow: inset 3px 0 0 var(--accent-color);
}
.search-annotate {
  cursor: pointer;
  color: var(--accent-color);
  font-weight: 600;
  font-size: var(--font-size-sm);
  padding-block: 8px;
}
.entry-result + .entry-result {
  border-top: 1px solid var(--border-color);
}

.entry-result__content {
  display: grid;
  grid-template-columns: minmax(36%, max-content) minmax(84px, 1fr) auto;
  align-items: center;
  gap: var(--space-2);
  min-height: 54px;
  cursor: pointer;
}

.entry-result__example-title {
  font: 700 var(--font-size-xl)/1.4 'Box Rare Han', 'Songti SC', STSong, serif;
}
.entry-result__preview { display: flex; align-items: center; }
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
.search-mic {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 44px;
  height: 44px;
  cursor: pointer;
  color: var(--accent-color);
}
.search-mic:focus-visible, .search-mode:focus-visible {
  outline: 2px solid var(--accent-color);
  outline-offset: -3px;
}
.search-mic__icon {
  width: 15px;
  height: 10px;
  border: 1.6px solid currentColor;
  border-top: 0;
  border-radius: 0 0 8px 8px;
  position: relative;
}
.search-mic__icon::before, .search-mic__icon::after {
  content: '';
  position: absolute;
  left: 50%;
  transform: translateX(-50%);
  background: currentColor;
}
.search-mic__icon::before { width: 7px; height: 12px; border-radius: 5px; top: -5px; }
.search-mic__icon::after { height: 3px; width: 1.6px; bottom: -4px; }
.entry-search__toolbar { gap: 3px; justify-content: space-between; }
.search-mode {
  cursor: pointer;
  padding: 9px 6px;
  font-size: var(--font-size-sm);
  color: var(--muted-color);
  border-bottom: 2px solid transparent;
}
.search-mode--active { color: var(--accent-color); font-weight: 700; border-color: currentColor; }
.entry-search__toolbar :deep(.base-button) { padding-inline: 8px; min-height: 32px; border: none; }
.search-discover, .search-lenses, .character-samples {
  display: grid;
  grid-template-columns: minmax(0,1fr);
  gap: var(--space-3);
}
.search-lenses { gap: 9px; }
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
