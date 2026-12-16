import { flushPromises, mount } from '@vue/test-utils';
import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';
import BaseButton from '@/components/BaseButton.vue';
import LoginPage from '@/pages/login/login.vue';
import WechatConfirm from '@/pages/login/wechat-confirm.vue';
import { isCapabilityEnabled } from '@/services/capabilities';
import {
  getHinghwaLoginAvailability, mpLogin, normalLogin, registerWithWechatCode,
} from '@/services/login';
import { peekInterceptIntent, saveInterceptIntent } from '@/services/authGuard';
import { confirmBridge, getWechatCode } from '@/services/wechatBridge';
import { isWechatMiniProgram } from '@/services/platform';
import rawRequest from '@/utils/rawRequest';

vi.mock('@/services/capabilities', () => ({
  CAPABILITIES: { WECHAT_AUTH: 'wechat_auth' },
  isCapabilityEnabled: vi.fn(),
}));

vi.mock('@/services/login', () => ({
  pendingLoginProfileKey: vi.fn(() => ''),
  retryLoginProfile: vi.fn(),
  mpLogin: vi.fn(),
  normalLogin: vi.fn(),
  getHinghwaLoginAvailability: vi.fn(),
  registerWithWechatCode: vi.fn(),
  resumeInterruptedPageAfterLogin: vi.fn(() => true),
}));

vi.mock('@/services/authGuard', () => ({
  actionLabel: vi.fn(() => '录制乡音'),
  peekInterceptIntent: vi.fn(),
  saveInterceptIntent: vi.fn(),
}));

vi.mock('@/services/wechatBridge', async (importOriginal) => ({
  ...await importOriginal(),
  confirmBridge: vi.fn(),
  getWechatCode: vi.fn(),
  getBridgeAvailability: vi.fn(async () => ({ web: false, app: false })),
}));
vi.mock('@/services/platform', async (importOriginal) => ({
  ...await importOriginal(), isWechatMiniProgram: vi.fn(),
}));

vi.mock('@/utils/rawRequest', () => ({ default: { get: vi.fn(), post: vi.fn(), put: vi.fn() } }));

function mountLogin() {
  const wrapper = mount(LoginPage, {
    global: {
      stubs: { PageShell: { template: '<main><slot /></main>' } },
    },
  });
  wrapper.vm.$options.onLoad.call(wrapper.vm);
  return wrapper;
}

function findButton(wrapper, text) {
  return wrapper.findAllComponents(BaseButton).find((button) => button.props('text') === text);
}

describe('WeChat-first login', () => {
  function showConfirm() {
    return mount(WechatConfirm, {
      global: { stubs: { PageShell: { template: '<main><slot /></main>' } } },
    });
  }

  it('checks without creating an account and preserves the request through verification', async () => {
    uni.navigateTo = vi.fn();
    const wrapper = showConfirm();
    const requestId = 'a'.repeat(32);
    await wrapper.setData({ requestId, details: { reference: '123456' } });
    confirmBridge.mockResolvedValue({ status: 'needs_binding' });
    findButton(wrapper, '确认微信登录').vm.$emit('click');
    await flushPromises();
    expect(confirmBridge).toHaveBeenCalledWith(requestId, 'bound', undefined, expect.any(Function));
    expect(findButton(wrapper, '创建新账号')).toBeDefined();
    findButton(wrapper, '绑定已有账号').vm.$emit('click');
    expect(saveInterceptIntent).toHaveBeenCalledWith({
      action: 'wechat_bind', context: { requestId },
    });
    expect(uni.navigateTo).toHaveBeenCalledWith({ url: '/pages/login/login' });
    expect(confirmBridge).toHaveBeenCalledTimes(1);
    wrapper.unmount();
  });

  it('shows the verified account, then binds only on an explicit confirmation', async () => {
    uni.getStorageSync.mockImplementation((key) => (key === 'id' ? 7 : 'token'));
    rawRequest.get.mockResolvedValue({ user: { id: 7, nickname: '采录者', username: 'old', has_password: true } });
    confirmBridge.mockResolvedValue({ status: 'confirmed' });
    const wrapper = showConfirm();
    const requestId = 'b'.repeat(32);
    await wrapper.setData({ requestId, details: { reference: '654321' }, stage: 'choose' });
    findButton(wrapper, '绑定已有账号').vm.$emit('click');
    await flushPromises();
    expect(wrapper.text()).toContain('采录者（old）');
    expect(confirmBridge).not.toHaveBeenCalled();
    findButton(wrapper, '确认绑定当前微信').vm.$emit('click');
    await flushPromises();
    expect(confirmBridge).toHaveBeenCalledWith(requestId, 'bind', 7, expect.any(Function));
    expect(wrapper.text()).toContain('已确认微信登录');
    wrapper.unmount();
  });

  it('requires re-verification if the local account changes before confirming a binding', async () => {
    uni.getStorageSync.mockImplementation((key) => (key === 'id' ? 12 : 'new-token'));
    const wrapper = showConfirm();
    await wrapper.setData({ native: true, stage: 'bind', account: { id: 7, username: 'old' } });
    findButton(wrapper, '确认绑定当前微信').vm.$emit('click');
    await flushPromises();
    expect(wrapper.text()).toContain('当前账号已变更');
    expect(rawRequest.put).not.toHaveBeenCalled();
    expect(confirmBridge).not.toHaveBeenCalled();
    wrapper.unmount();
  });

  it('identifies an original account without displaying the generated username', async () => {
    const wrapper = showConfirm();
    const username = `preview_wx_${'c'.repeat(32)}`;
    await wrapper.setData({
      native: true,
      stage: 'bind',
      account: { id: 7, username, nickname: '采录者', original_account: true },
    });
    expect(wrapper.text()).toContain('采录者（兴化语记原账号）');
    expect(wrapper.text()).not.toContain(username);
    expect(rawRequest.put).not.toHaveBeenCalled();
    wrapper.unmount();
  });

  it('creates a native account only when selected and obtains a fresh WeChat credential', async () => {
    const wrapper = showConfirm();
    await wrapper.setData({ native: true, stage: 'choose' });
    getWechatCode.mockResolvedValue('fresh-code');
    expect(registerWithWechatCode).not.toHaveBeenCalled();
    findButton(wrapper, '创建新账号').vm.$emit('click');
    await flushPromises();
    expect(registerWithWechatCode).toHaveBeenCalledWith('fresh-code', expect.objectContaining({ isCurrent: expect.any(Function) }));
    wrapper.unmount();
  });

  it('distinguishes an unbound native WeChat account from an unavailable provider', async () => {
    const { mpLogin: tryWechat } = await vi.importActual('@/services/login');
    isWechatMiniProgram.mockReturnValue(true);
    getWechatCode.mockResolvedValue('login-code');
    uni.navigateTo = vi.fn();
    uni.showToast = vi.fn();
    rawRequest.post.mockRejectedValueOnce({ statusCode: 404, message: '微信登录服务暂时不可用' });
    await tryWechat();
    expect(uni.showToast).toHaveBeenCalledWith(expect.objectContaining({ title: '微信登录服务暂时不可用' }));
    expect(uni.navigateTo).not.toHaveBeenCalled();
    rawRequest.post.mockRejectedValueOnce({ statusCode: 404, data: { reason: 'wechat_unbound' } });
    await tryWechat();
    expect(uni.navigateTo).toHaveBeenCalledWith({ url: '/pages/login/wechat-confirm?native=1' });
    expect(rawRequest.post).toHaveBeenCalledTimes(2);
  });

  it('sends the verified session only for binding and obtains a new code for each choice', async () => {
    const bridge = await vi.importActual('@/services/wechatBridge');
    const requestId = 'a'.repeat(32);
    uni.login = vi.fn().mockResolvedValueOnce({ code: 'check' })
      .mockResolvedValueOnce({ code: 'bind' }).mockResolvedValueOnce({ code: 'create' });
    rawRequest.post.mockResolvedValue({ status: 'confirmed' });
    await bridge.confirmBridge(requestId, 'bound');
    await bridge.confirmBridge(requestId, 'bind', 7);
    await bridge.confirmBridge(requestId, 'register');
    expect(rawRequest.post.mock.calls).toEqual([
      ['/login/wechat/bridge/confirm-bound', { request_id: requestId, jscode: 'check' }, expect.objectContaining({ auth: false })],
      ['/login/wechat/bridge/bind-confirm', { request_id: requestId, jscode: 'bind', account_id: 7 }, expect.objectContaining({ auth: true })],
      ['/login/wechat/bridge/confirm-register', { request_id: requestId, jscode: 'create' }, expect.objectContaining({ auth: false })],
    ]);
  });

  it('discards a late native login decision when its page has been left', async () => {
    const { mpLogin: tryWechat } = await vi.importActual('@/services/login');
    isWechatMiniProgram.mockReturnValue(true);
    getWechatCode.mockResolvedValue('login-code');
    uni.navigateTo = vi.fn();
    let rejectLogin;
    rawRequest.post.mockReturnValue(new Promise((resolve, reject) => { rejectLogin = reject; }));
    let current = true;
    const pending = tryWechat(undefined, { isCurrent: () => current });
    await flushPromises();
    current = false;
    rejectLogin({ statusCode: 404, data: { reason: 'wechat_unbound' } });
    await pending;
    expect(uni.navigateTo).not.toHaveBeenCalled();
  });

  beforeEach(() => {
    vi.clearAllMocks();
    globalThis.uni = { getStorageSync: vi.fn(() => '') };
    isCapabilityEnabled.mockReturnValue(true);
    peekInterceptIntent.mockReturnValue({ action: 'record_recording' });
  });

  it('shows one primary WeChat action and opens password login on the same page', async () => {
    const wrapper = mountLogin();
    await wrapper.vm.$nextTick();

    expect(findButton(wrapper, '微信一键登录').props('variant')).toBe('primary');
    expect(wrapper.get('.login-form').classes()).toContain('login-alternative--hidden');
    expect(wrapper.find('.login-links').exists()).toBe(false);

    findButton(wrapper, '使用账号密码').vm.$emit('click');
    await wrapper.vm.$nextTick();
    expect(wrapper.get('.password-form').isVisible()).toBe(true);
    expect(wrapper.get('.login-links').isVisible()).toBe(true);
    expect(wrapper.get('.login-links').text()).toContain('邮箱注册');
    expect(findButton(wrapper, '微信一键登录')).toBeUndefined();

    await wrapper.setData({ username: 'collector', password: 'password123' });
    await wrapper.vm.passwordLogin();
    expect(normalLogin).toHaveBeenCalledWith('collector', 'password123', expect.objectContaining({ isCurrent: expect.any(Function) }));
    expect(wrapper.text()).toContain('你刚才想录制乡音');

    findButton(wrapper, '返回微信登录').vm.$emit('click');
    await wrapper.vm.$nextTick();
    expect(wrapper.get('.password-form').classes()).toContain('login-alternative--hidden');
    expect(wrapper.vm.username).toBe('collector');
  });

  it('reveals password login when the existing WeChat flow falls back', async () => {
    const wrapper = mountLogin();
    findButton(wrapper, '微信一键登录').vm.$emit('click');
    const [onFallback] = mpLogin.mock.calls[0];
    onFallback();
    await wrapper.vm.$nextTick();

    expect(wrapper.get('.password-form').isVisible()).toBe(true);
    expect(wrapper.text()).toContain('你刚才想录制乡音');
  });

  it('keeps WeChat primary while the original account check finishes in the test mini program', async () => {
    vi.stubEnv('VITE_TEST_ACCOUNT_SNAPSHOT', '1');
    try {
      let finishAvailability;
      getHinghwaLoginAvailability.mockReturnValueOnce(new Promise((resolve) => {
        finishAvailability = resolve;
      }));
      const wrapper = mountLogin();
      expect(findButton(wrapper, '微信一键登录').props('variant')).toBe('primary');
      expect(findButton(wrapper, '兴化语记原账号')).toBeUndefined();
      mpLogin.mockImplementationOnce((onFallback) => {
        finishAvailability(true);
        onFallback();
      });
      await wrapper.vm.startWechatLogin();
      await flushPromises();
      expect(findButton(wrapper, '兴化语记原账号').props('variant')).toBe('primary');
      wrapper.unmount();
    } finally {
      vi.unstubAllEnvs();
    }
  });

  it('keeps existing account options when WeChat auth is unavailable', async () => {
    isCapabilityEnabled.mockReturnValue(false);
    const wrapper = mountLogin();
    await wrapper.vm.$nextTick();

    expect(findButton(wrapper, '微信一键登录')).toBeUndefined();
    expect(wrapper.get('.login-form').isVisible()).toBe(true);
    expect(wrapper.get('.login-links').isVisible()).toBe(true);
    expect(mpLogin).not.toHaveBeenCalled();
  });
});
