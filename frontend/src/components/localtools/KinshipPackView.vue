<template>
  <view class="kinship-pack">
    <text
      v-if="!embedded"
      class="kinship-pack__title"
    >
      {{ material.title }}
    </text>
    <text
      v-if="!embedded && (material.reference_dialect || dialectName)"
      class="kinship-pack__reference"
    >
      <template v-if="material.reference_dialect">
        以下为{{ material.reference_dialect }}资料，
      </template>
      <template v-if="dialectName">
        供{{ dialectName }}称谓对照。
      </template>
    </text>
    <view
      v-if="embedded && dialectName"
      class="kinship-pack__scope"
    >
      <text>{{ dialectName }}</text>
      <text
        v-if="material.reference_dialect && material.reference_dialect !== dialectName"
        class="kinship-pack__reference"
      >
        参考{{ material.reference_dialect }}资料
      </text>
    </view>
    <text
      v-if="embedded && material.accent"
      class="kinship-pack__reference"
    >
      {{ material.accent.replace(/；/g, '，') }}
    </text>
    <MaterialSource
      v-if="!embedded"
      :material="material"
    />
    <BaseButton
      v-if="!embedded && material.official_topic?.id"
      size="small"
      variant="ghost"
      text="查看官方亲属称谓集盒"
      @click="openOfficialTopic"
    />
    <KinshipCalculator
      :key="`${material.version}:${initialConcept}`"
      :content="material.content"
      :version="material.version"
      :initial-concept="initialConcept"
      @result-change="$emit('result-change', $event)"
    />
    <BaseButton
      size="small"
      variant="ghost"
      text="补充当地称谓"
      @click="$emit('suggest')"
    />
    <MaterialSource
      v-if="embedded"
      :material="material"
      compact
    />
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import KinshipCalculator from '@/components/localtools/KinshipCalculator.vue';
import MaterialSource from '@/components/localtools/MaterialSource.vue';
import { openLexiconTopic } from '@/services/lexicon';

export default {
  components: { BaseButton, KinshipCalculator, MaterialSource },
  props: {
    material: { type: Object, required: true },
    embedded: Boolean,
    dialectName: { type: String, default: '' },
    initialConcept: { type: String, default: '' },
  },
  emits: ['suggest', 'result-change'],
  methods: {
    openOfficialTopic() {
      const id = this.material.official_topic?.id;
      if (id) openLexiconTopic(id);
    },
  },
};
</script>

<style scoped>
.kinship-pack {
  display: grid;
  gap: var(--space-2);
  min-width: 0;
}
.kinship-pack__title {
  font-size: var(--font-size-lg);
  font-weight: 700;
}
.kinship-pack__scope {
  display: flex;
  flex-wrap: wrap;
  column-gap: var(--space-3);
  align-items: baseline;
  font-weight: 600;
}
.kinship-pack__reference {
  color: var(--text-secondary-color);
  font-size: 14px;
  font-weight: 400;
  line-height: 1.6;
}
</style>
