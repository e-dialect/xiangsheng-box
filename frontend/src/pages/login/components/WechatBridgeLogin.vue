<template>
  <view
    v-if="available || attempt || message || availabilityNote"
    class="wechat-bridge"
  >
    <BaseButton
      v-if="!attempt && (available || retryingAvailable)"
      block
      :text="retryingAvailable ? retryLabel : '微信登录'"
      :disabled="disabled"
      :loading="starting"
      @click="begin"
    />
    <template v-else-if="attempt">
      <view
        class="wechat-bridge__status"
        role="status"
      >
        {{ instruction }}
      </view>
      <image
        v-if="attempt.qr_image"
        class="wechat-bridge__qr"
        mode="aspectFit"
        :src="attempt.qr_image"
        aria-label="用微信扫一扫确认登录"
      />
      <text class="wechat-bridge__reference">
        核对编号 {{ attempt.reference }}
      </text>
      <BaseButton
        v-if="attempt.launch_url"
        block
        text="打开微信"
        @click="open"
      />
      <BaseButton
        v-if="checkFailed"
        block
        variant="ghost"
        text="重新检查登录结果"
        :loading="checking"
        @click="check"
      />
      <BaseButton
        block
        variant="ghost"
        text="取消微信登录"
        @click="cancelFromButton"
      />
    </template>
    <view
      v-if="message"
      class="wechat-bridge__status"
      role="status"
    >
      {{ message }}
    </view>
    <template v-else-if="availabilityNote">
      <view
        class="wechat-bridge__status"
        role="status"
      >
        {{ availabilityNote }}
      </view>
      <BaseButton
        v-if="availabilityState === 'failed'"
        block
        variant="ghost"
        text="重新检查微信登录"
        :disabled="disabled"
        @click="checkAvailability"
      />
    </template>
  </view>
</template>

<script>
/* eslint-env browser */
import BaseButton from '@/components/BaseButton.vue';
import { clearInterceptIntent, peekInterceptIntent, saveInterceptIntent } from '@/services/authGuard';
import { afterLogin } from '@/services/login';
import { isH5Runtime } from '@/services/platform';
import {
  bridgeChannel,
  cancelBridge,
  exchangeBridge,
  getBridgeAvailability,
  openBridgeLink,
  readBridgeAttempt,
  startBridge,
  storeBridgeAttempt,
} from '@/services/wechatBridge';

const CHECK_INTERVAL_MS = 2000;

export default {
  components: { BaseButton },
  props: {
    disabled: { type: Boolean, default: false },
    importedAccounts: { type: Boolean, default: false },
    originalAvailable: { type: Boolean, default: false },
  },
  emits: ['cancel', 'profile-pending', 'profile-retry'],
  data() {
    return {
      available: false,
      availabilityState: 'checking',
      attempt: null,
      starting: false,
      checking: false,
      foreground: true,
      disposed: false,
      timer: null,
      message: '',
      startSequence: 0,
      retryingAvailable: false,
      retryIntent: undefined,
      checkFailed: false,
    };
  },
  computed: {
    availabilityNote() {
      if (!this.importedAccounts || !isH5Runtime() || this.available || this.attempt || this.retryingAvailable) return '';
      if (this.availabilityState === 'checking') return '正在检查微信登录是否可用…';
      if (this.availabilityState === 'failed') return '暂时无法获取微信登录状态，请稍后重试。';
      return this.originalAvailable
        ? '网页版暂未开放微信登录。老用户可以直接用原账号和密码登录。'
        : '网页版暂未开放微信登录。';
    },
    retryLabel() {
      return bridgeChannel() === 'web_qr' ? '重新扫码' : '重新发起微信登录';
    },
    instruction() {
      if (this.attempt.qr_image) return '请用手机微信扫一扫，在小程序中确认登录。';
      return this.attempt.channel === 'app'
        ? '在微信小程序确认登录后，请切回乡声集盒 App。'
        : '在微信小程序确认登录后，请返回此网页。';
    },
  },
  async mounted() {
    if (isH5Runtime()) {
      this.foreground = !document.hidden;
      document.addEventListener('visibilitychange', this.onWebVisibility);
      window.addEventListener('pageshow', this.onWebVisibility);
      this.attempt = readBridgeAttempt();
      this.check();
    } else {
      uni.onAppShow?.(this.onForeground);
      uni.onAppHide?.(this.onBackground);
    }
    await this.checkAvailability();
  },
  beforeUnmount() {
    this.disposed = true;
    if (isH5Runtime()) {
      document.removeEventListener('visibilitychange', this.onWebVisibility);
      window.removeEventListener('pageshow', this.onWebVisibility);
    } else {
      uni.offAppShow?.(this.onForeground);
      uni.offAppHide?.(this.onBackground);
    }
    this.cancel();
  },
  methods: {
    async checkAvailability() {
      this.availabilityState = 'checking';
      try {
        const flags = await getBridgeAvailability();
        const channel = bridgeChannel() === 'app' ? 'app' : 'web';
        if (this.disposed) return;
        this.available = flags?.[channel] === true;
        this.availabilityState = typeof flags?.[channel] === 'boolean' ? 'checked' : 'failed';
      } catch {
        if (this.disposed) return;
        this.available = false;
        this.availabilityState = 'failed';
      }
    },
    onWebVisibility() {
      if (document.hidden) this.onBackground();
      else this.onForeground();
    },
    onForeground() {
      this.foreground = true;
      this.check();
    },
    onBackground() {
      this.foreground = false;
      clearTimeout(this.timer);
    },
    async begin() {
      if (this.starting || this.attempt || this.disabled) return;
      const sequence = this.startSequence;
      const intent = this.retryIntent === undefined ? peekInterceptIntent() : this.retryIntent;
      this.starting = true;
      this.message = '';
      try {
        const channel = bridgeChannel();
        const attempt = { ...await startBridge(channel), channel, intent };
        if (this.disposed || sequence !== this.startSequence) {
          this.revoke(attempt);
          return;
        }
        this.attempt = attempt;
        this.retryingAvailable = false;
        this.retryIntent = undefined;
        storeBridgeAttempt(attempt);
        if (attempt.launch_url) this.open();
        this.check();
      } catch (error) {
        if (this.disposed || sequence !== this.startSequence) return;
        this.cancel();
        this.retryingAvailable = error.statusCode !== 503;
        if (error.statusCode === 503) this.available = false;
        this.retryIntent = intent;
        this.message = error.message || '无法开始微信登录，请重试';
      } finally {
        this.starting = false;
      }
    },
    open() {
      const { attempt } = this;
      this.message = '';
      const showError = () => {
        if (this.attempt !== attempt) return;
        this.message = '无法打开微信，请确认已安装微信，或使用下方的账号登录。';
      };
      try {
        openBridgeLink(attempt.launch_url, showError);
      } catch {
        showError();
      }
    },
    clearAttempt() {
      this.attempt = null;
      this.checkFailed = false;
      clearTimeout(this.timer);
      storeBridgeAttempt(null);
    },
    revoke(attempt) {
      cancelBridge(attempt).catch(() => {
        // The request will expire on the server if cancellation cannot be sent.
      });
    },
    cancelFromButton() {
      const intent = this.attempt?.intent;
      this.cancel();
      this.$emit('cancel', intent);
    },
    cancel() {
      this.startSequence += 1;
      this.retryingAvailable = false;
      this.retryIntent = undefined;
      const { attempt } = this;
      this.clearAttempt();
      this.message = '';
      if (attempt) this.revoke(attempt);
    },
    expire(attempt) {
      this.clearAttempt();
      this.retryIntent = attempt.intent;
      this.retryingAvailable = true;
      this.message = '微信登录请求已失效，请重新发起。';
    },
    async check() {
      clearTimeout(this.timer);
      const { attempt } = this;
      if (!attempt || !this.foreground || this.checking || this.disposed) return;
      if (Date.parse(attempt.expires_at) <= Date.now()) {
        this.expire(attempt);
        return;
      }
      this.checking = true;
      try {
        const result = await exchangeBridge(attempt);
        if (attempt !== this.attempt) return;
        if (this.checkFailed) this.message = '';
        this.checkFailed = false;
        if (result.status === 'pending') return;
        this.message = '';
        this.clearAttempt();
        if (attempt.intent) saveInterceptIntent(attempt.intent);
        else if (attempt.intent === null) clearInterceptIntent();
        try {
          await afterLogin(result, {
            isNew: result.isNew,
            onProfilePending: (key) => this.$emit('profile-pending', key),
            onProfileRetry: (key) => this.$emit('profile-retry', key),
          });
        } catch (error) {
          if (!this.disposed) {
            this.retryingAvailable = true;
            this.retryIntent = attempt.intent;
            this.message = error.message || '登录资料暂时无法读取，请重试。';
          }
        }
      } catch (error) {
        if (attempt !== this.attempt) return;
        if (error.statusCode === 410) {
          this.expire(attempt);
        } else {
          this.checkFailed = true;
          this.message = error.message || '暂时无法检查微信登录结果';
        }
      } finally {
        this.checking = false;
        if (this.attempt && this.foreground && !this.disposed) {
          this.timer = setTimeout(this.check, CHECK_INTERVAL_MS);
        }
      }
    },
  },
};
</script>

<style scoped>
.wechat-bridge {
  display: grid;
  gap: var(--space-2);
  justify-items: stretch;
  margin-bottom: var(--space-3);
}

.wechat-bridge__status,
.wechat-bridge__reference {
  color: var(--text-secondary-color);
  text-align: center;
  font-size: 26rpx;
  line-height: 1.6;
}

.wechat-bridge__qr {
  width: 324rpx;
  height: 324rpx;
  max-width: 100%;
  justify-self: center;
  border-radius: var(--radius-md);
  background: #fff;
}
</style>
