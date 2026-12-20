<template>
  <view
    v-if="sections.length"
    class="product-highlights"
  >
    <view
      v-for="section in sections"
      :key="section.key"
      class="product-highlights__section"
      :data-home-section="section.key"
    >
      <text>{{ section.label }}</text>
      <BaseButton
        v-for="feature in section.features"
        :key="`${feature.type}-${feature.id}`"
        size="extra-small"
        variant="light"
        :text="feature.title"
        @click="openFeature(feature)"
      />
    </view>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import { openPage, ROUTES } from '@/services/navigation';
import { productProfile } from '@/services/productProfile';

const featureSections = {
  featured: { label: '精选' },
  entries: { label: '精选词条', type: 'entry' },
  recordings: { label: '精选乡音', type: 'recording' },
  collections: { label: '集盒', type: 'collection' },
};

export default {
  components: { BaseButton },
  computed: {
    sections() {
      return productProfile.home_sections.flatMap((key) => {
        const section = featureSections[key];
        if (!section) return [];
        const features = productProfile.featured.filter(({ type }) => (
          section.type ? section.type === type : ['entry', 'recording', 'collection'].includes(type)
        ));
        return features.length ? [{ key, label: section.label, features }] : [];
      });
    },
  },
  methods: {
    openFeature({ type, id }) {
      const route = {
        entry: ROUTES.entryDetail,
        recording: ROUTES.recordingDetail,
        collection: ROUTES.collectionDetail,
      }[type];
      if (typeof route === 'string') openPage(route, { id });
    },
  },
};
</script>

<style scoped>
.product-highlights { display: grid; gap: var(--space-2); }
.product-highlights__section {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  font-size: var(--font-size-sm);
  color: var(--on-immersive-color);
}
.product-highlights__section :deep(.base-button) { margin: 0; }
</style>
