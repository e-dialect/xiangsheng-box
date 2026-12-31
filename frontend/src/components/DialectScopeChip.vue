<template>
  <view class="scope-control">
    <view
      role="button"
      tabindex="0"
      class="scope-choice"
      :class="{ 'scope-choice--header': compactHeader }"
      :aria-label="'切换方言范围，当前' + name"
      @tap="open"
      @keydown.enter.space.prevent="open"
    >
      <TIcon
        name="location"
        size="16px"
        :aria-hidden="true"
      />
      <text class="scope-name">
        {{ name }}
      </text>
      <view
        class="scope-chevron"
        aria-hidden="true"
      />
    </view>
    <DialectSelector
      v-if="visible"
      v-model:visible="visible"
      :dialects="dialects"
      :value="chosen?.id || ''"
      :owner-scope="owner"
      :default-dialect="station || {}"
      title="选择查词范围"
      @change="change"
    />
  </view>
</template>
<script>
import TIcon from '@tdesign/uniapp/icon/icon.vue';
import DialectSelector from '@/components/DialectSelector.vue';
import { listAllDialects } from '@/services/guantou';
import { readAppSession } from '@/services/session';
import { productProfile } from '@/services/productProfile';
import { browsingCode, browsingDialect, selectBrowsingDialect } from '@/services/dialectCapabilities';
import { findDialectByCode, naturalDialectName, readingLocation } from '@/utils/dialectTree';
import { taxonomyFor } from '@/utils/puxianTaxonomy';
import { currentRoute, openPage, ROUTES } from '@/services/navigation';
import { notify } from '@/services/feedback';

export default {
  name: 'DialectScopeChip',
  components: { DialectSelector, TIcon },
  props: {
    label: { type: String, default: '' },
    compactHeader: Boolean,
  },
  emits: ['open'],
  data() { return { visible: false, busy: false, dialects: [] }; },
  computed: {
    owner() { return readAppSession().id || 'guest'; },
    station() { return findDialectByCode(this.dialects, productProfile.default_dialect); },
    chosen() { return browsingDialect.value || this.station; },
    name() {
      if (this.busy) return '读取中…';
      if (this.label) return this.label;
      const code = browsingCode.value;
      if (!code || code === 'all') return '全部地区';
      if (this.chosen) return readingLocation(this.chosen) || this.chosen.name;
      return taxonomyFor(code) ? readingLocation({ qualified_code: code })
        : naturalDialectName(code.split('.').pop());
    },
  },
  methods: {
    async open() {
      if (this.busy) return;
      if (this.label) { this.$emit('open'); return; }
      this.busy = true;
      try {
        if (!this.dialects.length) this.dialects = await listAllDialects();
        this.visible = true;
      } catch {
        notify({ title: '没有读到方言目录，请稍后再试' });
      } finally { this.busy = false; }
    },
    change(context) {
      const dialect = context.dialect
        || this.dialects.find((row) => String(row.id) === String(context.value));
      selectBrowsingDialect(dialect || { name: '全部地区', qualified_code: 'all' });
      this.visible = false;
      if (currentRoute() !== ROUTES.search.slice(1)) {
        openPage(ROUTES.search, { dialect: browsingCode.value });
      }
    },
  },
};
</script>
<style scoped>
.scope-control { min-width: 0; }
.scope-choice {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  gap: 5px;
  max-width: 100%;
  min-height: 34px;
  padding: 0 11px;
  box-sizing: border-box;
  border-radius: 999px;
  background: var(--accent-subtle-color);
  color: var(--reading-colloquial-color, var(--accent-color));
  font-size: var(--font-size-sm);
  font-weight: 600;
  cursor: pointer;
  line-height: 1.45;
}
.scope-choice:focus-visible { outline: 2px solid var(--accent-color); outline-offset: 2px; }
.scope-name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.scope-chevron {
  flex: 0 0 6px;
  width: 6px;
  height: 6px;
  margin: 0 1px 3px 0;
  border: solid currentColor;
  border-width: 0 1.5px 1.5px 0;
  transform: rotate(45deg);
}
/* #ifdef MP-WEIXIN || MP-XHS */
@media (max-width: 520px) {
  .scope-choice--header { width: 34px; padding: 0; }
  .scope-choice--header .scope-name, .scope-choice--header .scope-chevron { display: none; }
}
/* #endif */
</style>
