<template>
  <view class="reader-text">
    <text class="reader-text__line">
      <text
        v-for="(token, index) in runs"
        :key="index"
        :class="{ 'reader-text__lookup': token.target || token.entries.length }"
        :role="lookupRole(token)"
        :tabindex="token.target || token.entries.length ? 0 : undefined"
        :aria-haspopup="!token.target && token.entries.length > 1 ? 'dialog' : undefined"
        @click.stop="lookup(token)"
        @keydown.enter.prevent="lookup(token)"
        @keydown.space.prevent="lookup(token)"
      >
        <text
          v-for="(part, partIndex) in token.parts"
          :key="partIndex"
          :class="{ 'reader-text__headword': part.highlight }"
        >
          {{ part.text }}
        </text>
      </text>
    </text>
    <TPopup
      v-if="selection"
      :visible="true"
      placement="bottom"
      @visible-change="closeIfHidden"
    >
      <view
        class="reader-picker"
        role="dialog"
        :aria-label="`选择「${selection.text}」的词条`"
        @keydown.esc.stop="selection = null"
      >
        <view class="reader-picker__heading">
          <text>「{{ selection.text }}」的词条</text>
          <BaseButton
            toolbar
            icon="close"
            title="关闭"
            aria-label="关闭"
            variant="ghost"
            size="small"
            @click="selection = null"
          />
        </view>
        <scroll-view
          scroll-y
          class="reader-picker__choices"
          :style="selection.entries.length > 3 ? { height: 'min(58vh, 650rpx)' } : {}"
        >
          <BaseButton
            v-for="entry in selection.entries"
            :key="entry.id"
            class="reader-picker__choice"
            variant="ghost"
            block
            @click="open(entry.id)"
          >
            <view class="reader-picker__label">
              <text class="reader-picker__word">
                {{ entry.writing }}
              </text>
              <text
                v-if="entry.region || entry.summary"
                class="reader-picker__summary"
              >
                {{ optionDetail(entry) }}
              </text>
            </view>
          </BaseButton>
        </scroll-view>
      </view>
    </TPopup>
  </view>
</template>

<script>
import TPopup from '@tdesign/uniapp/popup/popup.vue';
import BaseButton from '@/components/BaseButton.vue';
import { openConcept, openWrittenForm } from '@/services/lexicon';
import { goEntryDetail } from '@/services/navigation';
import { readingLocation } from '@/utils/dialectTree';

function headwordRanges(text, original, headword) {
  if (!headword || !original.includes('～') || original.split('～').join(headword) !== text) return [];
  let offset = 0;
  return original.split('～').slice(0, -1).map((part) => {
    const start = offset + part.length;
    offset = start + headword.length;
    return [start, offset];
  });
}

function splitRun(text, start, ranges) {
  const end = start + text.length;
  const parts = [];
  let cursor = start;
  ranges.forEach(([from, to]) => {
    if (from >= end || to <= start) return;
    const left = Math.max(start, from);
    const right = Math.min(end, to);
    if (cursor < left) parts.push({ text: text.slice(cursor - start, left - start) });
    parts.push({ text: text.slice(left - start, right - start), highlight: true });
    cursor = right;
  });
  if (cursor < end) parts.push({ text: text.slice(cursor - start) });
  return parts;
}

// API offsets are UTF-16 half-open intervals, as used by JavaScript strings.
function suppliedRanges(text, ranges) {
  if (!Array.isArray(ranges)) return [];
  let end = 0;
  const splitsPair = (index) => index > 0 && index < text.length
    && /[\uD800-\uDBFF]/u.test(text[index - 1]) && /[\uDC00-\uDFFF]/u.test(text[index]);
  const result = [];
  const valid = ranges.every((range) => {
    if (!range || !Number.isInteger(range.start) || !Number.isInteger(range.end)
      || range.start < end || range.end <= range.start || range.end > text.length
      || splitsPair(range.start) || splitsPair(range.end)) return false;
    result.push([range.start, range.end]);
    end = range.end;
    return true;
  });
  return valid ? result : [];
}

function lookupRole(token) {
  if (token.target || token.entries.length === 1) return 'link';
  return token.entries.length > 1 ? 'button' : undefined;
}

export default {
  components: { BaseButton, TPopup },
  props: {
    text: { type: String, default: '' },
    tokens: { type: Array, default: () => [] },
    original: { type: String, default: '' },
    headword: { type: String, default: '' },
    headwordRanges: { type: Array, default: undefined },
    entryId: { type: [Number, String], default: null },
  },
  emits: ['lookup'],
  data() { return { selection: null }; },
  computed: {
    runs() {
      let offset = 0;
      const tokens = this.tokens.map((token) => token?.text).join('') === this.text
        ? this.tokens : [{ text: this.text, entries: [] }];
      const ranges = this.headwordRanges === undefined
        ? headwordRanges(this.text, this.original, this.headword)
        : suppliedRanges(this.text, this.headwordRanges);
      return tokens.filter((token) => token?.text).map((token) => {
        const self = token.text === this.headword;
        const entries = self ? [] : (token.entries || []).filter((entry) => (
          /^[1-9][0-9]*$/.test(entry.id) && entry.writing && String(entry.id) !== String(this.entryId)
        ));
        const action = token.target;
        const example = action?.kind === 'example' && token.text === action.writing;
        const valid = !self && /^[1-9][0-9]*$/u.test(action?.id)
          && (action.kind === 'concept' || (action.kind === 'word' && entries.some((entry) => (
            String(entry.id) === String(action.id) && entry.writing === token.text
          ))));
        const parts = this.headwordRanges === undefined && token.headword
          ? [{ text: token.text, highlight: true }] : splitRun(token.text, offset, ranges);
        offset += token.text.length;
        return {
          text: token.text, entries, parts, target: valid || (!self && example) ? action : null,
        };
      });
    },
  },
  methods: {
    lookupRole,
    optionDetail(entry) {
      const region = readingLocation(entry.region);
      return [region, entry.summary].filter(Boolean).join(' · ');
    },
    lookup(token) {
      if (token.target) {
        const { kind, id, code } = token.target;
        this.$emit('lookup', id);
        if (kind === 'concept') openConcept(id, code);
        else openWrittenForm(token.text, { entry: id });
        return;
      }
      if (token.entries.length === 1) this.open(token.entries[0].id);
      else if (token.entries.length > 1) this.selection = token;
    },
    open(id) {
      this.selection = null;
      this.$emit('lookup', id);
      goEntryDetail(id);
    },
    closeIfHidden({ visible }) {
      if (!visible) this.selection = null;
    },
  },
};
</script>

<style scoped>
.reader-text,
.reader-picker__label {
  min-width: 0;
  overflow-wrap: anywhere;
}
.reader-text__line {
  white-space: pre-wrap;
}
.reader-text__lookup {
  text-decoration: underline dotted;
  text-decoration-color: var(--text-secondary-color);
  text-underline-offset: 0.18em;
  cursor: pointer;
}
.reader-text__lookup:focus-visible {
  outline: 2px solid var(--accent-color);
  outline-offset: 2px;
}
.reader-text__headword {
  color: var(--text-color);
  background: var(--accent-subtle-color);
  font-weight: 700;
}
.reader-picker {
  padding: var(--space-3);
  padding-bottom: calc(var(--space-3) + env(safe-area-inset-bottom, 0px));
  color: var(--text-color);
  background: var(--surface-color);
}
.reader-picker__heading {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: var(--space-2);
  margin-bottom: var(--space-2);
  font-weight: 700;
}
.reader-picker__choices {
  max-height: 58vh;
}
.reader-picker__choice {
  height: auto;
  min-height: 84rpx;
  margin: var(--space-1) 0;
  padding: var(--space-2);
  white-space: normal;
}
.reader-picker__choice :deep(.t-button__content) {
  width: 100%;
  min-width: 0;
}
.reader-picker__label {
  display: grid;
  gap: var(--space-1);
  color: var(--text-color);
  text-align: start;
}
.reader-picker__word {
  font-weight: 700;
}
.reader-picker__summary {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}
</style>
