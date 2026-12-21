<template>
  <view class="reader">
    <BaseButton
      size="small"
      variant="ghost"
      :text="choosing ? '返回正文' : canSpeak ? '选词查找与合成试读' : '选词查找'"
      @click="toggle"
    />
    <view
      v-if="!choosing && active"
      class="reader__body"
    >
      <view
        v-for="(part, index) in parts"
        :key="index + ':' + (part.id || '') + ':' + part.text"
        class="reader__part"
      >
        <ArticleWord
          v-if="part.kind === 'entry'"
          :entry-id="part.id"
          :label="part.text"
          :playable="playableIds.includes(part.id) && !unavailable.includes(part.id)"
          @unavailable="markUnavailable"
          @preview="preview"
        />
        <ArticleComparison
          v-else-if="part.kind === 'compare'"
          :ids="part.ids"
          :unavailable="unavailable"
          @unavailable="markUnavailable"
          @preview="preview"
        />
        <BaseButton
          v-else-if="part.kind === 'concept'"
          size="small"
          variant="text"
          :text="'查概念 · ' + part.text"
          @click="concept(part.text)"
        />
        <ExternalVideoCard
          v-else-if="part.kind === 'video' && publicArticle"
          :bvid="part.id"
        />
        <text
          v-else
          user-select
        >
          {{ part.text }}
        </text>
      </view>
    </view>
    <template v-else-if="choosing && active">
      <text class="reader__hint">
        点选词语的首尾两个字，查单字只需点一次。
      </text>
      <view class="reader__body">
        <text
          v-for="(letter, index) in letters"
          :key="index"
          class="reader__letter"
          :class="{ 'reader__letter--selected': index >= first && index <= last }"
          @tap="choose(index)"
        >
          {{ letter }}
        </text>
      </view>
      <view
        v-if="pages > 1"
        class="reader__actions"
      >
        <BaseButton
          size="small"
          variant="ghost"
          text="上一段"
          :disabled="page < 2"
          @click="move(-1)"
        />
        <text>{{ page }} / {{ pages }}</text>
        <BaseButton
          size="small"
          variant="ghost"
          text="下一段"
          :disabled="page >= pages"
          @click="move(1)"
        />
      </view>
      <view class="reader__actions">
        <BaseButton
          size="small"
          text="查所选字词"
          :disabled="!searchable"
          @click="lookup"
        />
        <BaseButton
          v-if="canSpeak && speakable && speechAvailable"
          size="small"
          variant="ghost"
          icon="voice-synthetic"
          shape="circle"
          title="合成试读"
          aria-label="合成试读"
          @click="speech = true"
        />
      </view>
      <SpeechSynthesizerSheet
        v-model:visible="speech"
        :probe="canSpeak && speakable"
        :text="selection"
        :dialect-code="city"
        @availability="speechAvailable = $event"
      />
    </template>
    <TPopup
      v-if="previewOpen && active"
      :visible="previewOpen"
      placement="bottom"
      @visible-change="!$event.visible && closePreview()"
    >
      <view
        class="reader__preview"
        role="dialog"
        aria-label="词条速览"
      >
        <text>{{ previewRow ? entryTitle(previewRow) : previewMessage }}</text>
        <text v-if="previewRow">
          {{ previewRow.summary }}
        </text>
        <BaseButton
          v-if="previewRow"
          text="打开词条"
          @click="openPreviewEntry"
        />
        <BaseButton
          text="返回正文"
          variant="ghost"
          @click="closePreview"
        />
      </view>
    </TPopup>
  </view>
</template>
<script>
import TPopup from '@tdesign/uniapp/popup/popup.vue';
import {
  articleClipCandidate, articleParts, playableArticleWords, publicArticleEntry,
} from '@/services/articleReferences';
import { entryTitle } from '@/services/entryRecording';
import BaseButton from '@/components/BaseButton.vue';
import SpeechSynthesizerSheet from '@/components/lexicon/SpeechSynthesizerSheet.vue';
import { CITY_DIALECT } from '@/services/citySpeech';
import { goEntryDetail, openPage, ROUTES } from '@/services/navigation';
import ExternalVideoCard from './ExternalVideoCard.vue';
import ArticleComparison from './ArticleComparison.vue';
import ArticleWord from './ArticleWord.vue';

const PAGE = 160;
export default {
  components: {
    ArticleWord, ArticleComparison, ExternalVideoCard, BaseButton, SpeechSynthesizerSheet, TPopup,
  },
  props: {
    active: { type: Boolean, default: true },
    content: { type: String, default: '' },
    publicArticle: Boolean,
    canSpeak: Boolean,
  },
  data() {
    return {
      playableIds: [],
      unavailable: [],
      availabilityRequest: 0,
      previewRow: null,
      previewOpen: false,
      previewRequest: 0,
      previewMessage: '',
      page: 1,
      start: -1,
      end: -1,
      choosing: false,
      speech: false,
      speechAvailable: false,
      city: CITY_DIALECT,
    };
  },
  computed: {
    parts() { return articleParts(this.content); },
    inlineIds() {
      if (!this.active || this.choosing) return [];
      return this.parts.filter((part) => part.kind === 'entry').map((part) => part.id);
    },
    source() { return Array.from(this.parts.map((part) => part.text).join('')); },
    pages() { return Math.ceil(this.source.length / PAGE); },
    letters() { return this.source.slice((this.page - 1) * PAGE, this.page * PAGE); },
    first() { return this.end < 0 ? this.start : Math.min(this.start, this.end); },
    last() { return Math.max(this.start, this.end); },
    selection() {
      return this.first < 0 ? '' : this.letters.slice(this.first, this.last + 1).join('').trim();
    },
    searchable() { return Boolean(this.selection && this.selection.length <= 120); },
    speakable() { return /^[\u3400-\u9fff〇]+$/u.test(this.selection); },
  },
  watch: {
    inlineIds: {
      immediate: true,
      async handler(ids) {
        this.availabilityRequest += 1;
        const request = this.availabilityRequest;
        this.playableIds = [];
        this.unavailable = [];
        this.closePreview();
        const playable = await playableArticleWords(ids);
        if (request === this.availabilityRequest) {
          this.playableIds = [...new Set([...this.playableIds, ...playable])];
        }
      },
    },
  },
  beforeUnmount() {
    this.availabilityRequest += 1;
    this.previewRequest += 1;
  },
  methods: {
    entryTitle,
    markUnavailable(id) {
      if (!this.unavailable.includes(id)) this.unavailable.push(id);
    },
    async preview(id) {
      this.previewRequest += 1;
      const request = this.previewRequest;
      this.previewOpen = true;
      this.previewMessage = '正在读取词条…';
      this.previewRow = null;
      try {
        const row = await publicArticleEntry(id);
        if (request !== this.previewRequest) return;
        this.previewRow = row;
        if (articleClipCandidate(row)) {
          this.unavailable = this.unavailable.filter((value) => value !== id);
          if (!this.playableIds.includes(id)) this.playableIds.push(id);
        } else this.markUnavailable(id);
      } catch {
        if (request === this.previewRequest) {
          this.markUnavailable(id);
          this.previewMessage = '词条暂不可用';
        }
      }
    },
    closePreview() { this.previewOpen = false; this.previewRequest += 1; },
    openPreviewEntry() {
      const id = this.previewRow?.id;
      this.closePreview();
      if (id) goEntryDetail(id);
    },
    concept(keywords) { openPage(ROUTES.search, { keywords, mode: 'concept' }); },
    choose(index) {
      this.speech = false;
      if (this.start >= 0 && this.end < 0) this.end = index;
      else { this.start = index; this.end = -1; }
    },
    move(by) { this.page += by; this.start = -1; this.end = -1; this.speech = false; },
    toggle() { this.choosing = !this.choosing; this.move(0); },
    lookup() { if (this.searchable) openPage(ROUTES.search, { keywords: this.selection }); },
  },
};
</script>
<style scoped>
.reader { display: grid; min-width: 0; gap: var(--space-3); }
.reader__body { white-space: pre-wrap; overflow-wrap: anywhere;
  font-size: var(--font-size-lg); line-height: 2; }
.reader__preview { display: grid; gap: var(--space-3); padding: var(--space-4); }
.reader__part { display: inline; }
.reader__letter { cursor: pointer; }
.reader__letter--selected { background: var(--accent-color); color: var(--on-accent-color); }
.reader__hint { color: var(--text-secondary-color); font-size: var(--font-size-sm); }
.reader__actions { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-2); }
</style>
