<template>
  <scroll-view
    v-if="rows.length > 1"
    class="reading-tabs"
    scroll-x
    :scroll-into-view="selectedId"
  >
    <view
      class="reading-tabs__row"
      role="tablist"
      :aria-label="label"
    >
      <view
        v-for="(row, index) in displayed"
        :id="tabId(index)"
        :key="row.key"
        ref="tabs"
        class="reading-tabs__item"
        role="tab"
        :aria-selected="row.key === activeKey"
        :aria-controls="panelId || undefined"
        :tabindex="row.key === activeKey ? 0 : -1"
        :aria-label="row.label"
        :title="row.label"
        @click="select(row)"
        @keydown="onKey($event, index)"
      >
        <slot :row="row">
          <view class="reading-tabs__sound">
            <view
              v-for="(unit, position) in row.units"
              :key="position"
              class="reading-tabs__unit"
            >
              <text v-if="unit.text">
                {{ unit.text }}
              </text>
              <ReadingStratumBadge
                v-if="unit.mark || unit.inferred"
                :key="row.key === activeKey ? 'active' : 'inactive'"
                :stratum="unit.mark"
                :inferred="unit.inferred"
                :passive="row.key !== activeKey"
              />
            </view>
          </view>
          <text
            v-if="row.region"
            class="reading-tabs__region"
          >
            {{ row.region }}
          </text>
        </slot>
      </view>
    </view>
  </scroll-view>
</template>

<script>
import ReadingStratumBadge from './ReadingStratumBadge.vue';
import { compareTabs } from './readingTab';

export default {
  components: { ReadingStratumBadge },
  props: {
    rows: { type: Array, required: true },
    activeKey: { type: [String, Number], default: '' },
    idPrefix: { type: String, required: true },
    label: { type: String, required: true },
    panelId: { type: String, default: '' },
  },
  emits: ['choose'],
  computed: {
    displayed() { return compareTabs(this.rows); },
    selectedId() {
      const index = this.rows.findIndex(({ key }) => key === this.activeKey);
      return index >= 0 ? this.tabId(index) : '';
    },
  },
  methods: {
    tabId(index) { return `${this.idPrefix}-${this.rows[index]?.sourceIndex ?? index}`; },
    select(row) {
      if (row.key !== this.activeKey) this.$emit('choose', row.value);
    },
    onKey(event, index) {
      const { key } = event;
      if (key === 'Enter' || key === ' ') {
        event.preventDefault();
        this.select(this.rows[index]);
        return;
      }
      const last = this.rows.length - 1;
      const destinations = {
        ArrowLeft: index > 0 ? index - 1 : last,
        ArrowRight: index < last ? index + 1 : 0,
        Home: 0,
        End: last,
      };
      const next = destinations[key];
      if (!Number.isInteger(next)) return;
      event.preventDefault();
      this.select(this.rows[next]);
      this.$nextTick(() => {
        // #ifdef H5
        const row = this.$refs.tabs?.find((tab) => (tab.$el || tab).id === this.tabId(next));
        const target = row?.$el || row;
        target?.focus?.({ preventScroll: true });
        // #endif
      });
    },
  },
};
</script>

<style scoped>
.reading-tabs {
  min-width: 0;
  width: 100%;
  border-bottom: 1px solid var(--border-color);
}
.reading-tabs__row {
  display: inline-flex;
  min-width: 100%;
  gap: 3px;
  padding: 2px;
  box-sizing: border-box;
}
.reading-tabs__item {
  flex: none;
  display: grid;
  justify-items: center;
  align-content: center;
  min-width: 45px;
  max-width: 18em;
  min-height: 44px;
  padding: 5px 10px;
  border-bottom: 2px solid transparent;
  border-radius: var(--radius-sm) var(--radius-sm) 0 0;
  box-sizing: border-box;
  color: var(--text-color);
  cursor: pointer;
  white-space: nowrap;
}
.reading-tabs__item[aria-selected="true"] {
  border-bottom-color: var(--accent-color);
  background: var(--accent-subtle-color);
}
.reading-tabs__item:focus-visible {
  outline: 2px solid var(--accent-color);
  outline-offset: -2px;
}
.reading-tabs__sound { display: flex; align-items: start; gap: 3px; max-width: 100%; }
.reading-tabs__unit {
  display: grid;
  justify-items: center;
  align-content: start;
  font-weight: 650;
  font-size: var(--font-size-sm);
  white-space: normal;
  overflow-wrap: anywhere;
}
.reading-tabs__region { color: var(--text-secondary-color); font-size: var(--font-size-xs); }
@media (hover: hover) {
  .reading-tabs__item:hover { background: var(--accent-subtle-color); }
}
</style>
