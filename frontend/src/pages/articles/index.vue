<template>
  <PageShell title="乡土专栏">
    <view class="station-paper">
      <ArticleStream @open="goArticleDetail" />
    </view>
  </PageShell>
</template>
<script>
import PageShell from '@/components/PageShell.vue';
import ArticleStream from '@/components/home/ArticleStream.vue';
import { goArticleDetail } from '@/services/navigation';
import { syncContentShareMenu } from '@/services/contentShare';

export default {
  components: { PageShell, ArticleStream },
  onShow() { syncContentShareMenu(this, true); },
  methods: { goArticleDetail },
};
</script>
<style scoped>
@import '@/components/home/stream.css';
</style>
