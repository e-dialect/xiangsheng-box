<template>
  <view class="voice-site">
    <view class="voice-site__current">
      <view>
        <text class="voice-site__caption">
          试听口音
        </text>
        <view class="voice-site__name">
          {{ siteName(code, label) }}
        </view>
      </view>
      <BaseButton
        size="small"
        variant="ghost"
        :disabled="disabled"
        :text="expanded ? '收起' : '换口音'"
        :aria-expanded="expanded ? 'true' : 'false'"
        @click="expanded = !expanded"
      />
    </view>
    <view
      v-if="expanded"
      class="voice-site__options"
      role="group"
      aria-label="已有试音的点位"
    >
      <BaseButton
        v-for="site in sites"
        :key="site.dialect_code"
        size="small"
        :variant="code === site.dialect_code ? 'primary' : 'ghost'"
        :text="siteName(site.dialect_code, site.label)"
        :aria-pressed="code === site.dialect_code ? 'true' : 'false'"
        @click="choose(site.dialect_code, site.label)"
      />
      <BaseButton
        size="small"
        variant="ghost"
        :text="loading ? '读取地点…' : '按地点查找'"
        :disabled="loading"
        @click="openDirectory"
      />
    </view>
    <text
      v-if="error"
      role="alert"
    >
      {{ error }}
    </text>
    <DialectSelector
      v-if="directoryOpen"
      v-model:visible="directoryOpen"
      :dialects="dialects"
      :value="selectedId"
      title="选择试听点位"
      @change="choose($event.dialect.qualified_code, $event.dialect.name)"
    />
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import DialectSelector from '@/components/DialectSelector.vue';
import { readingLocation } from '@/utils/dialectTree';
import { taxonomyFor } from '@/utils/puxianTaxonomy';
import { listAllDialects } from '@/services/guantou';

export default {
  components: { BaseButton, DialectSelector },
  props: {
    label: { type: String, required: true },
    code: { type: String, required: true },
    sites: { type: Array, required: true },
    disabled: { type: Boolean, default: false },
  },
  emits: ['change'],
  data() {
    return {
      expanded: false, directoryOpen: false, dialects: [], loading: false, error: '',
    };
  },
  computed: {
    selectedId() { return this.dialects.find((row) => row.qualified_code === this.code)?.id || ''; },
  },
  methods: {
    siteName(code, label) {
      return taxonomyFor(code)
        ? readingLocation({ qualified_code: code }, { detailed: true }) : label;
    },
    choose(code, label) {
      this.$emit('change', { code, label });
      this.expanded = false;
      this.directoryOpen = false;
      this.error = '';
    },
    async openDirectory() {
      this.loading = true;
      this.error = '';
      try {
        if (!this.dialects.length) this.dialects = await listAllDialects();
        this.directoryOpen = true;
      } catch {
        this.error = '地点目录暂时无法读取，请重试。';
      } finally {
        this.loading = false;
      }
    },
  },
};
</script>

<style scoped>
.voice-site { display: grid; gap: var(--space-2); }
.voice-site__current {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
}
.voice-site__caption { color: var(--text-secondary-color); font-size: var(--font-size-sm); }
.voice-site__name { color: var(--text-color); font-size: var(--font-size-lg); font-weight: 700; }
.voice-site__options { display: flex; flex-wrap: wrap; gap: var(--space-1); }
</style>
