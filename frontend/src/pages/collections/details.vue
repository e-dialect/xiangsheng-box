<template>
  <CollectionDetailBody
    v-if="detailParams"
    ref="detailBody"
    :route-params="detailParams"
    :route-active="detailActive"
  />
</template>

<script>
import CollectionDetailBody from '@/components/details/CollectionDetailBody.vue';
import { detailRoute, detailShare } from '@/components/details/detailLifecycle';

export default {
  components: { CollectionDetailBody },
  ...detailRoute,
  ...detailShare,
};
</script>
