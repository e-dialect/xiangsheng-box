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

      <!-- #ifdef H5 || APP-PLUS -->
      <WechatBridgeLogin
        v-if="!bindingWechat"
        ref="wechatBridge"
        :disabled="submitting"
        :imported-accounts="importedAccounts"
        :original-available="accountAvailability === 'enabled'"
        @cancel="cancelBridgeLogin"
        @profile-pending="onProfilePending"
        @profile-retry="onProfileRetry"
      />
      <!-- #endif -->

      <view
        v-if="importedAccounts && showLoginAlternatives"
        class="account-source"
      >
        <view class="account-source__choices">
          <BaseButton
            v-if="accountAvailability === 'enabled'"
            :variant="accountType === 'hinghwa' ? 'primary' : 'ghost'"
            :disabled="submitting"
            text="兴化语记原账号"
            @click="selectAccountType('hinghwa')"
          />
          <BaseButton
            :variant="accountType === 'site' ? 'primary' : 'ghost'"
            :disabled="submitting"
            text="本站测试账号"
            @click="selectAccountType('site')"
          />
        </view>
        <view
          class="account-source__note"
          role="status"
        >
          {{ accountNote }}
        </view>
        <BaseButton
          v-if="accountAvailability === 'failed'"
          variant="ghost"
          :disabled="submitting"
          text="重新检查原账号登录"
          @click="checkAccountAvailability"
        />
      </view>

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
        v-else-if="canUsePasswordLogin"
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
          {{ accountType === 'hinghwa' ? '使用原账号登录' : '账号密码登录' }}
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
            <!-- #ifdef H5 -->
            <a
              v-if="originalRecoveryLink"
              class="login-link login-link--recovery"
              :href="originalRecoveryLink"
              target="_blank"
              rel="noopener noreferrer"
              referrerpolicy="no-referrer"
            >
              忘记密码？去兴化语记正式站找回
            </a>
            <!-- #endif -->
            <t-button
              v-if="canUsePasswordLogin && !originalRecoveryLink"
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
              v-if="!bindingWechat && accountType === 'site'"
              class="login-link"
              theme="default"
              variant="text"
              size="medium"
              role="button"
              tabindex="0"
              :aria-label="registrationLabel"
              @click="toRegisterPage()"
              @keydown.enter.space.prevent="toRegisterPage()"
            >
              {{ registrationLabel }}
            </t-button>
            <!-- #ifdef MP-WEIXIN -->
            <t-button
              v-if="wechatLoginAvailable && !bindingWechat && accountType === 'site'"
              class="login-link"
              theme="default"
              variant="text"
              size="medium"
              role="button"
              tabindex="0"
              aria-label="微信注册"
              @click="toWechatRegisterPage()"
              @keydown.enter.space.prevent="toWechatRegisterPage()"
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
import AuthJourney from '@/pages/login/components/AuthJourney.vue';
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
import {
  getHinghwaLoginAvailability, hinghwaPasswordLogin, mpLogin, normalLogin,
  pendingLoginProfileKey, retryLoginProfile,
} from '@/services/login';
import { toForgetPage, toRegisterPage, toWechatRegisterPage } from '@/routers/login';
import { applyFieldErrors, readableErrorMessage } from '@/utils/apiError';
import { loginWithPhone, requestPhoneCode } from '@/services/phoneAuth';
import { ROUTES } from '@/services/navigation';
import { isH5Runtime } from '@/services/platform';
import { setClipboard } from '@/utils/clipboard';
import { prepareGuestBack, takeRecoveredUsername } from './formNavigation';
import profileRecovery from './mixin/profileRecovery';

const PHONE_CODE_LOGIN_ENABLED = import.meta.env.VITE_PHONE_CODE_LOGIN_ENABLED === 'true';
const ORIGINAL_RECOVERY = import.meta.env.VITE_ORIGINAL_RECOVERY_URL || '';

export default {
  name: 'LoginPage',
  components: {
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
    const importedAccounts = import.meta.env.VITE_TEST_ACCOUNT_SNAPSHOT === '1';
    return {
      wechatLoginAvailable: isCapabilityEnabled(CAPABILITIES.WECHAT_AUTH),
      importedAccounts,
      accountType: importedAccounts ? '' : 'site',
      accountAvailability: 'idle',
      loginClosed: false,
      accountLoginSelected: false,
      toRegisterPage,
      toWechatRegisterPage,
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
    loginLead() {
      if (this.bindingWechat) return '验证后再确认绑定。';
      if (!this.importedAccounts) return '注册或找回密码时使用邮箱验证。';
      return this.wechatLoginAvailable && !this.accountLoginSelected
        ? '可用原来绑定的微信一键登录。' : '';
    },
    accountNote() {
      if (this.accountType === 'hinghwa') return '原用户名和密码由正式站核验，测试站不保存密码。';
      if (this.accountAvailability === 'idle' || this.accountAvailability === 'checking') {
        return '正在检查原账号登录是否可用…';
      }
      if (this.accountAvailability === 'failed') return '暂时无法检查原账号登录。本站测试账号可照常登录。';
      if (this.accountAvailability === 'disabled') return '原账号密码登录暂未开放。这里使用本站测试账号。';
      return '请使用在本站注册的用户名和密码。';
    },
    canUsePhoneLogin() {
      return this.phoneCodeLoginEnabled && !this.bindingWechat && this.accountType === 'site';
    },
    canUsePasswordLogin() {
      return this.accountType === 'site' || (this.accountType === 'hinghwa' && this.accountAvailability === 'enabled');
    },
    originalRecoveryLink() {
      return this.accountType === 'hinghwa' && this.canUsePasswordLogin && isH5Runtime()
        ? ORIGINAL_RECOVERY : '';
    },
    bindingWechat() {
      return this.intent?.action === 'wechat_bind';
    },
    showLoginAlternatives() {
      return this.bindingWechat || !this.wechatLoginAvailable || this.accountLoginSelected;
    },
    registrationLabel() {
      return this.wechatLoginAvailable ? '邮箱注册' : '用户注册';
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
    if (this.importedAccounts && !this.profilePending) this.checkAccountAvailability();
  },
  onReady() {
    if (canReturnToGuestPage()) return;
    const destination = guestReturnDestination(this.intent);
    this.removeGuestBack = prepareGuestBack(destination?.url || ROUTES.search, this.cancelLogin);
  },
  onShow() {
    if (this.profilePending && this.profileKey !== pendingLoginProfileKey()) {
      this.profilePending = false;
    }
    this.wechatLoginAvailable = isCapabilityEnabled(CAPABILITIES.WECHAT_AUTH);
    const recovered = takeRecoveredUsername();
    if (recovered) {
      this.selectAccountType('site');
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
    this.loginClosed = true;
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
    async checkAccountAvailability() {
      if (!this.importedAccounts || this.accountAvailability === 'checking' || this.submitting) return;
      this.accountAvailability = 'checking';
      let availability;
      try {
        availability = await getHinghwaLoginAvailability() ? 'enabled' : 'disabled';
      } catch {
        availability = 'failed';
      }
      if (this.loginClosed || this.cancelling) return;
      this.accountAvailability = availability;
      if (!this.accountType) {
        this.accountType = availability === 'enabled' ? 'hinghwa' : 'site';
        if (this.accountType === 'hinghwa') this.changeMode('password');
      }
    },
    selectAccountType(type) {
      if (type === this.accountType || this.submitting) return;
      if (type !== 'site' && (type !== 'hinghwa' || this.accountAvailability !== 'enabled')) return;
      this.accountType = type;
      this.username = '';
      this.password = '';
      this.errors.username = '';
      this.errors.password = '';
      if (type === 'hinghwa') this.changeMode('password');
    },
    forgotPassword() {
      if (this.accountType === 'hinghwa' && ORIGINAL_RECOVERY) {
        uni.showModal({
          title: '找回兴化语记原账号密码',
          content: '请复制正式站找回密码的链接，用浏览器打开。修改后可用新密码回到这里登录。',
          confirmText: '复制链接',
          success: ({ confirm }) => { if (confirm) setClipboard(ORIGINAL_RECOVERY); },
        });
      } else if (this.accountType === 'site') {
        toForgetPage();
      } else {
        uni.showToast({ title: '本站暂未配置原账号找回入口', icon: 'none' });
      }
    },
    async retryProfile() {
      if (this.submitting) return;
      if (!this.profileKey || this.profileKey !== pendingLoginProfileKey()) {
        this.profilePending = false;
        return;
      }
      this.submitting = true;
      try {
        await retryLoginProfile(this.profileKey);
      } finally {
        this.submitting = false;
        this.profilePending = this.profileKey === pendingLoginProfileKey();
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
        await mpLogin(this.openAccountLogin, {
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
      try {
        const response = await requestPhoneCode(phone);
        this.demoCode = response.demo_code || '';
        this.startCountdown(response.retry_after);
        uni.showToast({ title: '验证码已生成', icon: 'success' });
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
      if (this.submitting || !this.canUsePasswordLogin) return;
      const username = String(this.username || '').trim();
      const { password } = this;
      this.errors.username = username ? '' : '请输入用户名';
      this.errors.password = password ? '' : '请输入密码';
      if (this.errors.username || this.errors.password) return;
      this.$refs.wechatBridge?.cancel();
      this.submitting = true;
      try {
        const generation = this.loginGeneration;
        const login = this.accountType === 'hinghwa' ? hinghwaPasswordLogin : normalLogin;
        await login(username, password, {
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

.account-source__choices {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.account-source__note {
  margin-top: var(--space-2);
  color: var(--muted-color);
  font-size: 26rpx;
  line-height: 1.6;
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

.login-link--recovery {
  display: flex;
  min-height: 88rpx;
  align-items: center;
  color: var(--muted-color);
  font-size: 25rpx;
  text-decoration: underline;
  text-underline-offset: 5rpx;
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
