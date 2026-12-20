<template>
  <view class="suggestions">
    <text class="help">
      {{ result.label }} · 只比对声音的声母和韵母。拼音和声调来自词库，请点选想查的字词。
    </text>
    <view
      v-for="(group, index) in groups"
      :key="index"
      class="candidate"
    >
      <view class="row">
        <text class="label">
          {{ index ? '也可能' : '声音最接近' }}
        </text>
        <text class="count">
          {{ group.count }} 个候选
        </text>
      </view>
      <view class="row">
        <view
          v-for="item in group.items"
          :key="item.text"
          class="glyph"
        >
          <text
            v-if="item.pinyin"
            class="spelling"
          >
            {{ item.pinyin }}
          </text>
          <BaseButton
            variant="ghost"
            :text="item.text"
            :disabled="working"
            @click="$emit('select', item.text)"
          />
        </view>
      </view>
      <BaseButton
        v-if="group.count > limit"
        size="small"
        variant="ghost"
        :text="expanded[index] ? '收起' : '展开全部 ' + group.count + ' 个候选'"
        :aria-expanded="Boolean(expanded[index])"
        @click="expanded[index] = !expanded[index]"
      />
    </view>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import { schemeSpelling } from '@/utils/pronunciationAlignment';

export default {
  components: { BaseButton },
  props: {
    result: { type: Object, required: true },
    working: { type: Boolean, default: false },
  },
  emits: ['select'],
  data: () => ({ expanded: {}, limit: 8 }),
  computed: {
    groups() {
      return (this.result.candidates || []).map((group, index) => ({
        count: group.items.length,
        items: group.items.slice(0, this.expanded[index] ? group.items.length : this.limit)
          .map((item) => {
            const readings = (Array.isArray(item.forms) ? item.forms : [])
              .map((form) => schemeSpelling(form?.spelling));
            const labels = readings.filter((form) => form.complete).map((form) => form.text);
            return { text: item.text, pinyin: [...new Set(labels)].join(' / ') };
          }),
      }));
    },
  },
  watch: {
    result() { this.expanded = {}; },
  },
};
</script>

<style scoped>
.suggestions, .candidate, .glyph { display: grid; gap: var(--space-2); min-width: 0; }
.candidate {
  padding: var(--space-3);
  background: var(--surface-color);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
}
.row { display: flex; flex-wrap: wrap; gap: var(--space-2); align-items: end; }
.label { font-weight: 650; }
.help, .count {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
  line-height: 1.6;
}
.glyph { gap: var(--space-1); max-width: 100%; }
.spelling {
  color: var(--accent-color);
  text-align: center;
  font-size: var(--font-size-sm);
  overflow-wrap: anywhere;
}
</style>
