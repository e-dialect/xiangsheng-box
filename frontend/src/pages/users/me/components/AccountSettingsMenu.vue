<template>
  <view class="account-settings">
    <view
      class="account-settings__heading"
      role="heading"
      aria-level="2"
    >
      {{ appearanceOnly ? '设置' : '账户设置' }}
    </view>
    <view class="account-settings__groups">
      <view class="account-settings__group">
        <view
          class="account-settings__title"
          role="heading"
          aria-level="3"
        >
          显示偏好
        </view>
        <t-cell
          title="外观设置"
          description="明暗、配色、字号、主题与拼音"
          arrow
          hover
          aria-label="外观设置，调整明暗、配色、字号、主题与拼音"
          role="button"
          tabindex="0"
          @click="$emit('appearance')"
          @keydown.enter.space.prevent="$emit('appearance')"
        />
      </view>

      <view
        v-if="!appearanceOnly"
        class="account-settings__group"
      >
        <view
          class="account-settings__title"
          role="heading"
          aria-level="3"
        >
          账户与安全
        </view>
        <t-cell
          v-if="username"
          title="登录用户名"
          :description="username"
        />
        <t-cell
          title="邮箱"
          :description="email ? `已绑定：${email}` : '未绑定，用于找回账号'"
          arrow
          hover
          :aria-label="email ? `邮箱，已绑定 ${email}` : '邮箱，未绑定'"
          role="button"
          tabindex="0"
          @click="$emit('email')"
          @keydown.enter.space.prevent="$emit('email')"
        />
        <t-cell
          v-if="!originalAccount || hasPassword"
          :title="passwordAction"
          :description="passwordNote"
          arrow
          hover
          :aria-label="`${passwordAction}，${passwordNote}`"
          role="button"
          tabindex="0"
          @click="$emit('password')"
          @keydown.enter.space.prevent="$emit('password')"
        />
        <view
          v-if="showWechatRow"
          class="account-settings__action"
        >
          <view class="account-settings__action-copy">
            <text>微信</text>
            <text class="account-settings__description">
              {{ wechatDescription }}
            </text>
          </view>
          <BaseButton
            v-if="showWechat"
            variant="ghost"
            :text="wechatBound ? '解绑微信' : '绑定微信'"
            :loading="wechatBusy"
            :disabled="wechatBusy"
            @click="$emit('wechat')"
            @keydown.enter.space.prevent="activateActionFromKeyboard($event, 'wechat')"
          />
        </view>
        <view
          v-if="showXhs || xhsBound"
          class="account-settings__action"
        >
          <view class="account-settings__action-copy">
            <text>小红书</text>
            <text class="account-settings__description">
              {{ xhsBound ? '已绑定' : '未绑定' }}
            </text>
          </view>
          <BaseButton
            v-if="showXhs"
            variant="ghost"
            :text="xhsBound ? '解绑小红书' : '绑定小红书'"
            :loading="xhsBusy"
            :disabled="xhsBusy"
            @click="$emit('xhs')"
            @keydown.enter.space.prevent="activateActionFromKeyboard($event, 'xhs')"
          />
        </view>
      </view>

      <view
        v-if="!appearanceOnly"
        class="account-settings__group"
      >
        <view
          class="account-settings__title"
          role="heading"
          aria-level="3"
        >
          当前会话
        </view>
        <view class="account-settings__action">
          <text class="account-settings__description">
            退出后回到游客模式，本地草稿仍会保留。
          </text>
          <BaseButton
            variant="danger-ghost"
            text="退出登录"
            @click="$emit('logout')"
            @keydown.enter.space.prevent="activateActionFromKeyboard($event, 'logout')"
          />
        </view>
      </view>
    </view>
  </view>
</template>

<script>
import TCell from '@tdesign/uniapp/cell/cell.vue';
import BaseButton from '@/components/BaseButton.vue';
import * as platform from '@/services/platform';

function callPlatform(name) {
  return name in platform && typeof platform[name] === 'function'
    ? Boolean(platform[name]())
    : false;
}

export default {
  name: 'AccountSettingsMenu',
  components: { TCell, BaseButton },
  props: {
    appearanceOnly: Boolean,
    username: { type: String, default: '' },
    originalAccount: { type: Boolean, default: false },
    hasPassword: { type: Boolean, default: true },
    email: { type: String, default: '' },
    showWechat: { type: Boolean, default: false },
    wechatBound: { type: Boolean, default: false },
    wechatBusy: { type: Boolean, default: false },
    showXhs: { type: Boolean, default: false },
    xhsBound: { type: Boolean, default: false },
    xhsBusy: { type: Boolean, default: false },
  },
  emits: ['appearance', 'email', 'password', 'wechat', 'xhs', 'logout'],
  computed: {
    isNonWechatMini() {
      const mini = callPlatform('isMiniProgram')
        || callPlatform('isXhsMiniProgram')
        || callPlatform('isQQMiniProgram');
      return mini && !callPlatform('isWechatMiniProgram');
    },
    showWechatRow() {
      return this.showWechat || this.wechatBound || !this.isNonWechatMini;
    },
    wechatDescription() {
      if (this.wechatBound) return '已绑定';
      if (this.showWechat || this.isNonWechatMini) return '未绑定';
      return '未绑定，可在微信小程序中绑定';
    },
    passwordAction() {
      return this.hasPassword ? '修改密码' : '设置密码';
    },
    passwordNote() {
      return this.hasPassword ? '更新登录密码' : '设置后可用用户名和密码登录';
    },
  },
  methods: {
    activateActionFromKeyboard(event, action) {
      // #ifdef H5
      if (event.repeat || (action === 'wechat' && this.wechatBusy) || (action === 'xhs' && this.xhsBusy)) return;
      this.$emit(action);
      // #endif
    },
  },
};
</script>

<style scoped>
.account-settings__heading {
  margin-bottom: var(--space-2);
  font-size: var(--font-size-base);
  font-weight: 700;
}

.account-settings__groups {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(260px, 100%), 1fr));
  align-items: start;
  gap: var(--space-3);
}

.account-settings__group {
  min-width: 0;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-color);
  overflow: hidden;
}

.account-settings__title {
  padding: var(--space-3) var(--space-3) 0;
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
  font-weight: 700;
}

.account-settings__group :deep(.t-cell) {
  min-height: 44px;
  padding: var(--space-3);
  box-sizing: border-box;
  background-color: transparent;
}

.account-settings__group :deep(.t-cell__title) {
  min-width: 0;
}

.account-settings__group :deep(.t-cell__description-text) {
  color: var(--text-secondary-color);
  overflow-wrap: anywhere;
}

.account-settings__group :deep(.t-cell:focus-visible),
.account-settings__action :deep(.base-button:focus-visible) {
  outline: 2px solid var(--accent-color);
  outline-offset: -2px;
}

.account-settings__action {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2) var(--space-3);
  padding: var(--space-3);
}

.account-settings__action-copy {
  display: grid;
  gap: var(--space-1);
}

.account-settings__action :deep(.base-button) {
  min-height: 44px;
}

.account-settings__description {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
  line-height: 1.5;
}

</style>
