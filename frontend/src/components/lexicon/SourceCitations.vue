<template>
  <view
    v-if="sources.length"
    class="citations"
  >
    <view class="citation-title">
      书证
    </view>
    <view
      v-for="source in sources"
      :key="source.id + ':' + (source.regional_note || '')"
      class="citation"
    >
      <view class="citation__main">
        <BaseButton
          v-if="source.source.id"
          :text="title(source.source.title)"
          variant="ghost"
          size="small"
          @click="openSource(source.source.id)"
        />
        <text v-else>
          {{ title(source.source.title) }}
        </text>
        <text
          v-if="source.credit_note"
          class="citation__locator"
        >
          {{ source.credit_note }}
        </text>
        <text
          v-if="locator(source.locator)"
          class="citation__locator"
        >
          {{ locator(source.locator) }}
        </text>
        <text
          v-if="showHeadword && source.headword"
          class="citation__headword"
        >
          「{{ source.headword }}」
        </text>
        <text
          v-if="source.scopeLabel"
          class="citation__locator"
        >
          {{ source.scopeLabel }}
        </text>
      </view>
      <text
        v-if="note(source.regional_note)"
        class="citation__region"
      >
        原书用法 · {{ note(source.regional_note) }}
      </text>
      <view
        v-if="readerSources[source.id]?.original_text"
        class="citation__excerpt"
      >
        <BaseButton
          :text="shown.includes(source.id) ? '收起原文' : '看原文'"
          :aria-expanded="shown.includes(source.id) ? 'true' : 'false'"
          variant="ghost"
          size="small"
          @click="toggle(source.id)"
        />
        <ReaderText
          v-if="shown.includes(source.id)"
          class="citation__quote"
          :text="readerSources[source.id].original_text"
          :tokens="readerSources[source.id].tokens"
          :entry-id="entryId"
          @lookup="$emit('lookup', $event)"
        />
      </view>
    </view>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import { openLexiconSource } from '@/services/lexicon';
import { publicLexiconNote, sourceLocator, sourceTitle } from '@/utils/lexiconPresentation';
import ReaderText from './ReaderText.vue';

export default {
  components: { BaseButton, ReaderText },
  props: {
    sources: { type: Array, default: () => [] },
    showHeadword: { type: Boolean, default: false },
    readerSources: { type: Object, default: () => ({}) },
    entryId: { type: [Number, String], default: null },
  },
  emits: ['lookup'],
  data() { return { shown: [] }; },
  methods: {
    openSource: openLexiconSource,
    title: sourceTitle,
    locator: sourceLocator,
    note: publicLexiconNote,
    toggle(id) {
      this.shown = this.shown.includes(id)
        ? this.shown.filter((item) => item !== id) : [...this.shown, id];
    },
  },
};
</script>

<style scoped>
.citations {
  display: grid;
  gap: var(--space-1);
  min-width: 0;
  margin-top: var(--space-2);
}
.citation-title,
.citation__locator {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
  font-weight: 650;
}
.citation__headword {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
  overflow-wrap: anywhere;
}
.citation,
.citation__main {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1) var(--space-2);
  min-width: 0;
}
.citation__main :deep(.base-button),
.citation__excerpt > :deep(.base-button) {
  --td-button-border-width: 0px;
  --td-button-primary-outline-border-color: transparent;
  --td-button-primary-outline-active-border-color: transparent;
  --td-button-border-radius: var(--radius-sm);
  max-width: 100%;
  height: auto;
  min-height: 36px;
  font-size: 14px;
  font-weight: 500;
  margin: 0;
  padding: 2px 4px;
  background: transparent;
  white-space: normal;
  overflow-wrap: anywhere;
}
.citation__locator {
  white-space: nowrap;
}
.citation__locator,
.citation__region {
  overflow-wrap: anywhere;
}
.citation__excerpt {
  width: 100%;
  min-width: 0;
}
.citation__quote {
  margin-top: var(--space-1);
  padding-inline: var(--space-2);
  border-inline-start: 2px solid var(--border-color);
  line-height: 1.7;
}
.citation__region {
  width: 100%;
  font-size: var(--font-size-sm);
  line-height: 1.65;
}
</style>
