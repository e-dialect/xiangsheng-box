<template>
  <EntryDetailBody
    v-if="detailParams"
    ref="detailBody"
    :route-params="detailParams"
    :route-active="detailActive"
  />
</template>

<script>
import EntryDetailBody from '@/components/details/EntryDetailBody.vue';
import { detailRoute, detailShare } from '@/components/details/detailLifecycle';

export default {
  components: { EntryDetailBody },
  ...detailRoute,
  ...detailShare,
};
</script>
