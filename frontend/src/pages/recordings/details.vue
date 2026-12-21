<template>
  <RecordingDetailBody
    v-if="detailParams"
    ref="detailBody"
    :route-params="detailParams"
    :route-active="detailActive"
  />
</template>

<script>
import RecordingDetailBody from '@/components/details/RecordingDetailBody.vue';
import { detailRoute, detailShare } from '@/components/details/detailLifecycle';

export default {
  components: { RecordingDetailBody },
  ...detailRoute,
  ...detailShare,
};
</script>
