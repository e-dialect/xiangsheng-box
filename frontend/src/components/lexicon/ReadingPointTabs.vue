<template>
  <view
    v-if="hasBranches"
    class="point-series"
    role="group"
    :aria-label="label"
  >
    <view
      v-for="node in tree"
      :key="node.key"
      class="point-series__node"
      :class="{ 'point-series__node--nested': node.depth }"
      :style="{ marginInlineStart: node.depth * 14 + 'px' }"
    >
      <BaseButton
        v-if="node.branch"
        class="point-series__toggle"
        block
        shape="rectangle"
        variant="ghost"
        size="small"
        :aria-expanded="String(node.open)"
        :icon="node.open ? 'chevron-down' : 'chevron-right'"
        @click="expanded[node.key] = !node.open"
      >
        <text class="point-series__label">
          {{ node.label }}
        </text>
        <text class="point-series__count">
          {{ node.count }}
        </text>
      </BaseButton>
      <view
        v-else
        :id="idPrefix + '-' + node.index"
        class="point-series__item"
        :class="{ 'point-series__item--selected': node.selected }"
        role="button"
        tabindex="0"
        :aria-pressed="String(node.selected)"
        :aria-controls="panelId"
        :aria-label="node.item.label"
        @click="choose(node)"
        @keydown.enter.space.stop.prevent="choose(node)"
      >
        <UniversalLexiconRow>
          <text class="point-series__label">
            {{ node.label || node.item.region }}
          </text>
          <view
            v-for="(unit, i) in node.item.units"
            :key="i"
            class="point-series__unit"
          >
            <text>{{ unit.text }}</text>
            <ReadingStratumBadge
              v-if="unit.mark || unit.inferred"
              :stratum="unit.mark"
              :inferred="unit.inferred"
            />
          </view>
          <text aria-hidden="true">
            {{ node.selected ? '✓' : '›' }}
          </text>
        </UniversalLexiconRow>
      </view>
    </view>
  </view>
  <ReadingTabs
    v-else
    :rows="ordered"
    :active-key="activeKey"
    :id-prefix="idPrefix"
    :label="label"
    :panel-id="panelId"
    @choose="$emit('choose', $event)"
  />
</template>

<script>
import UniversalLexiconRow from '@/components/lexicon/UniversalLexiconRow.vue';
import BaseButton from '@/components/BaseButton.vue';
import readingTree from '@/utils/readingTree';
import ReadingTabs from './ReadingTabs.vue';
import ReadingStratumBadge from './ReadingStratumBadge.vue';
import { compareTabs } from './readingTab';

export default {
  components: {
    UniversalLexiconRow, BaseButton, ReadingTabs, ReadingStratumBadge,
  },
  props: {
    rows: { type: Array, required: true },
    activeKey: { type: String, default: '' },
    idPrefix: { type: String, required: true },
    panelId: { type: String, required: true },
    label: { type: String, required: true },
  },
  emits: ['choose'],
  data: () => ({ expanded: {} }),
  computed: {
    tree() {
      const rows = this.buildTree(this.expanded);
      // The unbranched view uses ReadingTabs. For a tree, ignore hidden leaves.
      if (!rows.some((node) => node.branch)) return rows;
      const leaves = rows.filter((node) => !node.branch);
      const shown = compareTabs(leaves.map((node) => node.item));
      const items = new Map(leaves.map((node, index) => [node, shown[index]]));
      return rows.map((node) => {
        const item = items.get(node);
        return !item || node.item === item ? node : { ...node, item, label: item.region };
      });
    },
    ordered() { return this.tree.map((node) => ({ ...node.item, sourceIndex: node.index })); },
    hasBranches() { return this.tree.some((node) => node.branch); },
  },
  watch: {
    activeKey() {
      // Map selection can move through several manually closed ancestors.
      if (!Object.values(this.expanded).includes(false)) return;
      this.buildTree({}).forEach((node) => {
        if (node.branch && node.selected) delete this.expanded[node.key];
      });
    },
  },
  methods: {
    buildTree(expanded) {
      return readingTree(this.rows, {
        dialect: (tab) => tab.value?.dialect || tab.value?.variant?.dialect,
        key: (tab) => tab.key,
        activeKey: this.activeKey,
        expanded,
      });
    },
    choose(node) {
      if (!node.selected) this.$emit('choose', node.item.value);
    },
  },
};
</script>

<style scoped>
.point-series { display: grid; gap: 3px; min-width: 0; }
.point-series__node--nested {
  border-inline-start: 1px solid var(--border-color);
  padding-inline-start: 6px;
}
.point-series__label { flex: 1; text-align: start; min-width: 4em; }
.point-series__count { color: var(--text-secondary-color); font-size: var(--font-size-xs); }
.point-series__item {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 5px;
  min-height: 44px;
  padding: 4px 10px;
  box-sizing: border-box;
  font-size: var(--font-size-sm);
  border-radius: var(--radius-md);
  cursor: pointer;
}
.point-series__unit { display: grid; justify-items: center; font-weight: 650; }
.point-series__item--selected {
  color: var(--accent-color);
  background: var(--accent-subtle-color);
}
.point-series__item:focus-visible { outline: 2px solid var(--accent-color); outline-offset: -2px; }
@media (hover: hover) {
  .point-series__item:hover { background: var(--accent-subtle-color); }
}
</style>
