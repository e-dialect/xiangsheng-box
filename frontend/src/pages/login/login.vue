<template>
  <PageShell
    title="登录"
    content-class="auth-page"
    intercept-back
    @back="cancelLogin"
  >
    <AuthJourney
      v-if="profilePending"
      title="暂时无法读取账号资料"
      lead="已验证身份。重新加载后可以继续刚才的操作。"
    >
      <BaseButton
        block
        text="重新加载"
        :loading="submitting"
        @click="retryProfile"
      />
      <BaseButton
        block
        variant="ghost"
        text="退出账号，返回浏览"
        @click="cancelLogin"
      />
    </AuthJourney>
    <AuthJourney
      v-else
      :title="bindingWechat ? '验证已有账号' : '选择登录方式'"
      :lead="loginLead"
    >
      <template
        v-if="intentText"
        #hero
      >
        <view class="intent-banner">
          <view class="intent-kicker">
            {{ intentVoluntary ? '继续访问' : '登录后继续' }}
          </view>
          <view class="intent-copy">
            {{ intentText }}
          </view>
        </view>
      </template>

      <VisitChoice v-if="!bindingWechat" />
      <!-- #ifdef MP-WEIXIN -->
      <view
        v-if="wechatLoginAvailable && !bindingWechat"
        class="login-choice"
      >
        <BaseButton
          v-if="!accountLoginSelected"
          block
          text="微信一键登录"
          :loading="submitting"
          @click="startWechatLogin"
        />
        <BaseButton
          block
          variant="ghost"
          :text="accountLoginSelected ? '返回微信登录' : '使用账号密码'"
          @click="toggleAccountLogin"
        />
      </view>
      <!-- #endif -->

      <!-- #ifdef MP-XHS -->
      <view
        v-if="xhsLoginAvailable && !bindingWechat"
        class="login-choice"
      >
        <BaseButton
          v-if="!accountLoginSelected"
          block
          text="小红书一键登录"
          :loading="submitting"
          @click="startXhsLogin"
        />
        <BaseButton
          block
          variant="ghost"
          :text="accountLoginSelected ? '返回小红书登录' : '使用账号密码'"
          @click="toggleAccountLogin"
        />
      </view>
      <!-- #endif -->

      <!-- #ifdef H5 || APP-PLUS -->
      <WechatBridgeLogin
        v-if="!bindingWechat"
        ref="wechatBridge"
        :disabled="submitting"
        @cancel="cancelBridgeLogin"
        @profile-pending="onProfilePending"
        @profile-retry="onProfileRetry"
      />
      <!-- #endif -->

      <t-tabs
        v-if="canUsePhoneLogin"
        :value="loginMode"
        class="login-tabs"
        :class="{ 'login-alternative--hidden': !showLoginAlternatives }"
        @change="changeMode"
      >
        <t-tab-panel
          value="phone"
          label="手机验证码"
        />
        <t-tab-panel
          value="password"
          label="账号密码"
        />
      </t-tabs>

      <view
        v-if="canUsePhoneLogin && loginMode === 'phone'"
        class="login-form phone-form"
        :class="{ 'login-alternative--hidden': !showLoginAlternatives }"
      >
        <BaseField
          v-model="phone"
          class="phone-input"
          name="phone"
          label="手机号"
          type="number"
          :maxlength="13"
          placeholder="请输入手机号"
          required
          :error="errors.phone"
          @input="clearFieldError('phone')"
        />
        <view class="code-row">
          <view class="code-field">
            <BaseField
              v-model="code"
              class="code-input"
              name="code"
              label="验证码"
              type="number"
              :maxlength="6"
              placeholder="六位验证码"
              required
              :error="errors.code"
              @input="clearFieldError('code')"
            />
          </view>
          <BaseButton
            class="code-button"
            variant="ghost"
            size="medium"
            :disabled="countdown > 0 || sendingCode"
            @click="sendPhoneCode"
          >
            {{ countdown > 0 ? `${countdown}s` : '获取验证码' }}
          </BaseButton>
        </view>
        <view
          v-if="demoCode"
          class="demo-code"
        >
          Demo 验证码：<text>{{ demoCode }}</text>
        </view>
        <BaseButton
          class="phone-login-button"
          block
          :loading="submitting"
          @click="phoneLogin"
        >
          登录 / 注册
        </BaseButton>
      </view>

      <view
        v-else
        class="login-form password-form"
        :class="{ 'login-alternative--hidden': !showLoginAlternatives }"
      >
        <BaseField
          v-model="username"
          name="username"
          label="用户名"
          placeholder="请输入用户名"
          required
          :error="errors.username"
          @input="clearFieldError('username')"
        />
        <BaseField
          v-model="password"
          name="password"
          label="密码"
          type="password"
          placeholder="请输入密码"
          required
          :error="errors.password"
          @input="clearFieldError('password')"
        />
        <BaseButton
          block
          :loading="submitting"
          @click="passwordLogin"
        >
          账号密码登录
        </BaseButton>
      </view>

      <template #footer>
        <view class="auth-secondary">
          <t-button
            class="browse-first"
            theme="primary"
            variant="text"
            size="medium"
            role="button"
            tabindex="0"
            :aria-label="guestReturnLabel"
            @click="cancelLogin"
            @keydown.enter.space.prevent="cancelLogin"
          >
            {{ guestReturnLabel }}
          </t-button>
          <view
            v-if="showLoginAlternatives"
            class="login-links"
          >
            <t-button
              class="login-link"
              theme="default"
              variant="text"
              size="medium"
              role="button"
              tabindex="0"
              aria-label="忘记密码"
              @click="forgotPassword"
              @keydown.enter.space.prevent="forgotPassword"
            >
              忘记密码
            </t-button>
            <t-button
              v-if="!bindingWechat"
              class="login-link"
              theme="default"
              variant="text"
              size="medium"
              role="button"
              tabindex="0"
              :aria-label="registrationLabel"
              @click="goLoginRegister()"
              @keydown.enter.space.prevent="goLoginRegister()"
            >
              {{ registrationLabel }}
            </t-button>
            <!-- #ifdef MP-WEIXIN -->
            <t-button
              v-if="wechatLoginAvailable && !bindingWechat"
              class="login-link"
              theme="default"
              variant="text"
              size="medium"
              role="button"
              tabindex="0"
              aria-label="微信注册"
              @click="goLoginWechatRegister()"
              @keydown.enter.space.prevent="goLoginWechatRegister()"
            >
              微信注册
            </t-button>
            <!-- #endif -->
          </view>
        </view>
      </template>
    </AuthJourney>
  </PageShell>
</template>

<script>
import TTabPanel from '@tdesign/uniapp/tab-panel/tab-panel.vue';
import TTabs from '@tdesign/uniapp/tabs/tabs.vue';
import TButton from '@tdesign/uniapp/button/button.vue';
import VisitChoice from '@/components/login/VisitChoice.vue';
import AuthJourney from '@/components/login/AuthJourney.vue';
// #ifdef H5 || APP-PLUS
import WechatBridgeLogin from '@/pages/login/components/WechatBridgeLogin.vue';
// #endif
import PageShell from '@/components/PageShell.vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseField from '@/components/BaseField.vue';
import {
  actionLabel, clearInterceptIntent, keepCancelledEditor, peekInterceptIntent,
} from '@/services/authGuard';
import { cancelLogin, canReturnToGuestPage, guestReturnDestination } from '@/services/authJourney';
import { CAPABILITIES, isCapabilityEnabled } from '@/services/capabilities';
import { notify } from '@/services/feedback';
import * as loginService from '@/services/login';
import * as platform from '@/services/platform';
import {
  goLoginForget, goLoginRegister, goLoginWechatRegister, ROUTES,
} from '@/services/navigation';
import { applyFieldErrors, readableErrorMessage } from '@/utils/apiError';
import { loginWithPhone, requestPhoneCode } from '@/services/phoneAuth';
import { prepareGuestBack, takeRecoveredUsername } from '@/services/login/formNavigation';
import profileRecovery from './mixin/profileRecovery';

const PHONE_CODE_LOGIN_ENABLED = import.meta.env.VITE_PHONE_CODE_LOGIN_ENABLED === 'true';

function readXhsLoginAvailable() {
  if (!('isXhsMiniProgram' in platform) || typeof platform.isXhsMiniProgram !== 'function') {
    return false;
  }
  if (!platform.isXhsMiniProgram()) return false;
  const cap = CAPABILITIES && CAPABILITIES.XHS_AUTH;
  return Boolean(cap && isCapabilityEnabled(cap));
}

export default {
  name: 'LoginPage',
  components: {
    VisitChoice,
    AuthJourney,
    // #ifdef H5 || APP-PLUS
    WechatBridgeLogin,
    // #endif
    PageShell,
    BaseButton,
    BaseField,
    TTabPanel,
    TTabs,
    TButton,
  },
  mixins: [profileRecovery],
  data() {
    return {
      wechatLoginAvailable: isCapabilityEnabled(CAPABILITIES.WECHAT_AUTH),
      xhsLoginAvailable: readXhsLoginAvailable(),
      accountLoginSelected: false,
      goLoginRegister,
      goLoginWechatRegister,
      phoneCodeLoginEnabled: PHONE_CODE_LOGIN_ENABLED,
      intent: null,
      loginMode: PHONE_CODE_LOGIN_ENABLED ? 'phone' : 'password',
      phone: '',
      code: '',
      username: '',
      password: '',
      demoCode: '',
      countdown: 0,
      countdownTimer: null,
      sendingCode: false,
      submitting: false,
      cancelling: false,
      loginGeneration: 0,
      profilePending: false,
      errors: {
        phone: '',
        code: '',
        username: '',
        password: '',
      },
    };
  },
  computed: {
    quickLoginAvailable() {
      return this.wechatLoginAvailable || this.xhsLoginAvailable;
    },
    loginLead() {
      if (this.bindingWechat) return '验证后再确认绑定。';
      if (!this.accountLoginSelected) {
        if (this.wechatLoginAvailable) return '用微信登录，或选择账号密码。';
        if (this.xhsLoginAvailable) return '用小红书一键登录，或选择账号密码。';
      }
      return '使用用户名和密码登录，注册时用邮箱验证。';
    },
    canUsePhoneLogin() {
      return this.phoneCodeLoginEnabled && !this.bindingWechat;
    },
    bindingWechat() {
      return this.intent?.action === 'wechat_bind';
    },
    showLoginAlternatives() {
      return this.bindingWechat || !this.quickLoginAvailable || this.accountLoginSelected;
    },
    registrationLabel() {
      return this.quickLoginAvailable ? '邮箱注册' : '用户注册';
    },
    intentVoluntary() {
      return Boolean(this.intent?.voluntary);
    },
    intentText() {
      if (!this.intent) return '';
      if (this.bindingWechat) return '请先验证已有账号，再将当前微信绑定到这份档案。';
      if (this.intent.action === 'bookmark_entry') return '登录后将这个词条加入收藏。';
      if (this.intentVoluntary) return '验证身份后返回「我的」。';
      return `你刚才想${actionLabel(this.intent.action)}，验证身份后会回到原来的位置。`;
    },
    guestReturnLabel() {
      return canReturnToGuestPage() || guestReturnDestination(this.intent)
        ? '暂不登录，返回浏览' : '暂不登录，先去查词';
    },
  },
  onLoad(query = {}) {
    this.intent = peekInterceptIntent();
    this.profilePending = this.claimProfileRetry(query);
    if (this.bindingWechat) this.openAccountLogin();
  },
  onReady() {
    if (canReturnToGuestPage()) return;
    const destination = guestReturnDestination(this.intent);
    this.removeGuestBack = prepareGuestBack(destination?.url || ROUTES.search, this.cancelLogin);
  },
  onShow() {
    if (this.profilePending && this.profileKey !== loginService.pendingLoginProfileKey()) {
      this.profilePending = false;
    }
    this.wechatLoginAvailable = isCapabilityEnabled(CAPABILITIES.WECHAT_AUTH);
    this.xhsLoginAvailable = readXhsLoginAvailable();
    const recovered = takeRecoveredUsername();
    if (recovered) {
      this.username = recovered;
      this.password = '';
      this.openAccountLogin();
    }
  },
  onBackPress(event) {
    if (event?.from === 'navigateBack') return false;
    this.cancelLogin();
    return true;
  },
  onHide() {
    this.loginGeneration += 1;
  },
  onUnload() {
    this.loginGeneration += 1;
    this.removeGuestBack?.();
    this.clearCountdown();
    // Browser/native back can pop this page without calling onBackPress.
    if (!this.cancelling) this.cancelOwnedProfile();
    if (!this.intent || this.cancelling || uni.getStorageSync('token')) return;
    const current = peekInterceptIntent();
    if (current?.action === this.intent.action && current.createdAt === this.intent.createdAt) {
      if (current.ownerId) keepCancelledEditor(current);
      clearInterceptIntent();
    }
  },
  methods: {
    forgotPassword() {
      goLoginForget();
    },
    async retryProfile() {
      if (this.submitting) return;
      if (!this.profileKey || this.profileKey !== loginService.pendingLoginProfileKey()) {
        this.profilePending = false;
        return;
      }
      this.submitting = true;
      try {
        await loginService.retryLoginProfile(this.profileKey);
      } finally {
        this.submitting = false;
        this.profilePending = this.profileKey === loginService.pendingLoginProfileKey();
      }
    },
    cancelLogin() {
      if (this.cancelling) return;
      this.loginGeneration += 1;
      this.cancelling = true;
      const bridge = this.$refs.wechatBridge;
      const intent = bridge?.attempt?.intent;
      bridge?.cancel();
      this.cancelOwnedProfile();
      cancelLogin(intent === undefined ? this.intent : intent);
    },
    cancelBridgeLogin(intent) {
      this.cancelling = true;
      cancelLogin(intent);
    },
    async startWechatLogin() {
      if (this.submitting) return;
      this.wechatLoginAvailable = isCapabilityEnabled(CAPABILITIES.WECHAT_AUTH);
      if (!this.wechatLoginAvailable) {
        this.openAccountLogin();
        return;
      }
      this.submitting = true;
      try {
        const generation = this.loginGeneration;
        await loginService.mpLogin(this.openAccountLogin, {
          isCurrent: () => generation === this.loginGeneration,
          onProfilePending: this.onProfilePending,
          onProfileRetry: this.onProfileRetry,
        });
      } finally {
        this.submitting = false;
      }
    },
    async startXhsLogin() {
      if (this.submitting) return;
      this.xhsLoginAvailable = readXhsLoginAvailable();
      if (!this.xhsLoginAvailable || !('xhsLogin' in loginService)) {
        notify({ title: '当前环境暂不支持小红书快捷登录', icon: 'none' });
        this.openAccountLogin();
        return;
      }
      this.submitting = true;
      try {
        const generation = this.loginGeneration;
        await loginService.xhsLogin(this.openAccountLogin, {
          isCurrent: () => generation === this.loginGeneration,
          onProfilePending: this.onProfilePending,
          onProfileRetry: this.onProfileRetry,
        });
      } finally {
        this.submitting = false;
      }
    },
    openAccountLogin() {
      this.changeMode('password');
      this.accountLoginSelected = true;
    },
    toggleAccountLogin() {
      if (this.accountLoginSelected) {
        this.accountLoginSelected = false;
      } else {
        this.openAccountLogin();
      }
    },
    changeMode(event) {
      const value = event?.detail?.value ?? event?.value ?? event?.detail ?? event;
      const nextMode = value ?? 'phone';
      const resolvedMode = nextMode === 'phone' && !this.phoneCodeLoginEnabled
        ? 'password'
        : nextMode;
      if (resolvedMode === this.loginMode) return;
      this.loginMode = resolvedMode;
      // 两种模式字段互斥，切走时清空错误，避免隐藏字段的旧错误阻塞提交。
      this.errors = {
        phone: '',
        code: '',
        username: '',
        password: '',
      };
    },
    clearFieldError(field) {
      this.errors[field] = '';
    },
    clearCountdown() {
      if (this.countdownTimer) clearInterval(this.countdownTimer);
      this.countdownTimer = null;
    },
    startCountdown(seconds) {
      this.clearCountdown();
      this.countdown = Number(seconds) || 60;
      this.countdownTimer = setInterval(() => {
        this.countdown -= 1;
        if (this.countdown <= 0) this.clearCountdown();
      }, 1000);
    },
    async sendPhoneCode() {
      if (!this.canUsePhoneLogin) return;
      if (this.countdown > 0 || this.sendingCode) return;
      const phone = String(this.phone || '').trim();
      this.errors.phone = phone ? '' : '请输入手机号';
      if (!phone) return;
      this.sendingCode = true;
      this.demoCode = '';
      try {
        const response = await requestPhoneCode(phone);
        this.demoCode = response.delivery === 'demo' ? response.demo_code : '';
        this.startCountdown(response.retry_after);
        uni.showToast({ title: this.demoCode ? '演示码已生成' : '短信已发送', icon: 'success' });
      } catch (error) {
        this.errors.phone = error.message || '验证码发送失败';
      } finally {
        this.sendingCode = false;
      }
    },
    async phoneLogin() {
      if (!this.canUsePhoneLogin) return;
      const phone = String(this.phone || '').trim();
      const code = String(this.code || '').trim();
      this.errors.phone = phone ? '' : '请输入手机号';
      this.errors.code = code ? '' : '请输入验证码';
      if (this.errors.phone || this.errors.code) return;
      this.$refs.wechatBridge?.cancel();
      this.submitting = true;
      try {
        await loginWithPhone(phone, code);
      } catch (error) {
        if (!applyFieldErrors(this.errors, error, ['phone', 'code'])) {
          uni.showToast({ title: readableErrorMessage(error) || '登录失败', icon: 'none' });
        }
      } finally {
        this.submitting = false;
      }
    },
    async passwordLogin() {
      if (this.submitting) return;
      const username = String(this.username || '').trim();
      const { password } = this;
      this.errors.username = username ? '' : '请输入用户名';
      this.errors.password = password ? '' : '请输入密码';
      if (this.errors.username || this.errors.password) return;
      this.$refs.wechatBridge?.cancel();
      this.submitting = true;
      try {
        const generation = this.loginGeneration;
        await loginService.normalLogin(username, password, {
          isCurrent: () => generation === this.loginGeneration,
          onProfilePending: this.onProfilePending,
          onProfileRetry: this.onProfileRetry,
        });
      } finally {
        this.submitting = false;
      }
    },
  },
};
</script>

<style scoped>
.intent-banner {
  margin-top: 26rpx;
  padding: 18rpx 20rpx;
  border-left: 5rpx solid var(--immersive-accent-color);
  background: var(--immersive-surface-color);
}

.intent-kicker {
  color: var(--immersive-accent-color);
  font-size: 20rpx;
  font-weight: 800;
  letter-spacing: 3rpx;
}

.intent-copy {
  margin-top: 6rpx;
  color: var(--on-immersive-muted-color);
  font-size: 24rpx;
  line-height: 1.5;
}

.login-tabs {
  display: block;
  margin-top: -4rpx;
}

.login-form {
  display: flex;
  flex-direction: column;
  margin-top: 24rpx;
}

.login-tabs.login-alternative--hidden,
.login-form.login-alternative--hidden {
  display: none;
}

.demo-code {
  padding: 14rpx 18rpx;
  background: var(--surface-subtle-color);
  color: var(--warning-color);
  font-size: 23rpx;
}

.demo-code text {
  font-weight: 900;
  letter-spacing: 4rpx;
}

.login-choice {
  display: flex;
  flex-direction: column;
  gap: var(--space-2);
  margin-bottom: var(--space-3);
}

.browse-first {
  display: flex;
  width: 100%;
  margin: 0;
  --td-button-medium-font: 700 28rpx / 40rpx var(--td-font-family);
  --td-button-medium-height: 80rpx;
  --td-button-primary-text-color: var(--accent-color);
  --td-button-primary-text-active-bg-color: var(--accent-subtle-color);
  color: var(--accent-color);
}

.login-links {
  display: flex;
  justify-content: center;
  gap: var(--space-1);
  margin-top: 2rpx;
  color: var(--muted-color);
}

.login-link {
  min-width: 132rpx;
  margin: 0;
  --td-button-medium-font: 600 24rpx / 36rpx var(--td-font-family);
  --td-button-medium-height: 80rpx;
  --td-button-default-color: var(--muted-color);
  --td-button-default-text-active-bg-color: var(--surface-subtle-color);
}

:deep(.auth-page) {
  background: linear-gradient(
    180deg,
    var(--accent-subtle-color) 0%,
    var(--page-color) 36%,
    var(--surface-subtle-color) 100%
  );
}
</style>
