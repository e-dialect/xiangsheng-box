<template>
  <view
    v-if="family && (inferred || (!hidePoints && points.length > 1))"
    class="series"
    role="group"
    aria-label="各地读音记录"
  >
    <ProjectedCitation
      v-if="family.selection?.speech"
      ref="projection"
      :selection="family.selection"
    />
    <view
      v-else-if="inferred"
      class="series__local"
    >
      <ReadingHeadword
        :writing="family.lead.writing"
        :entry="family.lead.entry"
        :variant="family.lead.variant"
        :stratum-conflict="family.lead.stratumConflict"
        :projection="family.selection"
        :context-dialect="contextDialect"
        hide-attribution
        hide-source
        compact
      />
      <text class="series__region">
        {{ family.selection.region }}
      </text>
    </view>
    <ReadingPointTabs
      v-if="!hidePoints"
      :rows="points"
      :active-key="activeKey"
      id-prefix="word-reading-point"
      label="各地原读"
      panel-id="word-reading-panel"
      @choose="$emit('choose', $event)"
    />
  </view>
</template>

<script>
import ProjectedCitation from './ProjectedCitation.vue';
import ReadingPointTabs from './ReadingPointTabs.vue';
import readingTab from './readingTab';
import ReadingHeadword from './ReadingHeadword.vue';

export default {
  components: { ReadingHeadword, ReadingPointTabs, ProjectedCitation },
  props: {
    family: { type: Object, default: null },
    activeKey: { type: String, default: '' },
    showProjection: Boolean,
    hidePoints: Boolean,
    contextDialect: { type: Object, default: null },
  },
  emits: ['choose'],
  computed: {
    inferred() {
      const { selection } = this.family || {};
      return (this.showProjection || selection?.speech) && selection?.inferred;
    },
    points() {
      if (!this.family) return [];
      const { lead, members } = this.family;
      return [lead, ...members.filter((other) => other.key !== lead.key)]
        .map((sound) => readingTab({
          ...sound, value: sound, local: this.contextDialect, detailed: true,
        }));
    },
  },
  methods: { stopPlayback() { this.$refs.projection?.stopPlayback(); } },
};
</script>

<style scoped>
.series { display: grid; gap: var(--space-2); min-width: 0; }
.series__local {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
  justify-content: space-between;
  padding: 12px;
  background: var(--accent-subtle-color);
  border-radius: var(--radius-md);
}
.series__region { color: var(--text-secondary-color); font-size: var(--font-size-sm); }
</style>
