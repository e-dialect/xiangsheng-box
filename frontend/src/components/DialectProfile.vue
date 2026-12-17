<template>
  <view
    class="dialect-profile"
    role="region"
    aria-label="方言介绍"
  >
    <view class="dialect-profile__heading">
      <text
        class="dialect-profile__title"
        role="heading"
        aria-level="2"
      >
        方言介绍
      </text>
      <text class="dialect-profile__path">
        {{ display?.name || path }}
      </text>
    </view>
    <text
      v-if="display?.academic"
      class="dialect-profile__note"
    >
      学术分片 · {{ display.academic }}
    </text>
    <view
      v-if="loading && !sections.length"
      class="dialect-profile__note"
      role="status"
    >
      正在读取介绍…
    </view>
    <view
      v-else-if="!sections.length && !error"
      class="dialect-profile__note"
    >
      暂无方言介绍
    </view>
    <view
      v-for="section in shown"
      :key="section.key"
      class="dialect-profile__section"
    >
      <text
        v-if="section.label"
        class="dialect-profile__label"
      >
        {{ section.label }}
      </text>
      <text
        v-for="line in section.lines"
        :key="line"
        class="dialect-profile__text"
        :class="{ 'dialect-profile__note': section.secondary }"
      >
        {{ line }}
      </text>
    </view>
    <BaseButton
      v-if="long"
      size="small"
      variant="ghost"
      :text="expanded ? '收起介绍' : '展开完整介绍'"
      :aria-expanded="expanded"
      @click="expanded = !expanded"
    />
    <view
      v-if="error"
      class="dialect-profile__heading"
      role="status"
    >
      <text class="dialect-profile__note">
        方言资料暂时无法读取
      </text>
      <BaseButton
        variant="ghost"
        size="small"
        text="重试"
        @click="load"
      />
    </view>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import { dialectBreadcrumb } from '@/utils/dialectTree';
import { dialectDisplayDetail } from '@/utils/dialectDisplay';
import { dialectProfile, fetchDialectProfile } from '@/services/dialectProfile';

export default {
  components: { BaseButton },
  props: {
    dialect: { type: Object, required: true },
    catalog: { type: Object, default: null },
    compact: Boolean,
  },
  data() {
    return {
      generation: 0, profile: null, error: false, loading: false, expanded: false,
    };
  },
  computed: {
    path() { return dialectBreadcrumb(this.dialect); },
    display() { return this.profile?.display || dialectDisplayDetail(this.dialect); },
    sections() {
      const info = this.profile || dialectProfile(this.dialect, this.catalog);
      return [
        { key: 'description', lines: info.description },
        { key: 'distribution', label: '分布', lines: info.distribution },
        { key: 'features', label: '特点', lines: info.features },
        { key: 'notes', lines: info.notes, secondary: true },
        { key: 'towns', label: '关联乡镇', lines: info.towns },
        { key: 'branches', label: '下级方言点', lines: info.branches.length ? [info.branches.join('、')] : [] },
        {
          key: 'sources', label: '资料来源', lines: info.sources, secondary: true,
        },
      ].filter((section) => section.lines.length);
    },
    long() {
      return this.compact && (this.sections.length > 3
        || this.sections.flatMap((section) => section.lines).join('').length > 160);
    },
    shown() {
      if (!this.long || this.expanded) return this.sections;
      return this.sections.slice(0, 3).map((section) => {
        const text = [...section.lines.join(' · ')];
        const limit = section.key === 'description' ? 84 : 48;
        return { ...section, lines: [text.length > limit ? `${text.slice(0, limit).join('')}…` : text.join('')] };
      });
    },
  },
  watch: {
    'dialect.id': { immediate: true, handler: 'load' },
  },
  beforeUnmount() { this.generation += 1; },
  methods: {
    async load() {
      this.generation += 1;
      const { generation } = this;
      this.profile = null;
      this.error = false;
      this.loading = true;
      this.expanded = false;
      try {
        const profile = await fetchDialectProfile(this.dialect, this.catalog);
        if (generation === this.generation) this.profile = profile;
      } catch {
        if (generation === this.generation) this.error = true;
      } finally {
        if (generation === this.generation) this.loading = false;
      }
    },
  },
};
</script>

<style scoped>
.dialect-profile {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: var(--space-2);
  min-width: 0;
  padding: var(--space-3);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  color: var(--text-color);
  background: var(--surface-color);
  overflow-wrap: anywhere;
}
.dialect-profile__heading {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: var(--space-2);
  flex-wrap: wrap;
  width: 100%;
}
.dialect-profile__title { font-size: var(--font-size-lg); font-weight: 800; }
.dialect-profile__path, .dialect-profile__note {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}
.dialect-profile__label {
  display: block;
  color: var(--accent-color);
  font-size: var(--font-size-sm);
  font-weight: 700;
}
.dialect-profile__text { display: block; white-space: pre-line; line-height: 1.75; }
.dialect-profile__text + .dialect-profile__text { margin-top: var(--space-1); }
.dialect-profile__section { max-width: 100%; }
</style>
