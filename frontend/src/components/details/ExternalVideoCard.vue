<template>
  <view class="article-video">
    <!-- #ifdef H5 -->
    <iframe
      v-if="opened"
      title="哔哩哔哩视频"
      sandbox="allow-scripts allow-same-origin allow-presentation"
      referrerpolicy="no-referrer"
      :src="player"
    />
    <BaseButton
      v-else
      size="small"
      text="播放哔哩哔哩视频"
      @click="opened = true"
    />
    <!-- #endif -->
    <!-- #ifndef H5 -->
    <text>在哔哩哔哩查看视频</text>
    <BaseButton
      size="small"
      text="复制视频链接"
      @click="copy"
    />
    <!-- #endif -->
  </view>
</template>
<script>
import BaseButton from '@/components/BaseButton.vue';
import { notify } from '@/services/feedback';

export default {
  components: { BaseButton },
  props: { bvid: { type: String, required: true } },
  data: () => ({ opened: false }),
  computed: {
    player() {
      return /^BV[0-9A-Za-z]{10}$/u.test(this.bvid)
        ? `https://player.bilibili.com/player.html?bvid=${this.bvid}&autoplay=0` : '';
    },
  },
  methods: {
    copy() {
      if (this.player) {
        uni.setClipboardData({
          data: `https://www.bilibili.com/video/${this.bvid}`,
          fail: () => notify({ title: '未能复制视频链接' }),
        });
      }
    },
  },
};
</script>
<style scoped>
.article-video { display: grid; place-content: center; gap: var(--space-2); aspect-ratio: 16/9;
  position: relative; background: var(--surface-color); border: 1px solid var(--border-color); }
.article-video iframe { position: absolute; inset: 0; width: 100%; height: 100%; border: 0; }
</style>
