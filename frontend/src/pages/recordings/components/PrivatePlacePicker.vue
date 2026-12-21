<template>
  <view class="private-place">
    <view class="private-place__actions">
      <BaseButton
        size="small"
        variant="ghost"
        :disabled="disabled"
        :text="value ? value.name : '补充村或社区（选填）'"
        :aria-expanded="String(open)"
        @click="toggle"
      />
      <BaseButton
        v-if="value"
        size="small"
        variant="ghost"
        :disabled="disabled"
        text="清除村社"
        @click="choose(null)"
      />
    </view>
    <view
      v-if="open && !disabled"
      class="private-place"
    >
      <text class="private-place__hint">
        选择即同意随本次投稿提交，仅你和获授权管理员可查看。无需定位，不存入草稿，可在录音详情撤销。
      </text>
      <BaseButton
        v-if="parent"
        size="small"
        icon="chevron-left"
        variant="ghost"
        :text="parent.name + ' · 换村社'"
        @click="load(null)"
      />
      <BaseLoading
        v-if="loading"
        text="正在读取地名"
      />
      <EmptyState
        v-else-if="error"
        title="地名暂时无法读取"
        action-text="重试"
        @action="load(parent)"
      />
      <text v-else-if="!enabled">
        暂不支持保存村社，可只选乡镇。
      </text>
      <text v-else-if="!rows.length">
        暂无下级地名。
      </text>
      <scroll-view
        v-else
        scroll-y
        class="private-place__list"
      >
        <view
          v-for="row in rows"
          :key="row.id"
          class="private-place__actions"
        >
          <BaseButton
            class="private-place__name"
            block
            :variant="value?.id === row.id ? 'primary' : 'ghost'"
            :text="row.name"
            :aria-label="'选择' + row.name"
            @click="choose(row)"
          />
          <BaseButton
            v-if="!parent && row.has_children"
            size="small"
            variant="ghost"
            text="自然村"
            :aria-label="'查看' + row.name + '下的自然村'"
            @click="load(row)"
          />
        </view>
      </scroll-view>
    </view>
  </view>
</template>
<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import { listLocalPlaces } from '@/services/recordingLocation';

export default {
  components: { BaseButton, BaseLoading, EmptyState },
  props: {
    townId: { type: Number, required: true },
    value: { type: Object, default: null },
    disabled: Boolean,
  },
  emits: ['change'],
  data: () => ({
    open: false, rows: [], parent: null, enabled: true, loading: false, error: false, version: 0,
  }),
  watch: {
    townId: 'close',
    disabled(value) { if (value) this.close(); },
  },
  beforeUnmount() { this.version += 1; },
  methods: {
    toggle() {
      if (this.open) this.close();
      else if (!this.disabled) {
        this.open = true;
        this.load(null);
      }
    },
    close() {
      this.version += 1;
      this.open = false;
      this.parent = null;
      this.rows = [];
    },
    async load(parent) {
      if (!this.open || this.disabled) return;
      this.parent = parent;
      this.rows = [];
      this.loading = true;
      this.error = false;
      this.version += 1;
      const { version } = this;
      try {
        const result = await listLocalPlaces(this.townId, parent?.id);
        if (version !== this.version) return;
        this.enabled = result.enabled;
        this.rows = result.rows;
      } catch {
        if (version === this.version) this.error = true;
      } finally {
        if (version === this.version) this.loading = false;
      }
    },
    choose(row) {
      if (this.disabled || (row && !this.rows.includes(row))) return;
      this.$emit('change', row ? {
        townId: this.townId,
        id: row.id,
        name: this.parent ? `${this.parent.name} · ${row.name}` : row.name,
      } : null);
      this.close();
    },
  },
};
</script>
<style scoped>
.private-place { display: grid; gap: var(--space-2); min-width: 0; }
.private-place__hint { font-size: var(--font-size-sm); color: var(--text-secondary-color); }
.private-place__actions {
  display: flex; align-items: center; gap: var(--space-2); flex-wrap: wrap;
}
.private-place__list { max-height: min(12rem, 40vh); }
.private-place__name { flex: 1; min-width: 0; }
</style>
