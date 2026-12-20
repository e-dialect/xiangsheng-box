<template>
  <view
    v-if="choices.length"
    class="accent-place-choices"
  >
    <view class="accent-place-choices__heading">
      <text class="accent-place-choices__title">
        {{ recording ? '按录制地点推荐口音' : place.full_name }}
      </text>
      <text class="accent-place-choices__hint">
        {{ instruction }}
      </text>
    </view>
    <view
      v-for="choice in choices"
      :key="choice.key"
      class="accent-place-choices__item"
    >
      <text class="accent-place-choices__title">
        {{ choice.label }}
      </text>
      <text
        v-if="choice.dialect_slice && choice.key !== 'unsure'"
        class="accent-place-choices__slice"
      >
        {{ choice.dialect_slice }}{{ choice.is_default ? ' · 片区默认' : '' }}
      </text>
      <text
        v-if="choice.hint"
        class="accent-place-choices__hint"
      >
        {{ choice.hint }}
      </text>
      <BaseButton
        size="small"
        :variant="choice.is_default || choices.length === 1 ? 'primary' : 'ghost'"
        :disabled="disabled || (recording && String(choice.id) === String(value))"
        :text="recording && String(choice.id) === String(value) ? '当前口音' : '选这个口音'"
        :aria-label="`选择${choice.label}`"
        @click="select(choice.code)"
      />
    </view>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import { dialectBreadcrumb, readingLocation } from '@/utils/dialectTree';
import { isZone, taxonomyFor } from '@/utils/puxianTaxonomy';

// A town may straddle two unrelated dialect groups. The town's historic
// default must never stand in for a user who explicitly chose "unsure".
function commonArea(areas, byCode) {
  if (![...byCode.keys()].some(isZone)) return undefined;
  const zones = areas.filter((area) => area.key !== 'unsure')
    .map((area) => taxonomyFor(area.dialect_leaf)?.qualified_code);
  if (!zones.length || !zones.every(Boolean)) return undefined;
  const path = zones[0].split('.');
  while (path.length >= 2) {
    const code = path.join('.');
    if (zones.every((zone) => zone === code || zone.startsWith(`${code}.`))) {
      return byCode.get(code) || null;
    }
    path.pop();
  }
  return null;
}

export default {
  components: { BaseButton },
  props: {
    place: { type: Object, required: true },
    dialects: { type: Array, default: () => [] },
    value: { type: [Number, String], default: '' },
    recording: { type: Boolean, default: false },
    disabled: { type: Boolean, default: false },
  },
  emits: ['select'],
  computed: {
    instruction() {
      if (this.recording) return '请按说话人的实际口音确认，也可以在方言点手动改选。';
      if (this.place.parentHint) return `按${this.place.parentHint}资料推荐，请确认实际口音。`;
      if (!this.place.sub_areas?.length) return '请确认这里的推荐口音。';
      return '请选你熟悉的片区。';
    },
    choices() {
      const byCode = new Map(this.dialects.map((dialect) => [dialect.qualified_code, dialect]));
      const preferred = (code) => byCode.get(taxonomyFor(code)?.qualified_code) || byCode.get(code);
      const areas = this.place.sub_areas || [];
      if (areas.length) {
        const common = commonArea(areas, byCode);
        return areas.flatMap((area) => {
          if (area.key === 'unsure' && common !== undefined) {
            return common ? [{
              ...area,
              code: common.qualified_code,
              id: common.id,
              label: `不确定 · 只选${common.qualified_code === '闽.莆仙' ? '莆仙话' : common.name}`,
              hint: '',
            }] : [];
          }
          const dialect = preferred(area.dialect_leaf);
          return dialect?.id ? [{
            ...area,
            id: dialect.id,
            code: dialect.qualified_code,
            dialect_slice: taxonomyFor(dialect)
              ? readingLocation(dialect, { detailed: true }) : area.dialect_slice,
          }] : [];
        });
      }
      const dialect = preferred(this.place.default_dialect);
      return dialect?.id ? [{
        key: 'recommendation',
        id: dialect.id,
        code: dialect.qualified_code,
        label: taxonomyFor(dialect) ? readingLocation(dialect, { detailed: true }) : dialect.name,
        dialect_slice: dialectBreadcrumb(dialect, this.dialects),
        hint: this.place.hint,
      }] : [];
    },
  },
  methods: {
    select(code) {
      if (this.disabled) return;
      const choice = this.choices.find((candidate) => candidate.code === code);
      if (!choice || (this.recording && String(choice.id) === String(this.value))) return;
      this.$emit('select', choice.code);
    },
  },
};
</script>

<style scoped>
.accent-place-choices {
  width: 100%;
  display: grid;
  gap: 14rpx;
}

.accent-place-choices__heading,
.accent-place-choices__item {
  display: grid;
  justify-items: start;
  gap: 8rpx;
}

.accent-place-choices__item {
  padding: 16rpx;
  border: 1rpx solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
}

.accent-place-choices__title {
  font-size: 27rpx;
  font-weight: 700;
}

.accent-place-choices__slice {
  color: var(--accent-color);
  font-size: 23rpx;
  line-height: 1.55;
}

.accent-place-choices__hint {
  color: var(--text-secondary-color);
  font-size: 23rpx;
  line-height: 1.55;
}
</style>
