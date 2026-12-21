<template>
  <view class="reader">
    <BaseButton
      size="small"
      variant="ghost"
      :text="choosing ? '返回正文' : canSpeak ? '选词查找与合成试读' : '选词查找'"
      @click="toggle"
    />
    <text
      v-if="!choosing"
      user-select
      class="reader__body"
    >
      {{ content }}
    </text>
    <template v-else>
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
  </view>
</template>
<script>
import BaseButton from '@/components/BaseButton.vue';
import SpeechSynthesizerSheet from '@/components/lexicon/SpeechSynthesizerSheet.vue';
import { CITY_DIALECT } from '@/services/citySpeech';
import { openPage, ROUTES } from '@/services/navigation';

const PAGE = 160;
export default {
  components: { BaseButton, SpeechSynthesizerSheet },
  props: { content: { type: String, default: '' }, canSpeak: Boolean },
  data() {
    return {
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
    source() { return Array.from(this.content); },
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
  methods: {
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
.reader__letter { cursor: pointer; }
.reader__letter--selected { background: var(--accent-color); color: var(--on-accent-color); }
.reader__hint { color: var(--text-secondary-color); font-size: var(--font-size-sm); }
.reader__actions { display: flex; align-items: center; flex-wrap: wrap; gap: var(--space-2); }
</style>
