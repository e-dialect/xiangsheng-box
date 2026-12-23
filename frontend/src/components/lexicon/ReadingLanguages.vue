<template>
  <ReadingTabs
    v-if="nav.choices.length > 1"
    :rows="languages"
    :active-key="nav.root"
    :id-prefix="idPrefix"
    label="切换方言"
    @choose="$emit('choose', $event)"
  />
</template>

<script>
import { languageLabel } from '@/utils/readingContext';
import ReadingTabs from './ReadingTabs.vue';
import readingTab from './readingTab';

export default {
  components: { ReadingTabs },
  props: {
    nav: { type: Object, required: true },
    idPrefix: { type: String, required: true },
  },
  emits: ['choose'],
  computed: {
    languages() {
      return this.nav.choices.map(({
        root, paired, sound, selection,
      }) => {
        const name = languageLabel(sound.dialect) || sound.region || '其他';
        if (!paired) {
          return {
            key: root, value: sound, label: name, units: [{ text: name }],
          };
        }
        const tab = readingTab({
          ...sound, key: root, value: sound, projection: selection,
        });
        return {
          ...tab, comparisonPoint: null, region: name, label: `${name}对应音，${tab.label}`,
        };
      });
    },
  },
};
</script>
