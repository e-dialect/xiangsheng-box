<template>
  <view
    class="voice-icon"
    :class="{ 'voice-icon--synthesis': synthetic }"
    :style="{ '--voice-mask': mask }"
    aria-hidden="true"
  >
    <image
      class="voice-icon__bitmap"
      :src="path"
      mode="aspectFit"
      alt=""
    />
  </view>
</template>

<script>
export default {
  props: { synthetic: Boolean },
  computed: {
    path() { return this.synthetic ? '/static/voice/synthetic.png' : '/static/voice/human.png'; },
    mask() { return `url("${this.path}")`; },
  },
};
</script>

<style scoped>
.voice-icon {
  display: inline-block;
  flex: none;
  width: 1.36em;
  height: 1.36em;
  align-self: center;
  vertical-align: middle;
}
.voice-icon__bitmap { display: block; width: 100%; height: 100%; }
/* #ifdef MP-WEIXIN || MP-XHS */
.voice-icon {
  /* High-contrast backing for the unmasked bitmap on dark/custom palettes. */
  background: rgb(248, 250, 248);
  padding: 2px;
  box-sizing: content-box;
  border-radius: 50%;
}
/* #endif */
/* #ifdef H5 */
@supports ((mask-image: linear-gradient(black, black))
  or (-webkit-mask-image: linear-gradient(black, black))) {
  .voice-icon {
    background-color: currentColor;
    -webkit-mask: var(--voice-mask) center / contain no-repeat;
    mask: var(--voice-mask) center / contain no-repeat;
  }
  .voice-icon__bitmap { display: none; }
}
/* #endif */
</style>
