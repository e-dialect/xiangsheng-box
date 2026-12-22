<template>
  <!-- #ifdef H5 -->
  <Teleport
    :to="dockTarget || 'body'"
    :disabled="!dockTarget"
  >
    <!-- #endif -->
    <view
      id="entry-search-filters"
      class="filter-stack pro-drawer"
      :class="{ 'pro-drawer--docked': dockTarget }"
      aria-label="筛选条件"
      @keydown.esc.stop.prevent="$emit('close')"
    >
      <BaseButton
        ref="dismiss"
        size="small"
        variant="ghost"
        text="收起专业音系"
        @click="$emit('close')"
      />
      <t-picker
        :visible="writingPickerVisible"
        :value="[filters.writingType]"
        title="选择写法类型"
        @change="onWritingTypeChange"
        @close="writingPickerVisible = false"
      >
        <t-picker-item :options="writingTypes" />
      </t-picker>

      <t-picker
        :visible="sourcePickerVisible"
        :value="[filters.sourceType]"
        title="选择证据来源"
        @change="onSourceTypeChange"
        @close="sourcePickerVisible = false"
      >
        <t-picker-item :options="sourceTypes" />
      </t-picker>

      <view
        class="search-lenses"
        role="group"
        aria-label="音系工具"
      >
        <view class="filter-choice">
          <BaseButton
            v-if="caps.hasReadingScheme"
            variant="light"
            size="small"
            text="按声韵调找字"
            @click="$emit('sound')"
          />
          <BaseButton
            v-if="caps.hasCharacterReadings"
            variant="light"
            size="small"
            text="多字逐字注音"
            @click="$emit('readings')"
          />
          <BaseButton
            v-if="caps.hasAccents"
            variant="light"
            size="small"
            text="两地口音对比"
            @click="$emit('accent')"
          />
          <BaseButton
            v-if="caps.hasTtsVoices"
            variant="light"
            size="small"
            icon="voice-synthetic"
            text="合成"
            title="打开语音合成工具"
            aria-label="打开语音合成工具"
            @click="$emit('synth')"
          />
        </view>
      </view>
      <view
        v-if="activeFilters"
        class="filter-stack__summary"
      >
        <text>已选 {{ activeFilters }} 项条件</text>
        <BaseButton
          size="extra-small"
          variant="ghost"
          text="清空筛选"
          @click="$emit('reset')"
        />
      </view>
      <t-cell
        title="地区范围"
        role="button"
        tabindex="0"
        :aria-label="'地区范围，当前' + selectedDialectLabel"
        :note="selectedDialectLabel"
        arrow
        hover
        @keydown.enter.space.prevent="$emit('region')"
        @click="$emit('region')"
      />
      <BaseLoading
        v-if="dialectsLoading"
        text="正在读取地区列表…"
      />
      <EmptyState
        v-else-if="dialectsError"
        :title="dialectsError"
        description="仍可先按写法、意思或读音查词；已选的筛选条件会保留。"
        action-text="重新加载地区"
        @action="$emit('reload')"
      />
      <view
        v-if="filters.dialectId || hasPendingScope || hasSiteDefault"
        class="filter-choice"
      >
        <BaseButton
          v-if="filters.dialectId"
          size="small"
          :variant="filters.dialectMatch === 'subtree' ? 'primary' : 'ghost'"
          text="包含下级地区"
          @click="updateFilter('dialectMatch', 'subtree')"
        />
        <BaseButton
          v-if="filters.dialectId"
          size="small"
          :variant="filters.dialectMatch === 'exact' ? 'primary' : 'ghost'"
          text="仅这个范围"
          @click="updateFilter('dialectMatch', 'exact')"
        />
        <BaseButton
          v-if="filters.dialectId || hasPendingScope"
          size="small"
          variant="ghost"
          text="不限地区"
          @click="$emit('clear-region')"
        />
        <BaseButton
          v-if="hasSiteDefault && !usingSiteDefault"
          size="small"
          variant="ghost"
          text="使用本站默认"
          @click="$emit('default-region')"
        />
      </view>

      <view class="filter-group">
        <text class="filter-group__label">
          录音状态
        </text>
        <view class="filter-choice">
          <BaseButton
            v-for="item in audioOptions"
            :key="item.label"
            size="small"
            :variant="filters.hasRecording === item.value ? 'primary' : 'ghost'"
            :text="item.label"
            @click="updateFilter('hasRecording', item.value)"
          />
        </view>
      </view>

      <BaseButton
        variant="ghost"
        size="small"
        text="更多筛选条件"
        :aria-expanded="showExpertFilters"
        aria-controls="entry-search-expert-filters"
        @click="showExpertFilters = !showExpertFilters"
      />
      <view
        v-if="showExpertFilters"
        id="entry-search-expert-filters"
        class="filter-stack filter-stack__extra"
      >
        <view class="filter-group">
          <text class="filter-group__label">
            整理状态
          </text>
          <view class="filter-choice">
            <BaseButton
              v-for="item in statusOptions"
              :key="item.value"
              size="small"
              :variant="filters.status === item.value ? 'primary' : 'ghost'"
              :text="item.label"
              @click="updateFilter('status', item.value)"
            />
          </view>
        </view>

        <t-cell
          title="写法类型"
          role="button"
          tabindex="0"
          :aria-label="'写法类型，当前' + writingTypeLabel"
          :note="writingTypeLabel"
          arrow
          hover
          @keydown.enter.space.prevent="writingPickerVisible = true"
          @click="writingPickerVisible = true"
        />
        <t-cell
          title="证据来源"
          role="button"
          tabindex="0"
          :aria-label="'证据来源，当前' + sourceTypeLabel"
          :note="sourceTypeLabel"
          arrow
          hover
          @keydown.enter.space.prevent="sourcePickerVisible = true"
          @click="sourcePickerVisible = true"
        />

        <BaseField
          :model-value="filters.ipa"
          name="ipa"
          label="IPA"
          placeholder="输入完整或部分 IPA"
          @update:model-value="updateFilter('ipa', $event)"
        />
        <BaseField
          :model-value="filters.romanization"
          name="romanization"
          label="罗马字"
          placeholder="输入真实记录的罗马字"
          @update:model-value="updateFilter('romanization', $event)"
        />
        <BaseField
          :model-value="filters.source"
          name="source"
          label="来源"
          placeholder="方言志、田野记录或贡献说明"
          @update:model-value="updateFilter('source', $event)"
        />
        <BaseField
          :model-value="filters.concept"
          name="concept"
          label="词义索引代码"
          placeholder="例如 WALK"
          @update:model-value="updateFilter('concept', $event)"
        />
      </view>
      <BaseButton
        block
        text="应用筛选"
        :loading="loading"
        @click="$emit('apply')"
      />
    </view>
    <!-- #ifdef H5 -->
  </Teleport>
  <!-- #endif -->
</template>

<script>
import TCell from '@tdesign/uniapp/cell/cell.vue';
import TPicker from '@tdesign/uniapp/picker/picker.vue';
import TPickerItem from '@tdesign/uniapp/picker-item/picker-item.vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseField from '@/components/BaseField.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import { SOURCE_TYPES } from '@/services/publicSearchFilters';

export default {
  components: {
    BaseButton, BaseField, BaseLoading, EmptyState, TCell, TPicker, TPickerItem,
  },
  props: {
    filters: { type: Object, required: true },
    writingTypes: { type: Array, required: true },
    caps: { type: Object, required: true },
    dockTarget: { type: Object, default: null },
    selectedDialectLabel: { type: String, required: true },
    dialectsLoading: Boolean,
    dialectsError: { type: String, default: '' },
    hasPendingScope: Boolean,
    hasSiteDefault: Boolean,
    usingSiteDefault: Boolean,
    activeFilters: { type: Number, required: true },
    loading: Boolean,
    audioOptions: { type: Array, required: true },
    statusOptions: { type: Array, required: true },
  },
  emits: [
    'close', 'update-filter', 'sound', 'readings', 'accent', 'synth', 'reset',
    'region', 'clear-region', 'default-region', 'reload', 'apply',
  ],
  data() {
    return {
      sourceTypes: SOURCE_TYPES,
      writingPickerVisible: false,
      sourcePickerVisible: false,
      showExpertFilters: false,
    };
  },
  computed: {
    writingTypeLabel() {
      return this.writingTypes.find((item) => item.value === this.filters.writingType)?.label || '不限';
    },
    sourceTypeLabel() {
      return SOURCE_TYPES.find((item) => item.value === this.filters.sourceType)?.label || '不限';
    },
  },
  mounted() {
    // #ifdef H5
    this.$refs.dismiss?.$el?.focus?.();
    // #endif
  },
  methods: {
    updateFilter(key, value) {
      this.$emit('update-filter', { key, value });
    },
    onWritingTypeChange(context = {}) {
      this.updateFilter('writingType', context.value?.[0] || '');
      this.writingPickerVisible = false;
    },
    onSourceTypeChange(context = {}) {
      this.updateFilter('sourceType', context.value?.[0] || '');
      this.sourcePickerVisible = false;
    },
  },
};
</script>

<style scoped>
.pro-drawer, .filter-stack__extra, .filter-group {
  display: grid;
  min-width: 0;
  gap: var(--space-2);
}
.pro-drawer {
  padding: var(--space-3);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
}
.filter-choice, .filter-stack__summary {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-1);
}
.filter-stack__summary {
  justify-content: space-between;
}
.filter-stack__summary, .filter-group__label {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}
/* #ifdef H5 */
.pro-drawer--docked {
  height: 100%;
  box-sizing: border-box;
  overflow-y: auto;
  align-content: start;
  padding: clamp(1rem, 3vw, 2.5rem);
}
:global(.split__detail:has(> .pro-drawer--docked) > :not(.pro-drawer--docked)) {
  display: none;
}
/* #endif */
</style>
