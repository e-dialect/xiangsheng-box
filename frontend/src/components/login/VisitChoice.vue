<template>
  <view
    v-if="visitAvailable"
    class="visit-choice box-stack"
  >
    <text>这台设备的游客身份最长沿用 30 天。仅在本人使用时带入查词、浏览、测评和装扮等活动。录音草稿不会上传。可在「我的」解除关联。</text>
    <BaseButton
      :variant="transferSelected ? 'primary' : 'ghost'"
      :text="transferSelected ? '已选带入本次足迹，点按取消' : '登录时带入这次游客足迹'"
      :aria-pressed="transferSelected"
      @click="selectTransfer(!transferSelected)"
    />
  </view>
</template>

<script setup>
import { onBeforeUnmount } from 'vue';
import BaseButton from '@/components/BaseButton.vue';
import { visitAvailable, transferSelected, selectTransfer } from '@/services/guestVisit';

onBeforeUnmount(() => selectTransfer(false));
</script>

<style scoped>
.visit-choice { color: var(--text-secondary-color); font-size: 14px; line-height: 1.6; }
</style>
