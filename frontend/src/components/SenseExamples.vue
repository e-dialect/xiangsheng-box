<template>
  <view
    v-if="items.length"
    class="sense-examples"
    aria-label="这个义项的例句与用法"
  >
    <view
      v-if="!compact"
      class="sense-examples__heading"
    >
      这样用这个词
    </view>
    <view
      v-for="(item, index) in items"
      :key="index"
      class="sense-examples__item"
    >
      <text
        v-if="!compact || !index || (items[index - 1].type || '例句') !== (item.type || '例句')"
        class="sense-examples__label"
      >
        {{ item.type || '例句' }}
      </text>
      <ReaderText
        class="sense-examples__content"
        :text="item.content"
        :tokens="item.tokens"
        :entry-id="entryId"
        :original="item.original"
        :headword="headword"
        @lookup="$emit('lookup', $event)"
      />
      <InlinePhonetic
        v-if="item.romanization || item.ipa"
        :romanization="item.romanization"
        :ipa="item.ipa"
        source-type="muted"
        size="sm"
      />
      <ReaderText
        v-if="item.explain"
        class="sense-examples__explain"
        :text="item.explain"
        :tokens="item.explainTokens"
        :entry-id="entryId"
        @lookup="$emit('lookup', $event)"
      />
      <view
        v-if="!compact && (item.citation || item.original !== item.content)"
        class="sense-examples__meta"
      >
        <BaseButton
          v-if="item.citation"
          :text="item.citation"
          variant="ghost"
          size="small"
          @click="openSource(item.sourceId)"
        />
        <BaseButton
          v-if="item.original !== item.content"
          :text="shownOriginals.includes(index) ? '收起原文' : '看原文'"
          :aria-expanded="shownOriginals.includes(index) ? 'true' : 'false'"
          variant="ghost"
          size="small"
          @click="toggleOriginal(index)"
        />
      </view>
      <text
        v-if="shownOriginals.includes(index) && item.original !== item.content"
        class="sense-examples__original"
      >
        {{ item.original }}
      </text>
    </view>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import InlinePhonetic from '@/components/lexicon/InlinePhonetic.vue';
import ReaderText from '@/components/lexicon/ReaderText.vue';
import { openLexiconSource } from '@/services/lexicon';
import { sourceLocator, sourceTitle } from '@/utils/lexiconPresentation';

function plainText(value) {
  return typeof value === 'string' ? value.trim() : '';
}

function exampleItem(example, label = '') {
  const raw = typeof example === 'string' ? { text: example } : example;
  if (!raw || typeof raw !== 'object' || Array.isArray(raw)) return null;
  const text = plainText(raw.content) || plainText(raw.text);
  if (!text) return null;
  const original = plainText(raw.original_text) || text;
  const source = raw.source?.source;
  return {
    content: text,
    original,
    explain: plainText(raw.explain) || plainText(raw.translation) || plainText(raw.note),
    type: plainText(raw.type) || label,
    romanization: plainText(raw.romanization || raw.pinyin),
    ipa: plainText(raw.ipa),
    tokens: raw.tokens,
    explainTokens: raw.translation_tokens,
    sourceId: source?.id,
    citation: source?.id ? [sourceTitle(source.title), sourceLocator(raw.source.locator)].filter(Boolean).join(' · ') : '',
  };
}

export default {
  components: { BaseButton, InlinePhonetic, ReaderText },
  props: {
    examples: { type: Array, default: () => [] },
    compounds: { type: Array, default: () => [] },
    compact: Boolean,
    headword: { type: String, default: '' },
    entryId: { type: [Number, String], default: null },
  },
  emits: ['lookup'],
  data() { return { shownOriginals: [] }; },
  computed: {
    items() {
      return [
        ...this.examples.map((row) => exampleItem(row)),
        ...this.compounds.map((row) => exampleItem(row, '组词')),
      ].filter(Boolean);
    },
  },
  methods: {
    openSource: openLexiconSource,
    toggleOriginal(index) {
      this.shownOriginals = this.shownOriginals.includes(index)
        ? this.shownOriginals.filter((item) => item !== index) : [...this.shownOriginals, index];
    },
  },
};
</script>

<style scoped>
.sense-examples {
  display: grid;
  gap: 10px;
  margin-top: 12px;
  min-width: 0;
}
.sense-examples__heading {
  font-size: 12px;
  color: var(--text-secondary-color, #6b7280);
}
.sense-examples__item {
  border-left: 2px solid var(--border-color, #d8dee8);
  padding-left: 12px;
  display: grid;
  gap: 5px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.sense-examples__label {
  font-size: 12px;
  color: var(--text-secondary-color, #6b7280);
}
.sense-examples__content {
  line-height: 1.7;
}
.sense-examples__explain,
.sense-examples__original {
  line-height: 1.6;
  color: var(--text-secondary-color, #6b7280);
  font-size: 13px;
}
.sense-examples__original {
  white-space: pre-wrap;
}
.sense-examples__meta {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
}
.sense-examples__meta :deep(.base-button) {
  margin: 0;
  white-space: normal;
  height: auto;
  min-height: 72rpx;
}
</style>
