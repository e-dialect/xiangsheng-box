<template>
  <ArticleDetailBody
    v-if="detailParams"
    ref="detailBody"
    :route-params="detailParams"
    :route-active="detailActive"
  />
</template>

<script>
import ArticleDetailBody from '@/components/details/ArticleDetailBody.vue';
import { detailRoute } from '@/components/details/detailLifecycle';

export default {
  components: { ArticleDetailBody },
  ...detailRoute,
};
</script>
