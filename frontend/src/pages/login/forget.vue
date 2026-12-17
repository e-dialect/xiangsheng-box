<template>
  <PageShell
    title="忘记密码"
    :back-fallback="loginRoute"
    content-class="auth-page"
  >
    <AuthJourney
      eyebrow="找回乡声档案"
      :title="journeyTitle"
      :lead="journeyLead"
      :step="steps + 1"
      :step-total="2"
      :step-label="steps === 0 ? '确认账号' : '设置新密码'"
    >
      <view
        v-if="steps === 0"
        class="auth-form"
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
        <BaseButton
          block
          :loading="checking"
          @click="next"
        >
          下一步
        </BaseButton>
      </view>

      <view
        v-else
        class="auth-form"
      >
        <BaseField
          v-model="password"
          name="password"
          label="新密码"
          type="password"
          placeholder="请输入新密码"
          required
          :error="errors.password"
          @input="clearFieldError('password')"
        />
        <BaseField
          v-model="repeatedPassword"
          name="repeatedPassword"
          label="重复密码"
          type="password"
          placeholder="请重复新密码"
          required
          :error="errors.repeatedPassword"
          @input="clearFieldError('repeatedPassword')"
        />
        <view
          class="identity-proof"
          role="note"
        >
          <view class="identity-proof__label">
            正在找回
          </view>
          <view class="identity-proof__value">
            {{ username }}
          </view>
          <view class="identity-proof__note">
            {{ emailMasked === '***' ? '如果用户名已绑定邮箱，请在邮箱中查收验证码。' : '验证码将发送到 ' + emailMasked }}
          </view>
        </view>

        <view class="code-row">
          <view class="code-field">
            <BaseField
              v-model="code"
              name="code"
              label="验证码"
              placeholder="请输入验证码"
              required
              :error="errors.code"
              @input="clearFieldError('code')"
            />
          </view>
          <BaseButton
            class="code-button"
            variant="ghost"
            size="medium"
            :disabled="Boolean(codeRequest)"
            @click="getCode"
          >
            {{ sendCodeMsg }}
          </BaseButton>
        </view>
        <BaseButton
          block
          :loading="submitting"
          @click="reset"
        >
          重置密码
        </BaseButton>
        <t-button
          class="auth-step-back"
          theme="default"
          variant="text"
          size="medium"
          role="button"
          tabindex="0"
          aria-label="返回修改用户名"
          @click="returnToAccountStep"
          @keydown.enter.space.prevent="returnToAccountStep"
        >
          返回修改用户名
        </t-button>
      </view>
      <view
        v-if="alternateRecovery"
        class="recovery-help"
      >
        <text>收不到验证码？如果你曾在另一入口绑定邮箱，也可以在那里重设密码，再回来登录。</text>
        <!-- #ifdef H5 -->
        <a
          class="recovery-link"
          :href="recoveryUrl"
          target="_blank"
          rel="noopener noreferrer"
          referrerpolicy="no-referrer"
        >打开备用邮箱找回</a>
        <!-- #endif -->
        <!-- #ifndef H5 -->
        <BaseButton
          variant="ghost"
          text="复制备用邮箱找回链接"
          @click="copyRecovery"
        />
        <!-- #endif -->
      </view>
    </AuthJourney>
  </PageShell>
</template>

<script>
import rawRequest from '@/utils/rawRequest';
import TButton from '@tdesign/uniapp/button/button.vue';
import AuthJourney from '@/components/login/AuthJourney.vue';
import PageShell from '@/components/PageShell.vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseField from '@/components/BaseField.vue';
import {
  getEmailByUsername,
  requestPasswordResetCode,
  resetPassword,
} from '@/services/user';
import { confirm, notify, notifySuccess } from '@/services/feedback';
import { applyFieldErrors, readableErrorMessage } from '@/utils/apiError';
import { goBack, openPage, ROUTES } from '@/services/navigation';
import { openSecondStep, previousForm, returnAfterPasswordReset } from '@/services/login/formNavigation';
import getCodeMixin from './mixin/getCodeMixin';

export default {
  name: 'ForgetPage',
  components: {
    AuthJourney, PageShell, BaseButton, BaseField, TButton,
  },
  mixins: [getCodeMixin],
  data() {
    return {
      loginRoute: ROUTES.login,
      recoveryUrl: import.meta.env.VITE_ORIGINAL_RECOVERY_URL || '',
      alternateRecovery: false,
      skipLookup: false,
      username: '',
      emailMasked: '',
      steps: 0,
      password: '',
      repeatedPassword: '',
      code: '',
      checking: false,
      formGeneration: 0,
      submitting: false,
      errors: {
        username: '',
        password: '',
        repeatedPassword: '',
        code: '',
      },
    };
  },
  onLoad(query = {}) {
    this.recoveryCheck = this.loadRecoveryHelp();
    if (String(query.step) === '2') {
      const first = previousForm(ROUTES.loginForget);
      if (!first?.username || !first.emailMasked) {
        openPage(ROUTES.loginForget, {}, { replace: true });
        return;
      }
      this.username = first.username;
      this.emailMasked = first.emailMasked;
      this.steps = 1;
      this.shareCodeRequests(first);
    } else {
      this.username = String(query.username || previousForm(ROUTES.login)?.username || '').trim();
    }
  },
  onHide() {
    this.formGeneration += 1;
  },
  onUnload() {
    this.formGeneration += 1;
  },
  computed: {
    codeDestination() {
      return this.steps === 1 ? this.username.trim() : '';
    },
    journeyTitle() {
      return this.steps === 0 ? '确认用户名' : '设置新密码';
    },
    journeyLead() {
      if (this.steps === 0) return '输入登录时使用的用户名，再通过已绑定的邮箱验证身份。';
      return '设置新密码后，你的录音、收藏和贡献记录都会原样保留。';
    },
  },
  methods: {
    async loadRecoveryHelp() {
      this.skipLookup = true;
      try {
        const settings = await rawRequest.get('/login/hinghwa/availability', {}, {
          auth: false, visitor: false, loading: false, silent: true, timeout: 4000,
        });
        this.alternateRecovery = settings?.enabled === true
          && /^https:\/\/[^/\s]+/.test(this.recoveryUrl);
        this.skipLookup = settings?.enabled !== false;
      } catch { /* Normal verification can continue without an account lookup. */ }
    },
    async copyRecovery() {
      if (!this.alternateRecovery) return;
      const { recoveryUrl, formGeneration } = this;
      const approved = await confirm({
        title: '复制找回链接',
        content: '仅复制网址，请在浏览器中打开。链接中不含账号信息。',
        confirmText: '复制',
      });
      if (approved && this.alternateRecovery && this.formGeneration === formGeneration
        && this.recoveryUrl === recoveryUrl) {
        uni.setClipboardData({ data: recoveryUrl });
      }
    },
    returnToAccountStep() {
      goBack(ROUTES.loginForget);
    },
    clearFieldError(field) {
      this.errors[field] = '';
    },
    async next() {
      if (this.checking) return;
      const username = String(this.username || '').trim();
      this.errors.username = username ? '' : '请输入用户名';
      if (this.errors.username) return;

      this.checking = true;
      const generation = this.formGeneration;
      try {
        if (this.recoveryCheck) await this.recoveryCheck;
        if (generation !== this.formGeneration || this.username.trim() !== username) return;
        const res = this.skipLookup ? { email_masked: '***' } : await getEmailByUsername(username);
        if (generation !== this.formGeneration || this.username.trim() !== username) return;
        this.username = username;
        this.emailMasked = res.email_masked;
        openSecondStep(ROUTES.loginForget);
      } catch (error) {
        if (generation !== this.formGeneration || this.username.trim() !== username) return;
        if (!applyFieldErrors(this.errors, error, ['username'])) {
          const title = readableErrorMessage(error, {
            404: '没有找到该账号',
          }) || '查询失败';
          uni.showToast({ title, icon: 'none' });
        }
      } finally {
        this.checking = false;
      }
    },
    async getCode() {
      const username = this.codeDestination;
      await this.sendVerificationCode(
        () => requestPasswordResetCode(username),
        (response) => {
          this.emailMasked = response.email_masked;
          notifySuccess(this.emailMasked === '***' ? '如已绑定邮箱，请查收验证码' : '验证码已发送');
        },
        (error) => {
          if (!applyFieldErrors(this.errors, error, ['username', 'code'])) {
            notify({ title: readableErrorMessage(error) || '验证码发送失败' });
          }
        },
      );
    },
    async reset() {
      if (this.submitting) return;
      const password = String(this.password || '');
      const repeatedPassword = String(this.repeatedPassword || '');
      const code = String(this.code || '').trim();

      this.errors.password = password ? '' : '请输入新密码';
      this.errors.repeatedPassword = repeatedPassword ? '' : '请重复新密码';
      this.errors.code = code ? '' : '请输入验证码';
      if (this.errors.password || this.errors.repeatedPassword || this.errors.code) return;

      if (password.length < 6 || password.length > 32) {
        this.errors.password = '密码长度 6 - 32 位';
        return;
      }
      if (repeatedPassword !== password) {
        this.errors.repeatedPassword = '两次密码不一致';
        return;
      }

      this.submitting = true;
      const generation = this.formGeneration;
      try {
        await resetPassword(this.username, password, code);
        if (generation !== this.formGeneration) return;
        uni.showToast({ title: '重置成功', icon: 'success', duration: 2000 });
        returnAfterPasswordReset(this.username);
      } catch (error) {
        if (generation !== this.formGeneration) return;
        if (!applyFieldErrors(this.errors, error, ['password', 'code'])) {
          uni.showToast({ title: readableErrorMessage(error) || '重置失败', icon: 'none' });
        }
      } finally {
        this.submitting = false;
      }
    },
  },
};
</script>

<style scoped>
.recovery-help {
  display: grid;
  gap: var(--space-2);
  margin-top: var(--space-4);
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
  line-height: 1.7;
}
.recovery-link { color: var(--accent-color); text-decoration: underline; }

.identity-proof {
  padding: 20rpx 22rpx;
  border-left: 5rpx solid var(--accent-color);
  background: var(--accent-subtle-color);
}

.identity-proof__label {
  color: var(--muted-color);
  font-size: 20rpx;
  letter-spacing: 2rpx;
}

.identity-proof__value {
  margin-top: 6rpx;
  color: var(--text-color);
  font-size: var(--font-size-lg);
  font-weight: 800;
  overflow-wrap: anywhere;
}

.identity-proof__note {
  margin-top: 6rpx;
  color: var(--text-secondary-color);
  font-size: var(--font-size-xs);
  line-height: 1.5;
}

.auth-step-back {
  display: flex;
  width: 100%;
  margin: var(--space-1) 0 0;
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
