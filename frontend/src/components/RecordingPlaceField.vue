<template>
  <view class="recording-place">
    <text class="recording-place__help">
      选择实际录制地区，与说话人口音分开。录音公开后，其他人主动查看地点时最多看到乡镇。
    </text>
    <view class="recording-place__actions">
      <BaseButton
        size="small"
        variant="ghost"
        :disabled="disabled"
        :text="selectedLabel || '选择录制地点'"
        @click="open"
      />
      <BaseButton
        v-if="placeId"
        size="small"
        variant="ghost"
        :disabled="disabled"
        text="清空录制地点"
        @click="select(null)"
      />
    </view>
    <view
      v-if="visible && !disabled"
      class="recording-place__choices"
      aria-label="选择录制地点"
    >
      <BaseField
        v-model="query"
        name="recorded_place_search"
        label="搜索行政地名"
        placeholder="例如：城厢区、游洋镇"
        clearable
      />
      <BaseLoading
        v-if="loading"
        text="正在读取地名"
      />
      <EmptyState
        v-else-if="error"
        title="暂时无法读取地名"
        action-text="重试"
        @action="load"
      />
      <template v-else>
        <text v-if="!results.length">
          没有匹配的行政地名。
        </text>
        <scroll-view
          v-else
          scroll-y
          class="recording-place__list"
        >
          <BaseButton
            v-for="place in results"
            :key="place.id"
            block
            variant="ghost"
            :text="recordingPlaceLabel(place)"
            @click="select(place.id)"
          />
        </scroll-view>
      </template>
      <BaseButton
        size="small"
        variant="ghost"
        text="收起地名列表"
        @click="visible = false"
      />
    </view>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseField from '@/components/BaseField.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import { listRecordingPlaces, recordingPlaceId, recordingPlaceLabel } from '@/services/recordingLocation';

export default {
  components: {
    BaseButton, BaseField, BaseLoading, EmptyState,
  },
  props: {
    placeId: { type: Number, default: null },
    disabled: { type: Boolean, default: false },
  },
  emits: ['update:placeId', 'town'],
  data: () => ({
    visible: false, query: '', places: null, loading: false, error: false,
  }),
  computed: {
    selected() {
      return this.places?.find((place) => recordingPlaceId(place.id) === this.placeId);
    },
    selectedLabel() {
      if (!this.placeId) return '';
      return recordingPlaceLabel(this.selected) || '查看已选录制地点';
    },
    results() {
      const query = this.query.trim();
      return (this.places || []).filter((place) => recordingPlaceLabel(place).includes(query));
    },
  },
  watch: {
    selected(place) { this.$emit('town', place?.level === 'town' ? this.placeId : null); },
    placeId: {
      immediate: true,
      handler(id) { if (id && !this.places) this.load(); },
    },
    disabled(value) { if (value) this.visible = false; },
  },
  methods: {
    recordingPlaceLabel,
    open() {
      if (!this.disabled) {
        this.visible = true;
        this.query = '';
        if (!this.places) this.load();
      }
    },
    select(id) {
      if (this.disabled) return;
      const placeId = recordingPlaceId(id);
      const place = this.places?.find((item) => recordingPlaceId(item.id) === placeId) || null;
      this.$emit('update:placeId', placeId, place);
      this.visible = false;
    },
    async load() {
      if (this.loading) return;
      this.loading = true;
      this.error = false;
      try {
        this.places = await listRecordingPlaces();
      } catch {
        this.error = true;
      } finally {
        this.loading = false;
      }
    },
  },
};
</script>

<style scoped>
.recording-place,
.recording-place__choices {
  display: grid;
  gap: var(--space-2);
  justify-items: start;
}
.recording-place__choices,
.recording-place__list {
  width: 100%;
}
.recording-place__help {
  line-height: 1.6;
  color: var(--text-secondary-color);
}
.recording-place__actions {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
}
.recording-place__list {
  max-height: min(12rem, 40vh);
}
</style>
