<template>
  <PageShell
    title="确认微信登录"
    content-class="auth-page"
  >
    <AuthJourney
      :title="title"
      :lead="lead"
    >
      <view
        v-if="(details || native) && !confirmed"
        class="wechat-confirm"
      >
        <text
          v-if="details"
          class="wechat-confirm__reference"
        >
          核对编号 {{ details.reference }}
        </text>
        <template v-if="stage === 'choose'">
          <BaseButton
            block
            text="绑定已有账号"
            :disabled="busy"
            @click="chooseExisting"
          />
          <BaseButton
            block
            variant="ghost"
            text="创建新账号"
            :loading="busy"
            @click="submit('register')"
          />
        </template>
        <template v-else-if="stage === 'bind'">
          <text
            v-if="account"
            class="wechat-confirm__reference"
          >
            将绑定到 {{ bindingAccountLabel }}
          </text>
          <BaseButton
            v-if="account"
            block
            text="确认绑定当前微信"
            :loading="busy"
            @click="submit('bind')"
          />
          <BaseButton
            block
            variant="ghost"
            :text="account ? '换个账号验证' : '验证已有账号'"
            :disabled="busy"
            @click="verifyAccount"
          />
        </template>
        <BaseButton
          v-else
          block
          :text="native ? '使用已绑定的微信登录' : '确认微信登录'"
          :loading="busy"
          @click="submit('bound')"
        />
      </view>
      <view
        v-if="message"
        class="wechat-confirm__message"
        role="status"
      >
        {{ message }}
      </view>
      <BaseButton
        v-if="detailsFailed"
        block
        variant="ghost"
        text="重新读取登录请求"
        :loading="busy"
        @click="loadDetails"
      />
    </AuthJourney>
  </PageShell>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import PageShell from '@/components/PageShell.vue';
import AuthJourney from '@/pages/login/components/AuthJourney.vue';
import { ORIGINAL_ACCOUNT_LABEL, visibleProfileName } from '@/pages/users/profileIdentity';
import { peekInterceptIntent, saveInterceptIntent } from '@/services/authGuard';
import {
  mpLogin, pendingLoginProfileKey, registerWithWechatCode, resumeInterruptedPageAfterLogin,
} from '@/services/login';
import { goHome, goLogin } from '@/services/navigation';
import { isWechatMiniProgram } from '@/services/platform';
import { clearUserInfo } from '@/services/user';
import {
  bridgeDetails, confirmBridge, getBridgeRequestId, getWechatCode,
} from '@/services/wechatBridge';
import rawRequest from '@/utils/rawRequest';

export default {
  components: { AuthJourney, BaseButton, PageShell },
  data() {
    return {
      requestId: '',
      details: null,
      detailsFailed: false,
      native: false,
      disposed: false,
      profileKey: '',
      stage: 'confirm',
      account: null,
      confirmed: false,
      busy: false,
      message: '',
    };
  },
  computed: {
    bindingAccountLabel() {
      const nickname = visibleProfileName(this.account?.nickname);
      const username = visibleProfileName(this.account?.username);
      if (this.account?.original_account === true) {
        return nickname ? `${nickname}（${ORIGINAL_ACCOUNT_LABEL}）` : ORIGINAL_ACCOUNT_LABEL;
      }
      return username ? `${nickname || username}（${username}）` : nickname || '当前账号';
    },
    destination() {
      return this.details?.channel === 'app' ? '乡声集盒 App' : '网页';
    },
    title() {
      if (this.confirmed) return '已确认微信登录';
      if (this.stage === 'bind') return '绑定已有账号';
      if (this.stage === 'choose') return '这个微信还没有绑定账号';
      return this.details ? `确认登录${this.destination}` : '确认微信登录';
    },
    lead() {
      if (this.confirmed) return this.native ? '微信已绑定到当前账号。' : `请切回${this.destination}继续使用。`;
      if (import.meta.env.VITE_TEST_ACCOUNT_SNAPSHOT === '1') {
        if (this.stage === 'bind') return '核对页面上的账号，再确认绑定。';
        if (this.stage === 'choose') return '已有账号可以先验证登录，再绑定当前微信。原站收藏暂未迁入。';
      }
      if (this.stage === 'bind') return '核对账号后再绑定。原账号的录音和收藏会保留。';
      if (this.stage === 'choose') return '以前有录音或收藏？绑定原账号即可继续使用。';
      if (this.details) return '请核对发起登录页面上的编号。';
      return this.requestId && !this.message ? '正在读取登录请求…' : '请从发起登录的页面重新打开小程序。';
    },
  },
  async onLoad(query = {}) {
    if (!isWechatMiniProgram()) return;
    this.requestId = getBridgeRequestId(query);
    const binding = String(query.bind) === '1';
    this.native = !query.request_id && !query.scene && (binding || String(query.native) === '1');
    if (!this.native) {
      if (!this.requestId) {
        this.message = '登录请求已失效，请重新发起。';
        return;
      }
      if (binding) this.stage = 'bind';
      await this.loadDetails();
      return;
    }
    if (binding) await this.chooseExisting();
    else if (this.native) this.stage = 'choose';
  },
  onUnload() { this.leave(); },
  beforeUnmount() { this.leave(); },
  methods: {
    leave() {
      this.disposed = true;
      if (this.profileKey && pendingLoginProfileKey() === this.profileKey) clearUserInfo();
      this.profileKey = '';
    },
    async loadDetails() {
      if (this.busy) return;
      this.busy = true;
      this.message = '';
      this.detailsFailed = false;
      try {
        this.details = await bridgeDetails(this.requestId);
      } catch (error) {
        this.detailsFailed = error.statusCode !== 410;
        this.message = error.message || '无法读取登录请求，请重试。';
      } finally {
        this.busy = false;
      }
      if (!this.disposed && this.details && this.stage === 'bind') await this.chooseExisting();
    },
    verifyAccount() {
      const context = {};
      if (this.requestId) context.requestId = this.requestId;
      else {
        const previous = peekInterceptIntent();
        if (previous) {
          context.returnIntent = previous.action === 'wechat_bind'
            ? previous.context?.returnIntent : previous;
        }
      }
      saveInterceptIntent({ action: 'wechat_bind', context });
      goLogin();
    },
    async chooseExisting() {
      if (this.busy) return;
      this.stage = 'bind';
      this.message = '';
      this.account = null;
      const id = uni.getStorageSync('id');
      const token = uni.getStorageSync('token');
      if (!id || !token) {
        this.verifyAccount();
        return;
      }
      this.busy = true;
      try {
        const { user } = await rawRequest.get(`/users/${id}`);
        if (uni.getStorageSync('token') === token && String(uni.getStorageSync('id')) === String(id)
          && Number(user?.id) === Number(id) && typeof user.has_password === 'boolean') {
          this.account = user;
        } else {
          this.message = '请重新验证要绑定的账号。';
        }
      } catch (error) {
        this.message = error.message || '无法读取当前账号，请重新验证。';
      } finally {
        this.busy = false;
      }
    },
    async submit(action) {
      if (this.disposed || this.busy || this.confirmed || (!this.details && !this.native)) return;
      if (action === 'bind' && !this.account) return;
      this.busy = true;
      this.message = '';
      const bindingToken = action === 'bind' ? uni.getStorageSync('token') : '';
      if (action === 'bind' && (!bindingToken || String(uni.getStorageSync('id')) !== String(this.account.id))) {
        this.busy = false;
        this.account = null;
        this.message = '当前账号已变更，请重新验证。';
        return;
      }
      const isCurrent = () => !this.disposed && (!bindingToken || (
        uni.getStorageSync('token') === bindingToken && String(uni.getStorageSync('id')) === String(this.account.id)
      ));
      const loginOptions = {
        isCurrent,
        onProfilePending: (key) => { this.profileKey = key; },
        onProfileRetry: () => { this.profileKey = ''; },
      };
      try {
        if (this.native && action === 'bound') {
          await mpLogin(undefined, loginOptions);
        } else if (this.native && action === 'register') {
          await registerWithWechatCode(await getWechatCode(), loginOptions);
        } else if (this.native && action === 'bind') {
          const code = await getWechatCode();
          if (!isCurrent()) return;
          await rawRequest.put(`/users/${this.account.id}/wechat`, {
            jscode: code, overwrite: false,
          });
          if (!isCurrent()) return;
          this.confirmed = true;
          if (!resumeInterruptedPageAfterLogin(this.account.id)) goHome(true);
        } else {
          const result = await confirmBridge(this.requestId, action, this.account?.id, isCurrent);
          if (!isCurrent() || !result) return;
          if (result.status === 'needs_binding') this.stage = 'choose';
          else if (result.status === 'confirmed') this.confirmed = true;
        }
      } catch (error) {
        if (error.statusCode === 410) {
          this.details = null;
          this.stage = 'confirm';
        } else if (error.statusCode === 409 && action === 'register') {
          this.stage = 'confirm';
        }
        this.message = error.message || '微信操作未完成，请重试。';
      } finally {
        this.busy = false;
      }
    },
  },
};
</script>

<style scoped>
.wechat-confirm {
  display: grid;
  gap: var(--space-3);
}

.wechat-confirm__reference,
.wechat-confirm__message {
  color: var(--text-secondary-color);
  text-align: center;
  font-size: 28rpx;
}
</style>
