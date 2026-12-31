import { flushPromises, mount } from '@vue/test-utils';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';

import { clearUserInfo } from '@/services/user';
import {
  normalLogin,
  pendingLoginProfileKey, retryLoginProfile,
} from '@/services/login';
import { cancelLogin } from '@/services/authJourney';
import { clearInterceptIntent, peekInterceptIntent } from '@/services/authGuard';
import { finishPhoneLogin, loginWithPhone, requestPhoneCode } from '@/services/phoneAuth';
import { goLoginForget, goLoginRegister } from '@/services/navigation';

vi.mock('@/services/authGuard', () => ({
  keepCancelledEditor: vi.fn(),
  clearInterceptIntent: vi.fn(),
  actionLabel: vi.fn((action) => ({ record_recording: '录制乡音' }[action] || action)),
  peekInterceptIntent: vi.fn(),
}));

vi.mock('@/services/authJourney', () => ({
  cancelLogin: vi.fn(),
  canReturnToGuestPage: vi.fn(() => false),
  guestReturnDestination: vi.fn(() => null),
}));

vi.mock('@/services/login', () => ({
  pendingLoginProfileKey: vi.fn(() => ''),
  retryLoginProfile: vi.fn(),
  mpLogin: vi.fn(),
  normalLogin: vi.fn(),
}));

vi.mock('@/services/phoneAuth', () => ({
  loginWithPhone: vi.fn(),
  finishPhoneLogin: vi.fn(),
  requestPhoneCode: vi.fn(),
}));

vi.mock('@/services/navigation', async (original) => ({
  ...await original(),
  goLoginForget: vi.fn(),
  goLoginRegister: vi.fn(),
  goLoginWechatRegister: vi.fn(),
}));

vi.mock('@/services/user', () => ({ clearUserInfo: vi.fn() }));

globalThis.getApp = vi.fn(() => ({
  globalData: {
    CustomBar: 64,
    StatusBar: 24,
  },
}));

const { default: LoginPage } = await import('@/pages/login/login.vue');

const phoneCodeLoginEnabled = import.meta.env.VITE_PHONE_CODE_LOGIN_ENABLED === 'true';

function mountLogin(query) {
  const wrapper = mount(LoginPage, {
    global: {
      stubs: {
        PageShell: {
          template: '<div><slot /></div>',
        },
      },
    },
  });
  wrapper.vm.$options.onLoad.call(wrapper.vm, query);
  return wrapper;
}

describe('login page intent', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    pendingLoginProfileKey.mockReturnValue('');
    globalThis.uni = {
      getStorageSync: vi.fn(() => ''),
      onThemeChange: vi.fn(),
      offThemeChange: vi.fn(),
      showToast: vi.fn(),
      showModal: vi.fn(),
      setClipboardData: vi.fn(),
    };
    loginWithPhone.mockResolvedValue({});
  });
  afterEach(() => vi.unstubAllEnvs());

  it('uses one account form and keeps recovery and registration available', async () => {
    peekInterceptIntent.mockReturnValue(null);
    const wrapper = mountLogin();
    wrapper.vm.openAccountLogin();
    await flushPromises();
    expect(wrapper.findAll('.password-form')).toHaveLength(1);
    expect(wrapper.text()).not.toMatch(/原账号|测试账号/);
    await wrapper.setData({ username: 'member', password: 'example-password' });
    await wrapper.vm.passwordLogin();
    expect(normalLogin).toHaveBeenCalledWith('member', 'example-password', expect.any(Object));
    wrapper.vm.forgotPassword();
    expect(goLoginForget).toHaveBeenCalledOnce();
  });

  it('explains the intercepted action and lets the guest return to search', async () => {
    peekInterceptIntent.mockReturnValue({
      action: 'record_recording',
      context: { page: 'recording_create' },
    });
    const wrapper = mountLogin();
    await wrapper.vm.$nextTick();

    expect(wrapper.text()).toContain('你刚才想录制乡音');
    const browseFirst = wrapper.findAllComponents({ name: 'TDesignStub' })
      .find((component) => component.props('ariaLabel') === '暂不登录，先去查词');
    browseFirst.vm.$emit('click');
    expect(cancelLogin).toHaveBeenCalledTimes(1);
  });

  it('uses TDesign text buttons for every visible secondary action', async () => {
    peekInterceptIntent.mockReturnValue(null);
    const wrapper = mountLogin();
    await wrapper.vm.$nextTick();

    const textButtons = wrapper.findAllComponents({ name: 'TDesignStub' })
      .filter((component) => component.props('variant') === 'text');
    expect(textButtons.map((component) => component.props('ariaLabel'))).toEqual([
      '暂不登录，先去查词',
      '忘记密码',
      '用户注册',
    ]);

    textButtons.find((component) => component.props('ariaLabel') === '忘记密码').vm.$emit('click');
    textButtons.find((component) => component.props('ariaLabel') === '用户注册').vm.$emit('click');
    expect(goLoginForget).toHaveBeenCalledTimes(1);
    expect(goLoginRegister).toHaveBeenCalledTimes(1);
  });

  it('uses distinct copy for voluntary login', async () => {
    peekInterceptIntent.mockReturnValue({
      action: 'open_mine',
      voluntary: true,
    });
    const wrapper = mountLogin();
    await wrapper.vm.$nextTick();

    expect(wrapper.text()).toContain('验证身份后返回「我的」');
  });

  it('shows only login methods enabled for this build', async () => {
    peekInterceptIntent.mockReturnValue(null);
    const wrapper = mountLogin();

    expect(wrapper.find('.phone-form').exists()).toBe(phoneCodeLoginEnabled);
    expect(wrapper.find('.password-form').exists()).toBe(!phoneCodeLoginEnabled);
    const tabLabels = wrapper.findAllComponents({ name: 'TDesignStub' })
      .map((component) => component.props('label'));
    expect(tabLabels.includes('手机验证码')).toBe(phoneCodeLoginEnabled);
    if (!phoneCodeLoginEnabled) {
      expect(wrapper.find('.login-tabs').exists()).toBe(false);
    }
    wrapper.vm.changeMode({ detail: { value: phoneCodeLoginEnabled ? 'password' : 'phone' } });
    await wrapper.vm.$nextTick();
    expect(wrapper.find('.password-form').exists()).toBe(true);
    expect(wrapper.find('.phone-form').exists()).toBe(false);
  });

  it.skipIf(phoneCodeLoginEnabled)('does not expose phone login as a mode when its build flag is off', async () => {
    peekInterceptIntent.mockReturnValue(null);
    const wrapper = mountLogin({ mode: 'phone', loginMode: 'phone' });

    wrapper.vm.changeMode({ detail: { value: 'phone' } });
    wrapper.vm.phone = `13${'1'.repeat(9)}`;
    wrapper.vm.code = '123456';
    await wrapper.vm.sendPhoneCode();
    await wrapper.vm.phoneLogin();

    expect(wrapper.vm.loginMode).toBe('password');
    expect(wrapper.find('.phone-form').exists()).toBe(false);
    expect(wrapper.find('.password-form').exists()).toBe(true);
    expect(requestPhoneCode).not.toHaveBeenCalled();
    expect(loginWithPhone).not.toHaveBeenCalled();
  });

  it.skipIf(!phoneCodeLoginEnabled)('shows a code only for explicit demo delivery', async () => {
    const wrapper = mountLogin();
    wrapper.vm.phone = `13${'1'.repeat(9)}`;
    requestPhoneCode.mockResolvedValueOnce({ delivery: 'sms', demo_code: '123456', retry_after: 45 });
    await wrapper.vm.sendPhoneCode();
    expect(wrapper.vm.demoCode).toBe('');
    expect(wrapper.vm.countdown).toBe(45);
    wrapper.unmount();
  });

  it.skipIf(!phoneCodeLoginEnabled)('clears stale password errors before a valid phone login when enabled', async () => {
    peekInterceptIntent.mockReturnValue(null);
    const wrapper = mountLogin();

    wrapper.vm.changeMode({ detail: { value: 'password' } });
    await wrapper.vm.passwordLogin();
    expect(wrapper.vm.errors.username).toBe('请输入用户名');

    wrapper.vm.changeMode({ detail: { value: 'phone' } });
    wrapper.vm.phone = `13${'1'.repeat(9)}`;
    wrapper.vm.code = '123456';
    await wrapper.vm.phoneLogin();

    expect(wrapper.vm.errors.username).toBe('');
    expect(loginWithPhone).toHaveBeenCalledWith(`13${'1'.repeat(9)}`, '123456');
  });

  it.skipIf(!phoneCodeLoginEnabled)('separates old passwords and asks before replacing a phone binding', async () => {
    peekInterceptIntent.mockReturnValue(null);
    const wrapper = mountLogin();
    const phone = `13${'1'.repeat(9)}`;
    await wrapper.setData({ phone, code: '654321' });
    loginWithPhone.mockResolvedValueOnce({ step: 'choose', ticket: 'one-use' });
    await wrapper.vm.phoneLogin();
    expect(wrapper.text()).toContain('不是我的账号，创建新账号');
    wrapper.vm.phonePassword = 'old-secret';
    wrapper.vm.chooseRenewal();
    expect(wrapper.vm.phonePassword).toBe('');
    wrapper.vm.phonePassword = 'new-secret';
    uni.showModal.mockImplementationOnce(({ success }) => success({ confirm: false }));
    await wrapper.vm.finishPhone();
    expect(finishPhoneLogin).not.toHaveBeenCalled();
    uni.showModal.mockImplementationOnce(({ success }) => success({ confirm: true }));
    await wrapper.vm.finishPhone();
    expect(finishPhoneLogin).toHaveBeenCalledWith(phone, {
      ticket: 'one-use', action: 'renew', confirmed: true, password: 'new-secret',
    }, expect.any(Object), 'sms');
    expect(wrapper.vm.phoneTicket).toBe('');
  });

  it.skipIf(!phoneCodeLoginEnabled)('discards a late decision after leaving the page', async () => {
    const wrapper = mountLogin();
    await wrapper.setData({ phone: `13${'1'.repeat(9)}`, code: '654321' });
    loginWithPhone.mockResolvedValueOnce({ step: 'choose', ticket: 'late' });
    const pending = wrapper.vm.phoneLogin();
    wrapper.vm.$options.onHide.call(wrapper.vm);
    await pending;
    expect(wrapper.vm.phoneTicket).toBe('');
    expect(wrapper.vm.code).toBe('');
  });

  it.skipIf(!phoneCodeLoginEnabled)('invalidates SMS renewal on another session', async () => {
    const wrapper = mountLogin();
    await wrapper.setData({ phone: '13800000000', code: '654321' });
    loginWithPhone.mockResolvedValueOnce({ step: 'choose', ticket: 'one-use' });
    await wrapper.vm.phoneLogin();
    wrapper.vm.chooseRenewal();
    wrapper.vm.phonePassword = 'new-secret';
    uni.getStorageSync.mockReturnValue('other-account');
    await wrapper.vm.finishPhone();
    expect(finishPhoneLogin).not.toHaveBeenCalled();
    expect(uni.showModal).not.toHaveBeenCalled();
    expect(wrapper.vm.phoneTicket).toBe('');
    expect(wrapper.vm.phonePassword).toBe('');
  });

  it.skipIf(!phoneCodeLoginEnabled)('maps server field errors onto the matching field without a toast', async () => {
    peekInterceptIntent.mockReturnValue(null);
    const wrapper = mountLogin();
    wrapper.vm.phone = `13${'1'.repeat(9)}`;
    wrapper.vm.code = '000000';
    loginWithPhone.mockRejectedValue({
      statusCode: 400,
      message: '请求参数校验失败',
      data: { code: { code: 'invalid', message: '验证码错误' } },
    });

    await wrapper.vm.phoneLogin();

    expect(wrapper.vm.errors.code).toBe('验证码错误');
    expect(wrapper.vm.errors.phone).toBe('');
    expect(uni.showToast).not.toHaveBeenCalled();
  });

  it.skipIf(!phoneCodeLoginEnabled)('falls back to a single toast when the server error has no field', async () => {
    peekInterceptIntent.mockReturnValue(null);
    const wrapper = mountLogin();
    wrapper.vm.phone = `13${'1'.repeat(9)}`;
    wrapper.vm.code = '000000';
    loginWithPhone.mockRejectedValue({ statusCode: 401, message: '手机号或验证码错误' });

    await wrapper.vm.phoneLogin();

    expect(uni.showToast).toHaveBeenCalledTimes(1);
    expect(uni.showToast).toHaveBeenCalledWith({ title: '手机号或验证码错误', icon: 'none' });
    expect(wrapper.vm.errors.phone).toBe('');
    expect(wrapper.vm.errors.code).toBe('');
  });
  it('clears only the abandoned task on a native page pop', () => {
    const original = { action: 'record_recording', createdAt: 120 };
    peekInterceptIntent.mockReturnValue(original);
    const wrapper = mountLogin();
    peekInterceptIntent.mockReturnValue({ ...original, createdAt: 130 });
    wrapper.vm.$options.onUnload.call(wrapper.vm);
    expect(clearInterceptIntent).not.toHaveBeenCalled();
    peekInterceptIntent.mockReturnValue(original);
    wrapper.vm.$options.onUnload.call(wrapper.vm);
    expect(clearInterceptIntent).toHaveBeenCalledOnce();
  });

  it('opens only account verification and recovery when binding an existing account', async () => {
    peekInterceptIntent.mockReturnValue({ action: 'wechat_bind' });
    const wrapper = mountLogin();
    await wrapper.vm.$nextTick();
    expect(wrapper.get('.password-form').classes()).not.toContain('login-alternative--hidden');
    expect(wrapper.text()).toContain('先验证已有账号');
    expect(wrapper.text()).toContain('忘记密码');
    expect(wrapper.text()).not.toContain('用户注册');
    expect(wrapper.text()).not.toContain('微信一键登录');
  });

  it('retries loading an authenticated profile without offering another login', async () => {
    pendingLoginProfileKey.mockReturnValue('attempt');
    const wrapper = mountLogin({ profile_retry: 'attempt' });
    await wrapper.vm.$nextTick();
    expect(wrapper.text()).toContain('已验证身份');
    expect(wrapper.find('.password-form').exists()).toBe(false);
    await wrapper.vm.retryProfile();
    expect(retryLoginProfile).toHaveBeenCalledWith('attempt');
  });

  it('does not sign out a newer login when an older retry page is cancelled', () => {
    pendingLoginProfileKey.mockReturnValue('old');
    const page = mountLogin({ profile_retry: 'old' });
    expect(page.vm.profilePending).toBe(true);
    pendingLoginProfileKey.mockReturnValue('new');
    page.vm.cancelLogin();
    expect(clearUserInfo).not.toHaveBeenCalled();
  });

  it('leaves a verified session intact when moving to its own retry page', () => {
    const page = mountLogin();
    pendingLoginProfileKey.mockReturnValue('own');
    page.vm.onProfilePending('own');
    page.vm.onProfileRetry('own');
    page.vm.$options.onUnload.call(page.vm);
    expect(clearUserInfo).not.toHaveBeenCalled();
  });
});
