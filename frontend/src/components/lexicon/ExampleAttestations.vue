<template>
  <view
    v-if="rows.length"
    class="examples"
  >
    <view
      class="examples__heading"
      role="heading"
      aria-level="2"
    >
      字例
    </view>
    <view
      v-for="row in rows"
      :key="row.key"
      class="examples__item"
    >
      <view
        class="examples__word"
        role="link"
        tabindex="0"
        :aria-label="row.label"
        @click.stop="open(row)"
        @keydown.enter.space.stop.prevent="open(row)"
      >
        <view class="examples__characters">
          <view
            v-for="(part, index) in row.parts"
            :key="index"
            class="examples__part"
            :class="{ 'examples__part--marked': part.marked }"
          >
            <text
              v-if="part.marked && row.pinyin"
              class="examples__sound"
            >
              {{ row.pinyin }}
            </text>
            <text class="examples__han">
              {{ part.text }}
            </text>
            <ReadingStratumBadge
              v-if="part.marked && row.stratum"
              class="examples__register"
              :stratum="row.stratum"
            />
          </view>
        </view>
        <text
          v-if="row.questionable"
          class="examples__arrow"
        >
          读音待核
        </text>
        <text
          class="examples__arrow"
          aria-hidden="true"
        >
          ›
        </text>
      </view>
      <view
        v-if="row.sources.length"
        class="examples__toggle"
        :aria-label="expanded === row.key ? '收起出处' : '查看出处'"
        :title="expanded === row.key ? '收起出处' : '查看出处'"
        role="button"
        tabindex="0"
        :aria-expanded="expanded === row.key"
        @click.stop="toggle(row.key)"
        @keydown.enter.space.stop.prevent="toggle(row.key)"
      >
        <TIcon
          :name="expanded === row.key ? 'book-open-filled' : 'book-open'"
          size="20px"
          aria-hidden="true"
        />
      </view>
      <view
        v-if="expanded === row.key"
        class="examples__sources"
      >
        <text
          v-for="source in row.sources"
          :key="source"
        >
          {{ source }}
        </text>
      </view>
    </view>
  </view>
</template>

<script>
import TIcon from '@tdesign/uniapp/icon/icon.vue';
import { openWrittenForm } from '@/services/lexicon';
import { hanCharacters, schemeSpelling } from '@/utils/pronunciationAlignment';
import ReadingStratumBadge from './ReadingStratumBadge.vue';

function matchedParts(writing, character, fragment) {
  if (hanCharacters(character).length !== 1 || typeof fragment !== 'string') return [];
  const parts = fragment.split(/[～~]/u);
  if (parts.length < 2 || parts.join(character) !== writing) return [];
  const output = [];
  parts.forEach((text, index) => {
    if (index) output.push({ text: character, marked: true });
    if (text) output.push({ text, marked: false });
  });
  return output;
}

export default {
  components: { ReadingStratumBadge, TIcon },
  props: {
    writing: { type: String, required: true },
    examples: { type: Array, default: () => [] },
  },
  data() { return { expanded: '' }; },
  computed: {
    rows() {
      const distinct = new Map();
      (this.examples || []).forEach((item) => {
        if (!item || item.writing !== this.writing) return;
        const parts = matchedParts(this.writing, item.character, item.fragment);
        if (!parts.length) return;
        const spelling = schemeSpelling(item.pinyin);
        const pinyin = item.status === 'reviewed' && spelling.complete && !spelling.text.includes(' ')
          ? spelling.text : '';
        const stratum = item.reading_type || '';
        const key = [item.character, pinyin, stratum, item.questionable].join('|');
        if (!distinct.has(key)) {
          distinct.set(key, {
            key,
            parts,
            pinyin,
            stratum,
            character: item.character,
            questionable: item.questionable,
            entry: item.entry_id,
            reading: item.reading_id,
            label: [this.writing, `查看「${item.character}」`, pinyin].filter(Boolean).join('，'),
            sources: [],
          });
        }
        const { sources } = distinct.get(key);
        const source = typeof item.source === 'string' ? item.source.trim() : '';
        if (source && !sources.includes(source)) sources.push(source);
      });
      return [...distinct.values()];
    },
  },
  watch: {
    writing() { this.expanded = ''; },
    examples() { this.expanded = ''; },
  },
  methods: {
    open(row) {
      openWrittenForm(row.character, { entry: row.entry, reading: row.reading });
    },
    toggle(key) { this.expanded = this.expanded === key ? '' : key; },
  },
};
</script>

<style scoped>
.examples { color: var(--text-color); min-width: 0; }
.examples__heading { font-size: var(--font-size-base); font-weight: 700; margin-bottom: 6px; }
.examples__item {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 0 12px;
  padding-block: 6px;
}
.examples__item + .examples__item { border-top: 1px solid var(--border-color); }
.examples__word, .examples__toggle {
  display: flex;
  align-items: center;
  min-height: 44px;
  cursor: pointer;
}
.examples__word { flex: 1 1 auto; flex-wrap: wrap; gap: 8px; }
.examples__characters {
  display: flex;
  align-items: baseline;
  gap: 6px;
  font: 600 var(--font-size-xl)/1.35 'Box Rare Han', 'Songti SC', STSong, SimSun, serif;
}
.examples__part {
  display: grid;
  grid-template-rows: 20px auto auto;
  align-content: center;
  align-self: flex-start;
  justify-items: center;
}
.examples__sound { grid-row: 1; }
.examples__han { grid-row: 2; }
.examples__register { grid-row: 3; }
.examples__part--marked { color: var(--accent-color); font-weight: 800; }
.examples__sound { font: 600 var(--font-size-sm)/1.4 system-ui, sans-serif; }
.examples__arrow { color: var(--text-secondary-color); }
.examples__toggle {
  min-width: 40px;
  justify-content: center;
  color: var(--accent-color);
  font-size: var(--font-size-sm);
}
.examples__sources {
  display: grid;
  gap: 2px;
  flex-basis: 100%;
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.examples__word:focus-visible, .examples__toggle:focus-visible {
  outline: 2px solid var(--accent-color);
  outline-offset: 2px;
}
</style>
