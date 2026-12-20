<template>
  <PageShell
    title="地区总览"
    :back-fallback="browseRoute"
  >
    <LexiconAtlas
      class="atlas-page"
      :initial-focus="initialFocus"
      @focus="mapFocus = $event"
    />
  </PageShell>
</template>

<script>
import { isWechatMiniProgram } from '@/services/platform';
import { showWechatShareMenu } from '@/services/pageShare';
import PageShell from '@/components/PageShell.vue';
import LexiconAtlas from '@/components/lexicon/LexiconAtlas.vue';
import { LEXICON_ROUTE } from '@/services/lexicon';

export default {
  components: { LexiconAtlas, PageShell },
  data() {
    return {
      browseRoute: LEXICON_ROUTE,
      initialFocus: {},
      mapFocus: null,
    };
  },
  onLoad(query = {}) {
    this.mapFocus = null;
    this.initialFocus = {
      place: typeof query.place === 'string' ? query.place.slice(0, 160) : '',
      layer: query.layer === 'recording' ? 'recording' : 'dialect',
      label: '',
    };
  },
  onShow() {
    if (isWechatMiniProgram()) showWechatShareMenu();
  },
};
</script>

<style scoped>
.atlas-page {
  max-width: 48rem;
  margin-inline: auto;
  line-height: 1.55;
}
</style>
