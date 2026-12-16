<template>
  <BaseButton
    v-if="message && supported"
    class="page-share"
    :text="label"
    :open-type="wechat ? 'share' : ''"
    :aria-label="label + ' · ' + message.title"
    size="small"
    shape="rectangle"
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
  --td-button-border-width: 0px;
  --td-button-primary-outline-border-color: transparent;
  --td-button-primary-outline-active-border-color: transparent;
  --td-button-border-radius: var(--radius-md);
  background: transparent;
  color: var(--accent-color);
  line-height: 1.35;
  font-weight: 650;
  font-size: 14px;
  min-height: 38px;
  padding: 0 6px;
  margin: 0;
  white-space: nowrap;
}
</style>
