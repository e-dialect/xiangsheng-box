import.meta.env.VITE_ORIGINAL_RECOVERY_URL = 'https://pxm.example.invalid/forget';
import { flushPromises, mount } from '@vue/test-utils';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';

import BaseButton from '@/components/BaseButton.vue';
import { clearUserInfo } from '@/services/user';
import {
  getHinghwaLoginAvailability, hinghwaPasswordLogin, normalLogin,
  pendingLoginProfileKey, retryLoginProfile,
} from '@/services/login';
import { cancelLogin } from '@/services/authJourney';
import { clearInterceptIntent, peekInterceptIntent } from '@/services/authGuard';
import { loginWithPhone, requestPhoneCode } from '@/services/phoneAuth';
import { toForgetPage, toRegisterPage } from '@/routers/login';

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
  getHinghwaLoginAvailability: vi.fn(),
  hinghwaPasswordLogin: vi.fn(),
}));

vi.mock('@/services/phoneAuth', () => ({
  loginWithPhone: vi.fn(),
  requestPhoneCode: vi.fn(),
}));

vi.mock('@/routers/login', () => ({
  toForgetPage: vi.fn(),
  toRegisterPage: vi.fn(),
  toWechatRegisterPage: vi.fn(),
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

function accountButton(wrapper, text) {
  return wrapper.findAllComponents(BaseButton).find((button) => button.props('text') === text);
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

  it('links directly to official recovery without passing credentials or losing the current page', async () => {
    vi.stubEnv('VITE_TEST_ACCOUNT_SNAPSHOT', '1');
    uni.getSystemInfoSync = () => ({ uniPlatform: 'web' });
    getHinghwaLoginAvailability.mockResolvedValueOnce(true);
    peekInterceptIntent.mockReturnValue(null);
    const wrapper = mountLogin();
    await flushPromises();
    await wrapper.setData({ username: 'legacy', password: 'test-only' });
    const link = wrapper.get('.login-link--recovery');
    expect(link.attributes('href')).toBe('https://pxm.example.invalid/forget');
    expect(link.attributes('target')).toBe('_blank');
    expect(link.attributes('rel')).toBe('noopener noreferrer');
    accountButton(wrapper, '本站测试账号').vm.$emit('click');
    await wrapper.vm.$nextTick();
    expect(wrapper.find('.login-link--recovery').exists()).toBe(false);
    wrapper.unmount();
  });

  it('does not offer or check for original accounts outside the test snapshot build', () => {
    vi.stubEnv('VITE_TEST_ACCOUNT_SNAPSHOT', '0');
    peekInterceptIntent.mockReturnValue(null);
    const wrapper = mountLogin();
    expect(wrapper.text()).not.toContain('兴化语记原账号');
    expect(getHinghwaLoginAvailability).not.toHaveBeenCalled();
    wrapper.unmount();
  });

  it('defaults to the explicitly labeled original account and never falls back after a failed login', async () => {
    vi.stubEnv('VITE_TEST_ACCOUNT_SNAPSHOT', '1');
    getHinghwaLoginAvailability.mockResolvedValueOnce(true);
    hinghwaPasswordLogin.mockResolvedValueOnce(null);
    peekInterceptIntent.mockReturnValue(null);
    const wrapper = mountLogin();
    await flushPromises();
    expect(accountButton(wrapper, '兴化语记原账号').props('variant')).toBe('primary');
    expect(wrapper.text()).toContain('原用户名和密码由正式站核验');
    await wrapper.setData({ username: ' legacy ', password: 'legacy-test-password' });
    await wrapper.vm.passwordLogin();
    expect(hinghwaPasswordLogin).toHaveBeenCalledWith('legacy', 'legacy-test-password', expect.any(Object));
    expect(normalLogin).not.toHaveBeenCalled();
    wrapper.vm.forgotPassword();
    expect(toForgetPage).not.toHaveBeenCalled();
    const [dialog] = uni.showModal.mock.calls[0];
    dialog.success({ confirm: false });
    expect(uni.setClipboardData).not.toHaveBeenCalled();
    dialog.success({ confirm: true });
    expect(uni.setClipboardData).toHaveBeenCalledWith(expect.objectContaining({
      data: 'https://pxm.example.invalid/forget',
    }));

    accountButton(wrapper, '本站测试账号').vm.$emit('click');
    await wrapper.vm.$nextTick();
    expect(wrapper.vm.password).toBe('');
    expect(wrapper.vm.username).toBe('');
    await wrapper.setData({ username: 'test-user', password: 'local-test-password' });
    await wrapper.vm.passwordLogin();
    expect(normalLogin).toHaveBeenCalledWith('test-user', 'local-test-password', expect.any(Object));
    expect(hinghwaPasswordLogin).toHaveBeenCalledTimes(1);
    wrapper.unmount();
  });

  it('keeps explicitly chosen test credentials in that scope after the check fails and is retried', async () => {
    vi.stubEnv('VITE_TEST_ACCOUNT_SNAPSHOT', '1');
    let rejectAvailability;
    getHinghwaLoginAvailability.mockReturnValueOnce(new Promise((resolve, reject) => {
      rejectAvailability = reject;
    }));
    peekInterceptIntent.mockReturnValue(null);
    const wrapper = mountLogin();
    expect(wrapper.find('.password-form').exists()).toBe(false);
    expect(accountButton(wrapper, '兴化语记原账号')).toBeUndefined();
    accountButton(wrapper, '本站测试账号').vm.$emit('click');
    await wrapper.setData({ username: 'test-user', password: 'local-test-password' });
    rejectAvailability(new Error('offline'));
    await flushPromises();
    expect(wrapper.text()).toContain('暂时无法检查原账号登录');
    getHinghwaLoginAvailability.mockResolvedValueOnce(true);
    accountButton(wrapper, '重新检查原账号登录').vm.$emit('click');
    await flushPromises();
    expect(accountButton(wrapper, '本站测试账号').props('variant')).toBe('primary');
    expect(wrapper.vm.password).toBe('local-test-password');
    expect(hinghwaPasswordLogin).not.toHaveBeenCalled();
    accountButton(wrapper, '兴化语记原账号').vm.$emit('click');
    await wrapper.vm.$nextTick();
    expect(wrapper.vm.password).toBe('');
    expect(wrapper.vm.username).toBe('');
    wrapper.unmount();
  });

  it('allows the original account to verify a WeChat binding when enabled', async () => {
    vi.stubEnv('VITE_TEST_ACCOUNT_SNAPSHOT', '1');
    getHinghwaLoginAvailability.mockResolvedValueOnce(true);
    peekInterceptIntent.mockReturnValue({ action: 'wechat_bind', context: {} });
    const wrapper = mountLogin();
    await flushPromises();
    expect(wrapper.text()).toContain('先验证已有账号');
    expect(accountButton(wrapper, '兴化语记原账号').props('variant')).toBe('primary');
    expect(accountButton(wrapper, '微信一键登录')).toBeUndefined();
    await wrapper.setData({ username: 'legacy', password: 'legacy-test-password' });
    await wrapper.vm.passwordLogin();
    expect(hinghwaPasswordLogin).toHaveBeenCalledOnce();
    expect(normalLogin).not.toHaveBeenCalled();
    wrapper.unmount();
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
    expect(toForgetPage).toHaveBeenCalledTimes(1);
    expect(toRegisterPage).toHaveBeenCalledTimes(1);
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
    wrapper.vm.phone = '13' + '1'.repeat(9);
    wrapper.vm.code = '123456';
    await wrapper.vm.sendPhoneCode();
    await wrapper.vm.phoneLogin();

    expect(wrapper.vm.loginMode).toBe('password');
    expect(wrapper.find('.phone-form').exists()).toBe(false);
    expect(wrapper.find('.password-form').exists()).toBe(true);
    expect(requestPhoneCode).not.toHaveBeenCalled();
    expect(loginWithPhone).not.toHaveBeenCalled();
  });

  it.skipIf(!phoneCodeLoginEnabled)('clears stale password errors before a valid phone login when enabled', async () => {
    peekInterceptIntent.mockReturnValue(null);
    const wrapper = mountLogin();

    wrapper.vm.changeMode({ detail: { value: 'password' } });
    await wrapper.vm.passwordLogin();
    expect(wrapper.vm.errors.username).toBe('请输入用户名');

    wrapper.vm.changeMode({ detail: { value: 'phone' } });
    wrapper.vm.phone = '13' + '1'.repeat(9);
    wrapper.vm.code = '123456';
    await wrapper.vm.phoneLogin();

    expect(wrapper.vm.errors.username).toBe('');
    expect(loginWithPhone).toHaveBeenCalledWith('13' + '1'.repeat(9), '123456');
  });

  it.skipIf(!phoneCodeLoginEnabled)('maps server field errors onto the matching field without a toast', async () => {
    peekInterceptIntent.mockReturnValue(null);
    const wrapper = mountLogin();
    wrapper.vm.phone = '13' + '1'.repeat(9);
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
    wrapper.vm.phone = '13' + '1'.repeat(9);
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
