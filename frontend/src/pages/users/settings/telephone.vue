<template>
  <PageShell
    title="修改手机"
    :back-fallback="ROUTES.userInformation"
  >
    <AccountSettingPanel
      eyebrow="账户与安全"
      mark="机"
      title="更新登录手机号"
      description="请验证新号码。保存后将替换原绑定，不会转移其他账号的内容。"
    >
      <BaseForm
        ref="form"
        :data="form"
        :rules="rules"
      >
        <BaseField
          v-model="form.telephone"
          name="telephone"
          type="tel"
          label="手机号"
          required
          clearable
          placeholder="请输入 11 位手机号"
          :maxlength="11"
          :error="error"
          :disabled="saving || sending"
          @input="clearCode"
        />
        <BaseButton
          variant="ghost"
          text="获取换绑验证码"
          :disabled="sending || saving || form.telephone === currentTelephone"
          :loading="sending"
          @click="sendCode"
        />
        <view v-if="demoCode">
          Demo 验证码：{{ demoCode }}
        </view>
        <BaseField
          v-model="form.code"
          name="code"
          type="number"
          label="换绑验证码"
          required
          :maxlength="6"
          placeholder="请输入六位验证码"
          :disabled="saving || sending"
        />
        <BaseButton
          block
          text="保存手机号"
          :disabled="saving || sending || !form.code || form.telephone === currentTelephone"
          :loading="saving"
          @click="savePhone"
        />
      </BaseForm>
    </AccountSettingPanel>
  </PageShell>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseField from '@/components/BaseField.vue';
import BaseForm from '@/components/BaseForm.vue';
import PageShell from '@/components/PageShell.vue';
import AccountSettingPanel from '@/pages/users/settings/components/AccountSettingPanel.vue';
import { notify, notifySuccess } from '@/services/feedback';
import { goBack, goLogin, ROUTES } from '@/services/navigation';
import { resolveSessionUserId } from '@/services/session';
import { requestPhoneCode } from '@/services/phoneAuth';
import { changeUserInfo } from '@/services/user';

const app = getApp();

function fieldErrorMessage(error, field) {
  const item = error?.data?.[field] || error?.data?.user?.[field];
  if (typeof item === 'string') return item;
  if (item?.message) return item.message;
  return '';
}

export default {
  name: 'ChangeTelephone',
  components: {
    AccountSettingPanel, BaseButton, BaseField, BaseForm, PageShell,
  },
  data() {
    return {
      ROUTES,
      sending: false,
      generation: 0,
      demoCode: '',
      form: { code: '', telephone: app.globalData.userInfo?.telephone || '' },
      rules: {
        telephone: [{
          validator: (value) => /^1\d{10}$/.test(String(value || '')),
          message: '请输入正确格式的手机号码',
        }],
      },
      error: '',
      saving: false,
    };
  },
  computed: {
    currentTelephone() {
      return app.globalData.userInfo?.telephone || '';
    },
  },
  onShow() {
    if (!resolveSessionUserId()) {
      goLogin({}, { reset: true });
      return;
    }
    this.form.telephone = this.currentTelephone;
    this.error = '';
  },
  onHide() {
    this.clearCode();
  },
  onUnload() {
    this.clearCode();
  },
  methods: {
    clearCode() {
      this.generation += 1;
      this.form.code = '';
      this.demoCode = '';
      this.error = '';
    },
    async sendCode() {
      if (this.sending || this.saving) return;
      this.clearCode();
      const { generation } = this;
      this.sending = true;
      try {
        const result = await requestPhoneCode(this.form.telephone, { bind: true });
        if (this.generation !== generation) return;
        this.demoCode = result.delivery === 'demo' ? result.demo_code : '';
        notifySuccess(this.demoCode ? '演示码已生成' : '短信已发送');
      } catch (error) {
        if (this.generation === generation) this.error = error.message || '发送失败，请稍后重试';
      } finally {
        this.sending = false;
      }
    },
    async savePhone() {
      if (this.sending || this.saving) return;
      const { generation } = this;
      const valid = await this.$refs.form.validate();
      if (valid !== true) return;
      const telephone = String(this.form.telephone || '').trim();
      if (!/^1\d{10}$/.test(telephone)) {
        this.error = '请输入正确格式的手机号码';
        return;
      }
      const code = String(this.form.code || '').trim();
      if (!/^\d{6}$/.test(code)) {
        this.error = '请输入六位换绑验证码';
        return;
      }
      if (this.generation !== generation || this.saving) return;
      this.error = '';
      this.saving = true;
      try {
        await changeUserInfo(resolveSessionUserId(), { telephone, phone_code: code });
        if (this.generation !== generation) return;
        this.clearCode();
        notifySuccess('修改成功');
        goBack(ROUTES.userInformation);
      } catch (error) {
        if (this.generation !== generation) return;
        this.error = fieldErrorMessage(error, 'telephone') || error?.message || '保存失败，请检查网络后重试';
        notify({ title: this.error });
      } finally {
        this.saving = false;
      }
    },
  },
};
</script>
