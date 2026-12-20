<template>
  <view class="private-location">
    <text class="private-location__heading">
      我的精确位置
    </text>
    <text>
      村社和定位坐标仅你和获授权管理员可查看。
    </text>
    <view class="private-location__actions">
      <BaseButton
        size="small"
        variant="ghost"
        :disabled="busy"
        :text="location ? '隐藏精确位置' : '查看精确位置'"
        @click="toggleLocation"
      />
      <BaseButton
        size="small"
        variant="ghost"
        :disabled="busy"
        text="撤销精确位置"
        @click="revoke"
      />
    </view>
    <text
      v-if="message"
      aria-live="polite"
    >
      {{ message }}
    </text>
    <view
      v-if="location"
      class="private-location__coordinates"
    >
      <text v-if="location.localName">
        {{ location.localName }}
      </text>
      <text v-if="location.crs">
        纬度 {{ location.latitude }} · 经度 {{ location.longitude }}（WGS84）
      </text>
      <text v-if="location.accuracy_m !== undefined">
        设备报告精度约 {{ Math.ceil(location.accuracy_m) }} 米
      </text>
    </view>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import { confirm } from '@/services/feedback';
import {
  deleteRecordingPrivateLocation, getRecordingPrivateLocation, recordingCoordinates,
  recordingPlaceLabel,
} from '@/services/recordingLocation';
import { resolveSessionUserId } from '@/services/session';

export default {
  components: { BaseButton },
  props: {
    recordingId: { type: [Number, String], required: true },
    ownerId: { type: [Number, String], required: true },
  },
  data: () => ({
    location: null, busy: false, active: true, message: '',
  }),
  beforeUnmount() {
    this.active = false;
    this.location = null;
  },
  methods: {
    isCurrentOwner() {
      return this.active && String(this.ownerId) === String(resolveSessionUserId());
    },
    showFailure(error, fallback) {
      this.location = null;
      if (error.statusCode === 403) this.message = '当前账号没有权限操作这条录音的精确位置。';
      else if (error.statusCode === 404) this.message = '这条录音没有可访问的精确位置。';
      else this.message = fallback;
    },
    async toggleLocation() {
      if (this.busy || !this.isCurrentOwner()) return;
      if (this.location) {
        this.location = null;
        return;
      }
      this.message = '';
      this.busy = true;
      try {
        const data = await getRecordingPrivateLocation(this.recordingId);
        if (!this.isCurrentOwner()) return;
        const coordinates = data?.crs === 'WGS84' ? recordingCoordinates(data) : null;
        const localName = recordingPlaceLabel(data?.local_place);
        this.location = coordinates || localName ? { ...coordinates, localName } : null;
        if (!this.location) this.message = '服务未返回可显示的精确位置。';
      } catch (error) {
        if (this.isCurrentOwner()) this.showFailure(error, '暂时无法读取精确位置。');
      } finally {
        if (this.active) this.busy = false;
      }
    },
    async revoke() {
      if (this.busy || !this.isCurrentOwner()) return;
      this.busy = true;
      try {
        const approved = await confirm({
          title: '撤销精确位置？',
          content: '已保存的村社和定位坐标将一并删除。录音和已选乡镇等公开地点会保留。',
          confirmText: '确认撤销',
          cancelText: '取消',
          danger: true,
        });
        if (!approved || !this.isCurrentOwner()) return;
        await deleteRecordingPrivateLocation(this.recordingId);
        if (!this.isCurrentOwner()) return;
        this.location = null;
        this.message = '精确位置已撤销。';
      } catch (error) {
        if (this.isCurrentOwner()) this.showFailure(error, '暂时无法撤销精确位置。');
      } finally {
        if (this.active) this.busy = false;
      }
    },
  },
};
</script>

<style scoped>
.private-location,
.private-location__coordinates {
  display: grid;
  gap: 8rpx;
  color: var(--text-secondary-color);
}
.private-location__heading {
  font-weight: 700;
  color: var(--text-color);
}
.private-location__actions {
  display: flex;
  flex-wrap: wrap;
  gap: 8rpx;
}
</style>
