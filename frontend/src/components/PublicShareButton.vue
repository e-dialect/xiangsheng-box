<template>
  <BaseButton
    v-if="message && supported"
    class="page-share"
    toolbar
    icon="share"
    :title="label"
    :open-type="nativeShare ? 'share' : ''"
    :aria-label="label + ' · ' + message.title"
    size="small"
    variant="ghost"
    @click="share"
  />
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import { hasShareTarget, sharePage } from '@/services/pageShare';
import * as platform from '@/services/platform';

function callPlatform(name) {
  return name in platform && typeof platform[name] === 'function'
    ? Boolean(platform[name]())
    : false;
}

export default {
  components: { BaseButton },
  props: {
    message: { type: Object, default: null },
    label: { type: String, default: '分享' },
  },
  computed: {
    nativeShare() {
      return callPlatform('canUseNativeMiniProgramShare')
        || callPlatform('isWechatMiniProgram')
        || callPlatform('isXhsMiniProgram');
    },
    supported() {
      // #ifdef MP-QQ
      if (typeof qq !== 'undefined') return false;
      // #endif
      return hasShareTarget();
    },
  },
  methods: {
    share() {
      if (this.nativeShare || !this.message) return;
      sharePage(this.message, this.message.text ? '已复制内容和链接' : '已复制分享链接');
    },
  },
};
</script>

<style scoped>
.page-share {
  --toolbar-ink: var(--reading-colloquial-color, var(--accent-color));
  white-space: nowrap;
}
</style>
