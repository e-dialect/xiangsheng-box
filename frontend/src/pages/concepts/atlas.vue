<template>
  <PageShell
    title="地区总览"
    class="atlas-shell"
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
import PageShell from '@/components/PageShell.vue';
import LexiconAtlas from '@/components/lexicon/LexiconAtlas.vue';
import { nativePageShareMessage, publicPageShareMessage } from '@/services/contentShare';
import { paneShareMessage } from '@/services/layoutState';
import { LEXICON_ROUTE } from '@/services/lexicon';
import { ROUTES } from '@/services/navigation';
import { showWechatShareMenu, WECHAT_SHARE_IMAGE } from '@/services/pageShare';
import * as platform from '@/services/platform';

function hasNativeMiniShare() {
  return Boolean(
    ('canUseNativeMiniProgramShare' in platform && platform.canUseNativeMiniProgramShare?.())
    || ('isWechatMiniProgram' in platform && platform.isWechatMiniProgram?.())
    || ('isXhsMiniProgram' in platform && platform.isXhsMiniProgram?.()),
  );
}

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
    if (hasNativeMiniShare()) showWechatShareMenu();
  },
  // #ifdef MP-WEIXIN || MP-XHS || MP-QQ
  onShareAppMessage() {
    const message = paneShareMessage() || publicPageShareMessage(ROUTES.dialectAtlas, {}, this);
    return nativePageShareMessage({
      title: message.title,
      path: message.path,
      imageUrl: message.imageUrl || WECHAT_SHARE_IMAGE,
    });
  },
  // #endif
  // #ifdef MP-WEIXIN
  onShareTimeline() {
    const message = paneShareMessage() || publicPageShareMessage(ROUTES.dialectAtlas, {}, this);
    return {
      title: message.title,
      query: message.query || '',
      imageUrl: message.imageUrl || WECHAT_SHARE_IMAGE,
    };
  },
  // #endif
};
</script>

<style scoped>
.atlas-page {
  --atlas-map-height: max(340px,
    calc(100vh - var(--app-header-height, 56px) - var(--axis-clearance, 0px) - 144px));
  width: 100%;
  min-width: 0;
  margin-inline: auto;
  line-height: 1.55;
}
@media (min-width: 960px) {
  .atlas-shell :deep(.shell-content) { max-width: none; }
}
</style>
