<template>
  <view class="collection-box">
    <view
      v-if="!hideTitle || topic?.description || preset !== 'daily-expressions' || $slots.actions"
      class="collection-box__label"
      :class="{ 'collection-box__label--compact': hideTitle }"
    >
      <view class="collection-box__toolbar">
        <text
          v-if="!hideTitle"
          class="collection-box__title"
        >
          {{ title }}
        </text>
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
        <view
          v-if="$slots.actions"
          class="collection-box__actions"
        >
          <slot name="actions" />
        </view>
      </view>
      <text
        v-if="topic?.description && !(hideTitle && isKinship && activeMode === 'calculator')"
        class="collection-box__note"
      >
        {{ topic.description }}
      </text>
    </view>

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
        <view v-show="activeMode === 'calculator'">
          <KinshipPackView
            v-if="material"
            ref="calculator"
            :key="`${material.version}:${activeDialect}`"
            :material="material"
            :dialect-name="dialectName"
            :initial-concept="initialConcept"
            embedded
            @suggest="suggestKinship"
            @result-change="$emit('result-change', $event)"
          />
          <EmptyState
            v-else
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
        <EmptyState
          v-if="!visibleConcepts.length && !topic?.children?.length && !material"
          :title="submittedQuery ? '没有找到匹配的概念' : '这个集盒暂未收录概念'"
        />
        <view
          v-for="concept in visibleConcepts"
          :key="concept.id"
          class="collection-box__card"
          @click.self="openConcept(concept.id, concept.code)"
        >
          <view
            class="collection-box__heading"
            @click.self="openConcept(concept.id, concept.code)"
          >
            <text
              class="collection-box__name"
              :role="activeMode === 'list' && !isKinship ? 'link' : undefined"
              :tabindex="activeMode === 'list' && !isKinship ? 0 : undefined"
              @click="openConcept(concept.id, concept.code)"
              @keydown.enter.space.stop.prevent="openConcept(concept.id, concept.code)"
            >
              {{ concept.label }}
            </text>
            <BaseButton
              v-if="activeMode === 'list' && !isKinship"
              size="small"
              variant="ghost"
              :text="expanded[concept.id] ? '收起词条' : '展开发音卡'"
              :aria-expanded="String(Boolean(expanded[concept.id]))"
              @click="toggleExpressions(concept.id)"
            />
            <BaseButton
              v-else
              size="small"
              variant="ghost"
              text="比较各地说法"
              @click="openConcept(concept.id, concept.code)"
            />
          </view>
          <text
            v-if="concept.definition"
            class="collection-box__note"
            @click="openConcept(concept.id, concept.code)"
          >
            {{ concept.definition }}
          </text>
          <view v-if="expanded[concept.id] && activeMode === 'list' && !isKinship">
            <BaseLoading
              v-if="expanded[concept.id].loading"
              text="正在查找词条…"
            />
            <EmptyState
              v-else-if="expanded[concept.id].error"
              title="词条暂时无法读取"
              action-text="重试"
              @action="loadExpressions(concept.id)"
            />
            <EmptyState
              v-else-if="!expanded[concept.id].rows.length"
              title="暂无可展示的词条读音"
            />
            <CompactReadings
              v-if="expanded[concept.id].rows.length"
              ref="wordPlayers"
              class="collection-box__entry"
              :sounds="expressionSounds[concept.id]"
              show-targets
            />
            <BaseButton
              v-if="expanded[concept.id].next"
              size="small"
              variant="ghost"
              text="查看全部说法"
              @click="openConcept(concept.id, concept.code)"
            />
          </view>
        </view>
        <BaseButton
          v-if="nextPage"
          :text="pageFailed ? '重试加载' : '加载更多'"
          :loading="paging"
          variant="ghost"
          block
          @click="loadPage(nextPage)"
        />
      </view>
    </template>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseField from '@/components/BaseField.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import CompactReadings from '@/components/lexicon/CompactReadings.vue';
import { wordReadings } from '@/components/lexicon/wordPresentation';
import PhraseStream from '@/components/home/PhraseStream.vue';
import KinshipDirectory from '@/components/localtools/KinshipDirectory.vue';
import KinshipPackView from '@/components/localtools/KinshipPackView.vue';
import { browsingCode } from '@/services/dialectCapabilities';
import {
  getLexiconTopic, listExpressions, listLexiconTopics, openConcept, openLexiconTopics,
} from '@/services/lexicon';
import { loadLocalMaterials } from '@/services/localTools';
import {
  openPage, ROUTES,
} from '@/services/navigation';
import { contentFeedbackParams } from '@/services/contentFeedback';
import { requireAuth } from '@/services/authGuard';
import { primaryAccent } from '@/utils/readingPreference';
import { readingLocation } from '@/utils/dialectTree';

const KINSHIP_MODES = [
  { value: 'calculator', label: '关系计算器' }, { value: 'list', label: '普通列表' },
];
const TOPIC_MODES = [
  { value: 'comparison', label: '跨地概念' }, { value: 'list', label: '词条发音卡' },
];

function isWithin(code, parent) {
  return Boolean(code && parent && (code === parent || code.startsWith(`${parent}.`)));
}

export default {
  components: {
    CompactReadings,
    BaseButton,
    BaseField,
    BaseLoading,
    EmptyState,
    KinshipDirectory,
    KinshipPackView,
    PhraseStream,
  },
  props: {
    hideTitle: Boolean,
    topicId: { type: [Number, String], default: null },
    preset: { type: String, default: '' },
    mode: { type: String, default: '' },
    dialect: { type: String, default: '' },
    initialConcept: { type: String, default: '' },
  },
  emits: ['update:mode', 'metadata', 'result-change'],
  data() {
    return {
      topic: null,
      material: null,
      dialectName: '',
      resolvedDialect: '',
      kinshipError: false,
      concepts: [],
      query: '',
      submittedQuery: '',
      expanded: {},
      nextPage: null,
      generation: 0,
      loading: true,
      paging: false,
      pageFailed: false,
      error: '',
    };
  },
  computed: {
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
      return this.modes.some(({ value }) => this.mode === value) ? this.mode : this.modes[0].value;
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
        [id, wordReadings(data.rows, {}, local)]
      )));
    },
    visibleConcepts() {
      const graphCodes = new Set((this.material?.content?.nodes || []).map(
        ({ concept_code: code }) => code,
      ).filter(Boolean));
      return this.concepts.filter(({ code }) => !graphCodes.has(code));
    },
    routeKey() { return JSON.stringify([this.topicId, this.preset, this.dialect]); },
  },
  watch: {
    routeKey: { immediate: true, handler: 'load' },
    activeMode() {
      this.stopPlayback();
      this.publishMetadata();
    },
  },
  beforeUnmount() { this.generation += 1; },
  methods: {
    openConcept,
    openLexiconTopics,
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
        this.$refs.wordPlayers,
      ].flat().forEach((player) => player?.stopPlayback?.());
    },
    async load() {
      this.generation += 1;
      const { generation } = this;
      this.error = '';
      this.loading = true;
      this.topic = null;
      this.material = null;
      this.dialectName = '';
      this.resolvedDialect = '';
      this.kinshipError = false;
      this.concepts = [];
      this.expanded = {};
      this.nextPage = null;
      this.paging = false;
      this.pageFailed = false;
      try {
        if (this.topicId) await this.loadPage(1, generation);
        if (generation !== this.generation) return;
        if (this.isKinship) {
          if (this.activeDialect === 'all' && !this.topic) {
            const catalog = await listLexiconTopics(1, { roots: 1, page_size: 100 });
            if (generation !== this.generation) return;
            const roots = catalog.results || [];
            const found = roots.flatMap((row) => [row, ...(row.children || [])])
              .find((row) => row.presentation?.kind === 'kinship');
            if (found) await this.loadPage(1, generation, found.id);
          }
          if (generation === this.generation) await this.loadKinship(generation);
        }
      } catch {
        if (generation === this.generation) this.error = '集盒暂时无法读取';
      } finally {
        if (generation === this.generation) {
          this.loading = false;
          this.publishMetadata();
        }
      }
    },
    async loadKinship(generation) {
      const possible = [...new Set([
        this.activeDialect, this.topic?.presentation?.dialect, browsingCode.value,
      ].filter((code) => code && code !== 'all'))];
      const findMaterial = async ([code, ...rest]) => {
        if (!code || generation !== this.generation) return null;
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
      if (generation !== this.generation) return;
      this.material = result?.material || null;
      this.resolvedDialect = result?.dialect?.qualified_code || '';
      this.dialectName = readingLocation(result?.dialect) || result?.dialect?.name || '';
      this.kinshipError = Boolean(possible.length && !result);
    },
    search() {
      this.submittedQuery = this.query.trim().slice(0, 120);
      return this.load();
    },
    async loadPage(page, generation = this.generation, id = this.topicId || this.topic?.id) {
      if (this.paging) return;
      this.paging = true;
      this.pageFailed = false;
      try {
        const dialect = this.activeDialect === 'all' ? '' : this.activeDialect;
        const response = await getLexiconTopic(id, page, this.submittedQuery, dialect);
        if (generation !== this.generation) return;
        if (response.topic?.id == null || !Array.isArray(response.results)) {
          throw new Error('Invalid topic');
        }
        this.topic = response.topic;
        this.concepts = [...this.concepts, ...response.results];
        this.nextPage = response.next ? page + 1 : null;
      } catch (error) {
        if (generation !== this.generation) return;
        if (page === 1) throw error;
        this.pageFailed = true;
      } finally {
        if (generation === this.generation) this.paging = false;
      }
    },
    async loadExpressions(id) {
      const { generation } = this;
      const token = Symbol('concept-expressions');
      const current = {
        token, loading: true, error: false, rows: [], next: null,
      };
      this.expanded[id] = current;
      try {
        const response = await listExpressions(id, 1);
        if (generation !== this.generation || this.expanded[id]?.token !== token) return;
        this.expanded[id] = {
          token,
          loading: false,
          next: response.next,
          rows: response.results || [],
        };
      } catch {
        if (generation === this.generation && this.expanded[id]?.token === token) {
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
    suggestKinship() {
      const params = contentFeedbackParams('kinship', this.activeDialect);
      if (params && requireAuth('content_feedback', params)) openPage(ROUTES.mailSend, params);
    },
  },
};
</script>

<style scoped>
.collection-box,
.collection-box__label,
.collection-box__directory,
.collection-box__card,
.collection-box__entry {
  display: grid;
  gap: var(--space-2);
  min-width: 0;
}

.collection-box {
  gap: var(--space-3);
  width: 100%;
  max-width: 46rem;
  margin-inline: auto;
}

.collection-box__label,
.collection-box__card {
  cursor: pointer;
  padding: var(--space-3);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
  color: var(--text-color);
}

.collection-box__label { border-top: 3px solid var(--accent-color); }
.collection-box__label--compact {
  gap: var(--space-1);
  padding: var(--space-2) var(--space-3);
  border-top: 1px solid var(--border-color);
}
.collection-box__heading,
.collection-box__toolbar,
.collection-box__modes {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  min-width: 0;
  gap: var(--space-2);
}
.collection-box__search {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: var(--space-2);
}

.collection-box__heading { justify-content: space-between; }
.collection-box__toolbar {
  justify-content: flex-start;
}
.collection-box__actions { margin-inline-start: auto; }
.collection-box__toolbar :deep(.base-button) {
  margin-inline: 0;
}
.collection-box__title { font-size: var(--font-size-xl); font-weight: 750; }
.collection-box__name { font-size: var(--font-size-lg); font-weight: 650; }
.collection-box__note { color: var(--text-secondary-color); line-height: 1.6; }
.collection-box__entry { margin-top: var(--space-2); }
</style>
