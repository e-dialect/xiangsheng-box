<template>
  <view
    v-if="choices.length || modelValue"
    class="dialect-filter"
    role="group"
    :aria-label="label"
    @keydown.esc.stop.prevent="clear"
  >
    <view
      class="dialect-filter__breadcrumbs"
      role="group"
      aria-label="当前方言范围"
    >
      <view
        v-for="crumb in breadcrumbs"
        :key="crumb.code"
        class="dialect-filter__crumb"
      >
        <text
          v-if="crumb.code"
          class="dialect-filter__separator"
          aria-hidden="true"
        >
          ›
        </text>
        <view
          v-if="crumb.code !== modelValue || !crumb.code"
          class="dialect-filter__chip"
          :class="{ 'dialect-filter__chip--active': crumb.code === modelValue }"
          role="button"
          tabindex="0"
          :data-current-dialect="crumb.code === modelValue ? 'true' : undefined"
          :aria-current="crumb.code === modelValue ? 'true' : undefined"
          :aria-label="crumb.code ? `返回${crumb.name}` : '全部方言'"
          @tap="choose(crumb.code, $event)"
          @keydown.enter.space.stop.prevent="choose(crumb.code, $event)"
        >
          {{ crumb.name }}
        </view>
        <view
          v-else
          class="dialect-filter__chip dialect-filter__chip--active"
          tabindex="-1"
          data-current-dialect="true"
          aria-current="true"
        >
          {{ crumb.name }}
        </view>
      </view>
      <view
        v-if="modelValue"
        class="dialect-filter__chip dialect-filter__clear"
        role="button"
        tabindex="0"
        aria-label="清除方言筛选"
        @tap="clear"
        @keydown.enter.space.stop.prevent="clear"
      >
        <text aria-hidden="true">
          ×
        </text>
      </view>
    </view>
    <view
      v-if="choices.length"
      class="dialect-filter__choices"
      role="group"
      aria-label="可选方言"
    >
      <view
        v-for="choice in choices"
        :key="choice.code"
        class="dialect-filter__chip"
        role="button"
        tabindex="0"
        :aria-label="choice.path"
        @tap="choose(choice.code, $event)"
        @keydown.enter.space.stop.prevent="choose(choice.code, $event)"
      >
        {{ choice.name }}<text
          v-if="choice.hasChildren"
          aria-hidden="true"
        >
          ›
        </text>
      </view>
    </view>
  </view>
</template>

<script>
import { createDialectFilterTree, matchesDialect } from '@/utils/dialectTreeAggregation';

export default {
  name: 'DialectTreeFilterBar',
  props: {
    root: { type: String, default: '' },
    modelValue: { type: String, default: '' },
    dialects: { type: Array, default: () => [] },
    catalog: { type: Array, default: () => [] },
    label: { type: String, default: '按方言筛选' },
  },
  emits: ['update:modelValue'],
  computed: {
    tree() {
      const rows = this.root ? this.dialects.filter((item) => (
        item?.qualified_code !== this.root && matchesDialect(item, this.root)
      )) : this.dialects;
      return createDialectFilterTree(rows, this.catalog);
    },
    filterView() { return this.tree.view(this.modelValue); },
    breadcrumbs() {
      return this.filterView.breadcrumbs.filter(({ code }) => !code || !this.root
        || (code !== this.root && matchesDialect(code, this.root)));
    },
    choices() { return this.filterView.choices; },
  },
  methods: {
    choose(code, event) {
      if (code === this.modelValue || event?.repeat) return;
      this.$emit('update:modelValue', code);
      // #ifdef H5
      if (event?.type === 'keydown') {
        this.$nextTick(() => this.$el?.querySelector?.('[data-current-dialect="true"]')?.focus());
      }
      // #endif
    },
    clear(event) { this.choose('', event); },
  },
};
</script>

<style scoped>
.dialect-filter,
.dialect-filter__breadcrumbs,
.dialect-filter__crumb,
.dialect-filter__choices {
  display: flex;
  align-items: center;
  gap: var(--space-1);
  min-width: 0;
}

.dialect-filter {
  flex-wrap: wrap;
  max-width: 100%;
}

.dialect-filter__breadcrumbs,
.dialect-filter__choices {
  max-width: 100%;
  overflow: auto;
}

.dialect-filter__choices {
  flex: 1 1 9rem;
}

.dialect-filter__separator {
  color: var(--text-secondary-color);
}

.dialect-filter__chip {
  box-sizing: border-box;
  flex: 0 0 auto;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  min-width: 44px;
  min-height: 44px;
  padding: 0 var(--space-2);
  border-radius: var(--radius-pill);
  background: var(--surface-subtle-color);
  color: var(--text-color);
  font-size: var(--font-size-sm);
  white-space: nowrap;
  cursor: pointer;
}

.dialect-filter__chip--active {
  background: var(--accent-color);
  color: var(--on-accent-color);
  font-weight: 600;
  cursor: default;
}

.dialect-filter__chip:focus-visible {
  outline: 2px solid currentColor;
  outline-offset: -3px;
}

.dialect-filter__clear {
  background: transparent;
}
</style>
