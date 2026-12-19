<template>
  <view class="region-compare">
    <BaseButton
      class="region-compare__toggle"
      variant="ghost"
      size="small"
      :text="expanded ? '收起对比' : '对比其他地区'"
      :aria-expanded="expanded ? 'true' : 'false'"
      @click="toggle"
    />
    <view
      v-if="expanded"
      class="region-compare__content"
    >
      <BaseLoading
        v-if="loading"
        text="正在查找可对照的地区读音…"
      />
      <EmptyState
        v-else-if="error"
        title="地区口音暂时无法读取"
        action-text="重试"
        @action="loadRegions"
      />
      <EmptyState
        v-else-if="!regions.length"
        title="暂时没有其他地区已核定的公开读音"
      />
      <template v-else>
        <view
          class="region-compare__choices"
          role="group"
          aria-label="选择对照地区"
        >
          <BaseButton
            v-for="item in regions"
            :key="item.region.qualified_code"
            size="small"
            :variant="selectedRegion === item.region.qualified_code ? 'primary' : 'ghost'"
            :text="regionLabel(item)"
            :aria-pressed="selectedRegion === item.region.qualified_code ? 'true' : 'false'"
            @click="selectRegion(item.region.qualified_code)"
          />
        </view>
        <BaseLoading
          v-if="loadingReadings"
          text="正在读取该地区的公开读音…"
        />
        <EmptyState
          v-else-if="readingError"
          title="该地区读音暂时无法读取"
          description="可以重新选择地区或重试。"
          action-text="重试"
          @action="selectRegion(selectedRegion)"
        />
        <EmptyState
          v-else-if="selectedRegion && !dialects.length"
          title="该地区暂时没有可对照的读音"
        />
        <view
          v-for="group in dialects"
          :key="group.dialect.qualified_code"
          class="region-compare__dialect"
        >
          <text class="region-compare__dialect-title">
            {{ group.dialect.path_names.join(' · ') }}
          </text>
          <view
            v-for="(reading, index) in group.readings"
            :key="`${group.dialect.qualified_code}:${index}`"
            class="region-compare__reading"
          >
            <text
              v-if="reading.writings.length"
              class="region-compare__writing"
            >
              {{ reading.writings.join('、') }}
            </text>
            <PronunciationForms
              :variant="reading"
              outside-station
              :writing="reading.writings.length === 1 ? reading.writings[0] : ''"
            />
          </view>
        </view>
        <text
          v-if="selectedRegion && dialects.length"
          class="region-compare__contribution"
        >
          想补充当地读音，可切换到该地区站点，打开对应词条后使用站点已有的录音或反馈入口；提交操作仍按该站点权限校验。
        </text>
      </template>
    </view>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import PronunciationForms from '@/components/PronunciationForms.vue';
import { compareConceptRegions } from '@/services/lexicon';
import { soundKey } from './conceptExpressionGroups';

const validId = (value) => /^[1-9][0-9]*$/.test(String(value || ''));

export default {
  components: {
    BaseButton, BaseLoading, EmptyState, PronunciationForms,
  },
  props: {
    initiallyExpanded: { type: Boolean, default: false },
    conceptId: { type: [Number, String], required: true },
  },
  emits: ['change'],
  data() {
    return {
      expanded: false,
      loading: false,
      loadingReadings: false,
      error: false,
      readingError: false,
      regions: [],
      selectedRegion: '',
      dialects: [],
      requestId: 0,
    };
  },
  mounted() {
    if (this.initiallyExpanded) this.toggle();
  },
  methods: {
    regionLabel(item) {
      const name = item.region.path_names?.join(' · ') || item.region.name;
      return `${name} · ${item.reading_count}`;
    },
    toggle() {
      this.expanded = !this.expanded;
      this.$emit('change', this.expanded);
      if (this.expanded && !this.regions.length && !this.error) this.loadRegions();
    },
    async loadRegions() {
      if (!validId(this.conceptId) || this.loading) return;
      this.requestId += 1;
      const { requestId } = this;
      this.loading = true;
      this.error = false;
      this.regions = [];
      this.selectedRegion = '';
      this.dialects = [];
      try {
        const result = await compareConceptRegions(this.conceptId);
        if (requestId !== this.requestId) return;
        this.regions = result.regions || [];
      } catch {
        if (requestId === this.requestId) this.error = true;
      } finally {
        if (requestId === this.requestId) this.loading = false;
      }
    },
    async selectRegion(region) {
      if (!this.regions.some((item) => item.region.qualified_code === region)) return;
      this.requestId += 1;
      const { requestId } = this;
      this.selectedRegion = region;
      this.loadingReadings = true;
      this.readingError = false;
      this.dialects = [];
      try {
        const result = await compareConceptRegions(this.conceptId, region);
        if (requestId !== this.requestId) return;
        this.dialects = (result.dialects || []).map((group) => {
          const seen = new Set();
          const readings = group.readings.filter((row, index) => {
            const writing = row.writings.join('、');
            const key = soundKey(writing, group.dialect, row, index);
            if (seen.has(key)) return false;
            seen.add(key);
            return true;
          });
          return { ...group, readings };
        });
      } catch {
        if (requestId === this.requestId) this.readingError = true;
      } finally {
        if (requestId === this.requestId) this.loadingReadings = false;
      }
    },
  },
};
</script>

<style scoped>
.region-compare,
.region-compare__content,
.region-compare__dialect,
.region-compare__reading {
  display: grid;
  gap: var(--space-2);
  min-width: 0;
}
.region-compare__content {
  padding: var(--space-3);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-color);
}
.region-compare__hint,
.region-compare__contribution {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}
.region-compare__choices {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
}
.region-compare__dialect {
  padding-top: var(--space-2);
  border-top: 1px solid var(--border-color);
}
.region-compare__dialect-title,
.region-compare__writing {
  font-weight: 700;
}
.region-compare__reading {
  padding: var(--space-2);
  border-radius: var(--radius-sm);
  background: var(--surface-secondary-color);
  overflow-wrap: anywhere;
}
</style>
