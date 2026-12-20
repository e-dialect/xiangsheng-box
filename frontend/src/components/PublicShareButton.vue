<template>
  <BaseButton
    v-if="message && supported"
    class="page-share"
    toolbar
    icon="share"
    :title="label"
    :open-type="wechat ? 'share' : ''"
    :aria-label="label + ' · ' + message.title"
    size="small"
    variant="ghost"
    @click="share"
  />
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import { hasShareTarget, sharePage } from '@/services/pageShare';
import { isWechatMiniProgram } from '@/services/platform';

export default {
  components: { BaseButton },
  props: {
    message: { type: Object, default: null },
    label: { type: String, default: '分享' },
  },
  computed: {
    wechat: isWechatMiniProgram,
    supported() {
      // #ifdef MP-QQ
      if (typeof qq !== 'undefined') return false;
      // #endif
      return hasShareTarget();
    },
  },
  methods: {
    share() {
      if (this.wechat || !this.message) return;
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
