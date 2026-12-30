import {
  mkdtempSync, mkdirSync, readFileSync, rmSync, writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import vm from 'node:vm';
import { initPreContext, preJs } from '@dcloudio/uni-cli-shared/dist/preprocess';
import { flushPromises, mount } from '@vue/test-utils';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';

import BaseButton from '@/components/BaseButton.vue';
import * as ConfirmDialogModule from '@/components/ConfirmDialog';
import InlinePhonetic from '@/components/lexicon/InlinePhonetic.vue';
import LexiconPoster from '@/components/lexicon/LexiconPoster.vue';
import AtlasPage from '@/pages/concepts/atlas.vue';
import ConceptsIndexPage from '@/pages/concepts/index.vue';
import ExamPage from '@/pages/exams/index.vue';
import LoginPage from '@/pages/login/login.vue';
import LocalToolsPage from '@/pages/phonology/filter.vue';
import MePage from '@/pages/users/me.vue';
import AccountSettingsMenu from '@/pages/users/me/components/AccountSettingsMenu.vue';
import {
  CAPABILITIES,
  compiledCapabilities,
  getCapabilityStatus,
  hydrateCapabilities,
  resetCapabilitiesForTests,
  stationActionEnabled,
} from '@/services/capabilities';
import { nativePageShareMessage, openQQSharedContent } from '@/services/contentShare';
import * as examsService from '@/services/exams';
import * as lexiconService from '@/services/lexicon';
import * as localToolsService from '@/services/localTools';
import * as loginService from '@/services/login';
import * as pageShareService from '@/services/pageShare';
import * as platform from '@/services/platform';
import * as playbackAvailability from '@/services/playbackAvailability';
import {
  productPlatform,
  resetProductAnalyticsSessionForTests,
} from '@/services/productAnalytics';
import {
  bindingWechat,
  bindingXhs,
  cancelBindingXhs,
  registerWechatUser,
} from '@/services/user';
import visibleProfileName from '@/services/users/profileIdentity';
import { getWechatCode } from '@/services/wechatBridge';
import * as httpClient from '@/utils/httpClient';
import { canUseMiniPosterCanvas } from '@/utils/miniPosterCanvas';
import * as posterCanvas from '@/utils/posterCanvas';
import rawRequest from '@/utils/rawRequest';
import requestWrapper from '@/utils/request';
/* eslint-disable import/extensions */
import { MAX_INLINE_ICON_FONT_BYTES, miniIconStyles } from '../../build/miniIconStyles.mjs';
import { parseWoffTables, sfntChecksum } from '../../build/subsetWoffFont.mjs';
import { auditXhsMarkup } from '../../scripts/build-with-warning-audit.mjs';
/* eslint-enable import/extensions */

vi.mock('@tdesign/uniapp/common/shared/qrcode/qrcodegen.js', async (importOriginal) => {
  const actual = await importOriginal();
  return {
    ...actual,
    Ecc: { MEDIUM: 1 },
    QrSegment: { makeSegments: (url) => [url] },
    QrCode: {
      encodeSegments: () => ({
        getModules: () => Array.from({ length: 21 }, () => Array(21).fill(false)),
      }),
    },
  };
});

const sampleEntry = {
  id: 12,
  status: 'reviewed',
  visibility: true,
  publication_state: 'public',
  display_writing: '落雨',
  summary: '下雨',
  in_writing_index: true,
  usage_dialect: { id: 5, name: '莆田', path_names: ['闽语', '莆仙', '莆田'] },
  senses: [{ id: 8, status: 'reviewed', gloss: '下雨' }],
  pronunciation_variants: [
    {
      id: 5,
      status: 'reviewed',
      plan_romanization: 'lo2 ho3',
      dialect: { id: 5, name: '莆田', path_names: ['莆仙', '莆田'] },
    },
  ],
};

function createCanvasMock() {
  const calls = [];
  const ctx = {
    fillStyle: '',
    strokeStyle: '',
    globalAlpha: 1,
    textAlign: '',
    font: '',
    fillRect: vi.fn((...args) => calls.push(['fillRect', ...args])),
    strokeRect: vi.fn(),
    fillText: vi.fn((...args) => calls.push(['fillText', ...args])),
    beginPath: vi.fn(),
    moveTo: vi.fn(),
    lineTo: vi.fn(),
    bezierCurveTo: vi.fn(),
    arc: vi.fn(),
    fill: vi.fn(),
  };
  return {
    width: 0,
    height: 0,
    ctx,
    calls,
    getContext: () => ctx,
    toDataURL: () => 'data:image/png;base64,xhs',
  };
}

describe('mp-xhs platform detection, headers, capabilities, and analytics', () => {
  beforeEach(() => {
    resetCapabilitiesForTests();
    resetProductAnalyticsSessionForTests('session-xhs-12345678');
    globalThis.getApp = vi.fn(() => ({ globalData: {} }));
    vi.stubGlobal('uni', {
      getStorageSync: vi.fn(() => ''),
      setStorageSync: vi.fn(),
      removeStorageSync: vi.fn(),
      showToast: vi.fn(),
      showLoading: vi.fn(),
      hideLoading: vi.fn(),
      onThemeChange: vi.fn(),
      offThemeChange: vi.fn(),
      getSystemInfoSync: vi.fn(() => ({ uniPlatform: 'web' })),
    });
  });

  afterEach(() => {
    resetCapabilitiesForTests();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it('reports mp-xhs platform helpers, X-Box-Platform header, and analytics platform', () => {
    expect(platform.isXhsMiniProgram()).toBe(false);
    expect(platform.isMiniProgram()).toBe(false);
    expect(platform.miniProgramPlatform()).toBe('');

    // Simulate uni-app compile-time preprocessor for MP-XHS on platform.js.
    const platformFile = resolve('src/services/platform.js');
    const rawSource = readFileSync(platformFile, 'utf8');
    const cjsCode = rawSource
      .replace(
        /\/\/\s*#(ifdef|ifndef)\s+([^\r\n]+)[\r\n]+([\s\S]*?)\/\/\s*#endif/gu,
        (_all, directive, expr, body) => {
          const tokens = expr.split('||').map((item) => item.trim());
          const matched = tokens.includes('MP-XHS');
          const keep = directive === 'ifdef' ? matched : !matched;
          return keep ? body : '';
        },
      )
      .replace(/export\s+default\s+function\s+(\w+)/gu, 'exports.default = $1; function $1')
      .replace(/export\s+function\s+(\w+)/gu, 'exports.$1 = $1; function $1');
    const compiledExports = {};
    vm.runInNewContext(cjsCode, { exports: compiledExports, uni: globalThis.uni });
    expect(compiledExports.isWechatMiniProgram()).toBe(false);
    expect(compiledExports.isXhsMiniProgram()).toBe(true);
    expect(compiledExports.isMiniProgram()).toBe(true);
    expect(compiledExports.miniProgramPlatform()).toBe('mp-xhs');
    expect(compiledExports.canUseNativeMiniProgramShare()).toBe(true);

    vi.spyOn(platform, 'isXhsMiniProgram').mockReturnValue(true);
    expect(httpClient.stationHeaders()).toMatchObject({ 'X-Box-Platform': 'mp-xhs' });
    expect(productPlatform()).toBe('mp-xhs');
  });

  it('enforces dual compile + remote gate for xhs_auth and mini-program action freshness', async () => {
    expect(compiledCapabilities()[CAPABILITIES.XHS_AUTH]).toBe(false);

    vi.spyOn(platform, 'isXhsMiniProgram').mockReturnValue(true);
    expect(compiledCapabilities()[CAPABILITIES.XHS_AUTH]).toBe(true);

    const requestSpy = vi.spyOn(httpClient, 'request').mockResolvedValueOnce({
      capabilities: { xhs_auth: false },
      actions: { comment_read: true, comment_write: true },
    });
    await hydrateCapabilities();

    expect(getCapabilityStatus(CAPABILITIES.XHS_AUTH)).toMatchObject({
      compiled: true,
      remotely_enabled: false,
      enabled: false,
      reason: 'disabled_remotely',
    });
    expect(stationActionEnabled('comment_write')).toBe(true);

    requestSpy.mockResolvedValueOnce({
      capabilities: { xhs_auth: true },
      actions: { comment_read: true, comment_write: false },
    });
    await hydrateCapabilities();

    expect(getCapabilityStatus(CAPABILITIES.XHS_AUTH)).toMatchObject({
      compiled: true,
      remotely_enabled: true,
      enabled: true,
    });
    expect(stationActionEnabled('comment_write')).toBe(false);
  });
});

describe('mp-xhs one-click login, WeChat guardrails, and cross-platform account settings', () => {
  beforeEach(() => {
    resetCapabilitiesForTests();
    globalThis.getApp = vi.fn(() => ({ globalData: {} }));
    vi.stubGlobal('uni', {
      getStorageSync: vi.fn(() => ''),
      setStorageSync: vi.fn(),
      removeStorageSync: vi.fn(),
      showToast: vi.fn(),
      showLoading: vi.fn(),
      hideLoading: vi.fn(),
      navigateTo: vi.fn(),
      redirectTo: vi.fn(),
      reLaunch: vi.fn(),
      switchTab: vi.fn(),
      onThemeChange: vi.fn(),
      offThemeChange: vi.fn(),
      login: vi.fn(({ success }) => {
        const res = { code: 'xhs_oauth_code_1' };
        success?.(res);
        return Promise.resolve(res);
      }),
    });
  });

  afterEach(() => {
    resetCapabilitiesForTests();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('prevents WeChat-only helpers from calling uni.login on non-WeChat platforms', async () => {
    vi.spyOn(platform, 'isXhsMiniProgram').mockReturnValue(true);
    await expect(getWechatCode()).rejects.toThrow('不支持微信授权');
    await expect(registerWechatUser('u', 'pw', 'n')).rejects.toThrow('不支持微信授权');
    await expect(bindingWechat(7, false)).rejects.toThrow('不支持微信授权');
    expect(uni.login).not.toHaveBeenCalled();
  });

  it('executes zero-friction xhsLogin and bindingXhs / cancelBindingXhs in mp-xhs mode', async () => {
    vi.spyOn(platform, 'isXhsMiniProgram').mockReturnValue(true);
    const postSpy = vi.spyOn(rawRequest, 'post').mockResolvedValueOnce({
      id: 42,
      token: 'xhs-jwt-token',
      is_new: true,
    });
    vi.spyOn(rawRequest, 'get').mockResolvedValueOnce({
      user: {
        id: 42,
        username: 'xhs_auto',
        nickname: '乡友 42',
        has_password: false,
        xhs: true,
        primary_dialect: { id: 1, name: '莆田' },
      },
      contribution: {},
    });

    const storage = new Map();
    uni.getStorageSync = vi.fn((key) => storage.get(key) || '');
    uni.setStorageSync = vi.fn((key, val) => storage.set(key, val));
    uni.removeStorageSync = vi.fn((key) => storage.delete(key));

    const result = await loginService.xhsLogin();
    expect(uni.login).toHaveBeenCalledTimes(1);
    expect(postSpy).toHaveBeenCalledWith(
      '/login/xhs',
      { code: 'xhs_oauth_code_1', auto_register: true },
      { auth: false },
    );
    expect(result).toEqual({ id: 42, token: 'xhs-jwt-token', is_new: true });
    expect(storage.get('token')).toBe('xhs-jwt-token');

    const putSpy = vi.spyOn(requestWrapper, 'put').mockResolvedValueOnce({});
    const delSpy = vi.spyOn(requestWrapper, 'del').mockResolvedValueOnce({});
    await expect(bindingXhs(42, true)).resolves.toEqual({ success: true, message: '绑定成功' });
    expect(putSpy).toHaveBeenCalledWith('/users/42/xhs', { code: 'xhs_oauth_code_1', overwrite: true }, true);
    await cancelBindingXhs(42);
    expect(delSpy).toHaveBeenCalledWith('/users/42/xhs', null, true);
  });

  it('renders 小红书一键登录 on LoginPage when mp-xhs and xhs_auth are enabled', async () => {
    vi.spyOn(platform, 'isXhsMiniProgram').mockReturnValue(true);
    vi.spyOn(httpClient, 'request').mockResolvedValueOnce({
      capabilities: { xhs_auth: true },
    });
    await hydrateCapabilities();

    const xhsLoginSpy = vi.spyOn(loginService, 'xhsLogin').mockResolvedValueOnce({
      id: 42, token: 'tok', is_new: false,
    });
    const wrapper = mount(LoginPage, {
      global: { stubs: { PageShell: { template: '<main><slot /></main>' } } },
    });
    wrapper.vm.$options.onLoad.call(wrapper.vm, {});
    await wrapper.vm.$nextTick();

    const xhsBtn = wrapper.findAllComponents(BaseButton)
      .find((btn) => btn.props('text') === '小红书一键登录');
    expect(xhsBtn).toBeDefined();
    xhsBtn.vm.$emit('click');
    await flushPromises();
    expect(xhsLoginSpy).toHaveBeenCalledTimes(1);
    wrapper.unmount();
  });

  function consentButton(wrapper) {
    return wrapper.findAllComponents({ name: 'TDesignStub' })
      .find((btn) => btn.props('openType') === 'getPhoneNumber');
  }

  async function phonePage() {
    vi.spyOn(platform, 'isXhsMiniProgram').mockReturnValue(true);
    vi.spyOn(httpClient, 'request').mockResolvedValueOnce({ capabilities: { xhs_auth: true } });
    await hydrateCapabilities();
    const wrapper = mount(LoginPage, {
      global: { stubs: { PageShell: { template: '<main><slot /></main>' } } },
    });
    wrapper.vm.$options.onLoad.call(wrapper.vm, {});
    await wrapper.setData({ xhsPhoneEnabled: true, phoneCodeLoginEnabled: false });
    expect(consentButton(wrapper)).toBeUndefined();
    wrapper.findAllComponents(BaseButton).find((btn) => btn.props('text') === '使用小红书手机号').vm.$emit('click');
    await flushPromises();
    expect(uni.login).toHaveBeenCalledOnce();
    expect(consentButton(wrapper).props('openType')).toBe('getPhoneNumber');
    return wrapper;
  }

  it('exchanges only the pre-consent XHS code and keeps the explicit renewal gate', async () => {
    const wrapper = await phonePage();
    const post = vi.spyOn(rawRequest, 'post').mockResolvedValueOnce({
      step: 'choose', ticket: 'one-use', phone: '13800000000',
    });
    const after = vi.spyOn(loginService, 'afterLogin').mockResolvedValue();
    consentButton(wrapper).vm.$emit('getphonenumber', {
      detail: {
        encryptedData: 'fixture', iv: 'vector', phone: 'ignored', appId: 'ignored',
      },
    });
    await flushPromises();
    expect(post).toHaveBeenCalledWith('/login/xhs/phone', {
      code: 'xhs_oauth_code_1', encryptedData: 'fixture', iv: 'vector',
    }, { auth: false });
    expect(uni.login).toHaveBeenCalledOnce();
    expect(after).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain('不是我的账号，创建新账号');
    wrapper.findAllComponents(BaseButton).find((btn) => btn.props('text') === '不是我的账号，创建新账号').vm.$emit('click');
    await wrapper.setData({ phonePassword: 'new-secret' });
    uni.showModal = vi.fn(({ success }) => success({ confirm: false }));
    await wrapper.vm.finishPhone();
    expect(post).toHaveBeenCalledOnce();
    uni.showModal = vi.fn(({ success }) => success({ confirm: true }));
    post.mockResolvedValueOnce({ id: 42, token: 'synthetic-token', is_new: true });
    await wrapper.vm.finishPhone();
    expect(post).toHaveBeenLastCalledWith('/login/xhs/phone', {
      phone: '13800000000', ticket: 'one-use', action: 'renew', password: 'new-secret', confirmed: true,
    }, { auth: false });
    expect(after).toHaveBeenCalledOnce();
    expect(wrapper.vm.phone).toBe('');
    expect(wrapper.vm.phoneTicket).toBe('');
    wrapper.unmount();
  });

  it('discards denied and late phone callbacks without auto-registering or refreshing', async () => {
    const wrapper = await phonePage();
    const post = vi.spyOn(rawRequest, 'post');
    await wrapper.vm.receiveXhsPhone({ detail: { errMsg: 'getPhoneNumber:fail user deny' } });
    await wrapper.vm.receiveXhsPhone({ detail: { encryptedData: 'late', iv: 'vector' } });
    expect(post).not.toHaveBeenCalled();
    expect(uni.login).toHaveBeenCalledOnce();
    await wrapper.vm.prepareXhsPhone();
    wrapper.vm.$options.onHide.call(wrapper.vm);
    await wrapper.vm.receiveXhsPhone({ detail: { encryptedData: 'late', iv: 'vector' } });
    expect(post).not.toHaveBeenCalled();
    expect(wrapper.vm.phoneTicket).toBe('');
    wrapper.unmount();
  });

  it.each(['expired', 'rotated', 'logged-in'])('requires explicit retry after %s consent', async (reason) => {
    let token = '';
    uni.getStorageSync.mockImplementation((key) => (key === 'token' ? token : ''));
    const wrapper = await phonePage();
    const post = vi.spyOn(rawRequest, 'post').mockResolvedValue({ step: 'choose', ticket: 'lost', phone: '13800000000' });
    if (reason === 'expired') vi.spyOn(Date, 'now').mockReturnValue(Date.now() + 300001);
    else token = 'other-session';
    if (reason === 'logged-in') uni.getStorageSync.mockReturnValue('other-owner');
    const detail = { encryptedData: 'late', iv: 'vector' };
    await wrapper.vm.receiveXhsPhone({ detail });
    await wrapper.vm.receiveXhsPhone({ detail });
    expect(post).not.toHaveBeenCalled();
    expect(wrapper.vm.phoneTicket).toBe('');
    expect(wrapper.vm.xhsPhoneReady).toBe(false);
    expect(uni.login).toHaveBeenCalledOnce();
    wrapper.unmount();
  });

  it('drops an in-flight proof and a pending confirmation after token replacement', async () => {
    let token = 'first';
    uni.getStorageSync.mockImplementation((key) => ({ id: 8, token }[key] || ''));
    const wrapper = await phonePage();
    const post = vi.spyOn(rawRequest, 'post').mockResolvedValue({ step: 'choose', ticket: 'one-use', phone: '13800000000' });
    const detail = { encryptedData: 'proof', iv: 'vector' };
    const pending = wrapper.vm.receiveXhsPhone({ detail });
    token = 'second';
    await pending;
    expect(wrapper.vm.phoneTicket).toBe('');
    await wrapper.vm.prepareXhsPhone();
    await wrapper.vm.receiveXhsPhone({ detail });
    wrapper.vm.chooseRenewal();
    await wrapper.setData({ phonePassword: 'new-secret' });
    uni.showModal = vi.fn(({ success }) => {
      token = 'third';
      success({ confirm: true });
    });
    await wrapper.vm.finishPhone();
    expect(post).toHaveBeenCalledTimes(2);
    expect(wrapper.vm.phoneTicket).toBe('');
    expect(wrapper.vm.phonePassword).toBe('');
    wrapper.unmount();
  });

  it('suppresses WeChat mini-program diversion copy on mp-xhs and renders XHS bind row', async () => {
    vi.spyOn(platform, 'isXhsMiniProgram').mockReturnValue(true);
    const wrapper = mount(AccountSettingsMenu, {
      props: {
        username: 'xhs_user',
        email: 'user@example.com',
        showWechat: false,
        wechatBound: false,
        showXhs: true,
        xhsBound: false,
      },
    });
    expect(wrapper.text()).not.toContain('可在微信小程序中绑定');
    expect(wrapper.text()).toContain('小红书');
    const bindBtn = wrapper.findAllComponents(BaseButton)
      .find((btn) => btn.props('text') === '绑定小红书');
    expect(bindBtn).toBeDefined();
    bindBtn.vm.$emit('click');
    expect(wrapper.emitted('xhs')).toHaveLength(1);
    wrapper.unmount();

    // Verify MePage wires showXhsMenu, xhsBound, and onXhsMenuTap to binding/unbinding services
    const storage = new Map([['id', '42'], ['token', 'tok-42']]);
    uni.getStorageSync = vi.fn((key) => storage.get(key) || '');
    vi.spyOn(ConfirmDialogModule, 'default').mockResolvedValue(true);
    const putSpy = vi.spyOn(requestWrapper, 'put').mockResolvedValueOnce({});
    const delSpy = vi.spyOn(requestWrapper, 'del').mockResolvedValueOnce({});

    const meContext = {
      canUseXhsAuth: true,
      xhsBound: false,
      isBindingXhs: false,
      email: 'user@example.com',
      getInfo: vi.fn().mockResolvedValue(undefined),
      bindXhs: MePage.methods.bindXhs,
      handleXhsBindError: MePage.methods.handleXhsBindError,
      unbindXhs: MePage.methods.unbindXhs,
    };
    expect(MePage.computed.showXhsMenu.call(meContext)).toBe(true);
    await MePage.methods.onXhsMenuTap.call(meContext);
    expect(putSpy).toHaveBeenCalledWith('/users/42/xhs', { code: 'xhs_oauth_code_1', overwrite: false }, true);

    meContext.xhsBound = true;
    meContext.username = '';
    meContext.hasPassword = false;
    await MePage.methods.onXhsMenuTap.call(meContext);
    expect(delSpy).not.toHaveBeenCalled();
    expect(ConfirmDialogModule.default).toHaveBeenLastCalledWith(expect.objectContaining({ confirmText: '设置用户名' }));
    meContext.username = 'member';
    await MePage.methods.onXhsMenuTap.call(meContext);
    expect(delSpy).not.toHaveBeenCalled();
    expect(ConfirmDialogModule.default).toHaveBeenLastCalledWith(expect.objectContaining({ confirmText: '设置密码' }));
    meContext.hasPassword = true;
    await MePage.methods.onXhsMenuTap.call(meContext);
    expect(delSpy).toHaveBeenCalledWith('/users/42/xhs', null, true);

    expect(visibleProfileName(`xhs_${'a'.repeat(32)}`)).toBe('');
    expect(visibleProfileName('hinghwa_lover')).toBe('hinghwa_lover');
  });
});

describe('Xiaohongshu 3:4 vertical poster, copywriting, and .xhsml markup audit', () => {
  const miniOrigin = 'https://mini.example.invalid/app';

  beforeEach(() => {
    vi.stubEnv('VITE_H5_BASE_URL', miniOrigin);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
    vi.unstubAllEnvs();
  });

  it('paints classic 4:5 (1080x1350) by default and Xiaohongshu 3:4 (1080x1440) on demand', () => {
    const fields = {
      url: `${miniOrigin}/pages/entries/details?id=12`,
      title: '落雨',
      units: [{ char: '落', syllable: 'lo2' }, { char: '雨', syllable: 'ho3' }],
      gloss: '下雨',
      dialect: '莆田',
      caption: '扫码查词条',
    };

    const classicCanvas = createCanvasMock();
    posterCanvas.paintPoster(classicCanvas, fields);
    expect([classicCanvas.width, classicCanvas.height]).toEqual([1080, 1350]);

    const xhsCanvas = createCanvasMock();
    posterCanvas.paintPoster(xhsCanvas, { ...fields, aspectRatio: '3:4' });
    expect([xhsCanvas.width, xhsCanvas.height]).toEqual([1080, 1440]);
  });

  it('generates Xiaohongshu note copywriting with required hashtags and copies via LexiconPoster', async () => {
    const copy = posterCanvas.buildXhsNoteCopy({
      title: '落雨',
      units: [{ char: '落', syllable: 'lo2' }, { char: '雨', syllable: 'ho3' }],
      gloss: '下雨',
      dialect: '闽语 › 莆仙 › 莆田',
    });
    expect(copy).toContain('落雨');
    expect(copy).toContain('lo2 ho3');
    expect(copy).toContain('下雨');
    expect(copy).toContain('#方言 #莆田 #兴化语记 #乡声集盒 #方言词卡');

    // In mp-xhs mode, LexiconPoster defaults to 3:4 (1080x1440), supports globalThis.xhs,
    // allows live switching to 4:5, and copies XHS copywriting with success toast.
    vi.spyOn(platform, 'isXhsMiniProgram').mockReturnValue(true);
    vi.spyOn(rawRequest, 'get').mockResolvedValue(sampleEntry);

    const canvasNode = createCanvasMock();
    const query = {
      in: vi.fn(() => query),
      select: vi.fn(() => query),
      fields: vi.fn((_opts, done) => {
        done({ node: canvasNode });
        return query;
      }),
      exec: vi.fn(),
    };
    const canvasToTempFilePath = vi.fn(({ success, height }) => (
      success({ tempFilePath: `xhsfile://poster-${height}.png` })
    ));
    const setClipboardData = vi.fn(({ success }) => success?.());
    const showToast = vi.fn();

    vi.stubGlobal('xhs', { canvasToTempFilePath });
    vi.stubGlobal('uni', {
      createSelectorQuery: () => query,
      getStorageSync: () => '',
      setClipboardData,
      showToast,
      onThemeChange: vi.fn(),
      offThemeChange: vi.fn(),
    });
    expect(canUseMiniPosterCanvas()).toBe(true);

    const wrapper = mount(LexiconPoster, {
      props: {
        kind: 'entry', id: 12, reading: 5, sense: 8,
      },
      global: { stubs: { TPopup: { template: '<div><slot /></div>' } } },
    });
    expect(wrapper.vm.aspectRatio).toBe('3:4');

    await wrapper.vm.make(false);
    expect(canvasToTempFilePath).toHaveBeenLastCalledWith(expect.objectContaining({
      width: 1080, height: 1440, destWidth: 1080, destHeight: 1440,
    }));

    // Switch to classic 4:5 live
    const classicBtn = wrapper.findAllComponents(BaseButton)
      .find((btn) => btn.props('text') === '经典 4:5');
    classicBtn.vm.$emit('click');
    await flushPromises();
    expect(wrapper.vm.aspectRatio).toBe('4:5');
    expect(canvasToTempFilePath).toHaveBeenLastCalledWith(expect.objectContaining({
      width: 1080, height: 1350, destWidth: 1080, destHeight: 1350,
    }));

    // Copy Xiaohongshu note copywriting
    const copyBtn = wrapper.findAllComponents(BaseButton)
      .find((btn) => btn.props('text') === '复制小红书文案');
    copyBtn.vm.$emit('click');
    expect(setClipboardData).toHaveBeenCalledWith(expect.objectContaining({
      data: expect.stringContaining('#方言 #莆田 #兴化语记 #乡声集盒 #方言词卡'),
    }));
    expect(showToast).toHaveBeenCalledWith(expect.objectContaining({
      title: '小红书文案已复制',
      icon: 'success',
    }));
    wrapper.unmount();
  });

  it('audits compiled .xhsml templates against embedded <video> and <web-view>', () => {
    const root = mkdtempSync(join(tmpdir(), 'xhs-markup-audit-'));
    try {
      expect(() => auditXhsMarkup(root)).toThrow('No compiled XHSML');
      mkdirSync(join(root, 'pages', 'entries'), { recursive: true });
      const file = join(root, 'pages', 'entries', 'details.xhsml');
      writeFileSync(file, '<view class="entry"><!-- <video /> --><text>乡音</text></view>');
      expect(auditXhsMarkup(root)).toBe(1);
      writeFileSync(file, '<view><web-view src="https://example.com" /></view>');
      expect(() => auditXhsMarkup(root)).toThrow('details.xhsml');
    } finally {
      rmSync(root, { recursive: true, force: true });
    }
  });
});

describe('miniIconStyles WOFF1 subsetting and base64 inline @font-face', () => {
  it('replaces external tdesign.gtimg.com URLs with a deterministic <=20KB subsetted WOFF1 data URL', () => {
    const frontendRoot = resolve('.');
    const iconCssPath = resolve(frontendRoot, 'node_modules/@tdesign/uniapp/dist/icon/icon.css');
    const sourceCss = readFileSync(iconCssPath, 'utf8');

    const pluginA = miniIconStyles(frontendRoot);
    const transformed = pluginA.transform(sourceCss, iconCssPath);
    const transformedAgain = miniIconStyles(frontendRoot).transform(sourceCss, iconCssPath);

    expect(transformed).toBeTypeOf('string');
    expect(transformed).toBe(transformedAgain);
    expect(transformed).not.toContain('tdesign.gtimg.com');
    expect(transformed).not.toMatch(/https?:\/\//iu);
    expect(transformed).toContain('.t-icon {');
    expect(transformed).toContain('.t-icon-share:before');
    expect(transformed).toContain('.t-icon-search:before');

    const dataUrlMatch = transformed.match(/url\("data:font\/woff;base64,([A-Za-z0-9+/=]+)"\)\s*format\("woff"\)/u);
    expect(dataUrlMatch).not.toBeNull();
    const base64Payload = dataUrlMatch[1];
    expect(base64Payload.length).toBeLessThan(30000);

    const woffBytes = Buffer.from(base64Payload, 'base64');
    expect(woffBytes.length).toBeLessThanOrEqual(MAX_INLINE_ICON_FONT_BYTES);
    expect(woffBytes.length).toBeGreaterThan(2000);
    expect(woffBytes.readUInt32BE(8)).toBe(woffBytes.length);

    const { tables } = parseWoffTables(woffBytes);
    expect(Object.keys(tables).sort()).toEqual([
      'OS/2', 'cmap', 'glyf', 'head', 'hhea', 'hmtx', 'loca', 'maxp', 'name', 'post',
    ]);
    const headCopy = Buffer.from(tables.head);
    const headOffsetIndex = Object.keys(tables).sort().indexOf('head');
    const recordedHeadCsum = woffBytes.readUInt32BE(44 + headOffsetIndex * 20 + 16);
    headCopy.writeUInt32BE(0, 8);
    expect(sfntChecksum(headCopy)).toBe(recordedHeadCsum);
  });
});

describe('compiled mini program sharing', () => {
  it.each(['mp-qq', 'mp-weixin', 'mp-xhs'])('includes native callbacks and menu in %s', (target) => {
    initPreContext(target);
    const compile = (file) => preJs(readFileSync(resolve('src', file), 'utf8'));
    const pages = ['exams/index', 'phonology/filter', 'concepts/index', 'concepts/atlas', 'search', 'index'];
    pages.forEach((page) => {
      const source = compile(`pages/${page}.vue`);
      expect(source, page).toContain('onShareAppMessage()');
      expect(source.includes('onShareTimeline()'), page).toBe(target === 'mp-weixin');
      if (page === 'search') expect(source).toContain('decodeURIComponent(options.sharedKeyword)');
    });
    const menu = compile('services/pageShare.js');
    expect(menu).toContain('uni.showShareMenu(');
    expect(menu.includes('shareTimeline')).toBe(target === 'mp-weixin');
  });
});

describe('mp-xhs native share on tool/exam pages and inline poster entries', () => {
  beforeEach(() => {
    globalThis.getApp = vi.fn(() => ({ globalData: {} }));
    vi.stubGlobal('uni', {
      getStorageSync: vi.fn(() => ''),
      setStorageSync: vi.fn(),
      removeStorageSync: vi.fn(),
      showShareMenu: vi.fn(),
      hideShareMenu: vi.fn(),
      setClipboardData: vi.fn(),
      showToast: vi.fn(),
      onThemeChange: vi.fn(),
      offThemeChange: vi.fn(),
    });
  });

  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('opens only public QQ report and quiz parameters, ignoring private and invalid values', () => {
    vi.stubGlobal('uni', { reLaunch: vi.fn(), navigateTo: vi.fn() });
    vi.stubGlobal('getCurrentPages', () => []);
    const id = 'r'.repeat(32);
    openQQSharedContent({
      box_share: 'examReport', id, token: 'private', score: 90,
    });
    expect(uni.reLaunch).toHaveBeenCalledWith({ url: `/pages/exams/report?id=${id}` });
    openQQSharedContent({ box_share: 'examReport', id: 'bad' });
    expect(uni.reLaunch).toHaveBeenCalledTimes(1);
    vi.stubGlobal('getCurrentPages', () => [{ route: 'pages/index' }]);
    openQQSharedContent({
      box_share: 'phonologyFilter', dialect: 'pxm', tool: 'quiz', quiz: 'v1', answers: 'secret',
    });
    expect(uni.navigateTo).toHaveBeenCalledWith({
      url: '/pages/phonology/filter?dialect=pxm&tool=quiz&quiz=v1',
    });
    openQQSharedContent({
      box_share: 'phonologyFilter', dialect: 'pxm', tool: 'quiz', quiz: '../bad',
    });
    expect(uni.navigateTo).toHaveBeenCalledTimes(1);
  });

  it.each([
    ['/pages/phonology/filter', 'dialect=%E9%97%BD&tool=quiz&quiz=v1'],
    ['/pages/concepts/atlas', 'layer=recording&place=%E9%97%BD'],
    ['/pages/concepts/index', 'q=%E9%97%BD'],
    ['/pages/search', 'mode=sound&sharedKeyword=%E9%97%BD'],
  ])('handles encoded and decoded QQ launch options for %s', (path, query) => {
    vi.spyOn(platform, 'isQQMiniProgram').mockReturnValue(true);
    vi.stubGlobal('uni', { reLaunch: vi.fn() });
    vi.stubGlobal('getCurrentPages', () => []);
    const message = nativePageShareMessage({ path: `${path}?${query}` });
    const raw = Object.fromEntries(message.query.split('&').map((pair) => pair.split('=')));
    const decoded = Object.fromEntries(new URLSearchParams(message.query));
    [raw, decoded].forEach((options) => {
      uni.reLaunch.mockClear();
      openQQSharedContent({ ...options, token: 'private', answer: 'secret' });
      expect(uni.reLaunch).toHaveBeenCalledWith({ url: message.path });
    });
  });

  it.each(['mp-qq', 'mp-xhs'])('%s enables native open-type="share" on phonology quiz and preserves narrow-screen .tools-selector wrap', async (target) => {
    vi.spyOn(platform, 'isQQMiniProgram').mockReturnValue(target === 'mp-qq');
    vi.spyOn(platform, 'canUseNativeMiniProgramShare').mockReturnValue(true);
    const sharePageSpy = vi.spyOn(pageShareService, 'sharePage');
    const showMenuSpy = vi.spyOn(pageShareService, 'showWechatShareMenu');
    vi.spyOn(localToolsService, 'loadLocalMaterials').mockResolvedValueOnce({
      dialect: { name: '闽语 · 莆仙片 · 仙游县 · 度尾长名称点', qualified_code: '闽.莆仙.仙游' },
      packs: {
        quiz: {
          version: 'quiz-v1',
          title: '口音挑战',
          source: '测试题源',
          content: {
            questions: [{ prompt: '听音辨字', options: ['甲', '乙'], answer: 0 }],
          },
        },
      },
      quiz_unavailable: false,
    });

    const wrapper = mount(LocalToolsPage, {
      global: { stubs: { PageShell: { template: '<main><slot /></main>' } } },
    });
    await LocalToolsPage.onLoad.call(wrapper.vm, { tool: 'quiz', dialect: '闽.莆仙.仙游' });
    await flushPromises();
    LocalToolsPage.onShow.call(wrapper.vm);

    expect(showMenuSpy).toHaveBeenCalled();
    const shareBtn = wrapper.findAllComponents(BaseButton)
      .find((btn) => btn.props('ariaLabel') === '分享这组题' || btn.attributes('title') === '分享这组题');
    expect(shareBtn).toBeDefined();
    expect(shareBtn.props('openType')).toBe('share');

    shareBtn.vm.$emit('click');
    expect(sharePageSpy).not.toHaveBeenCalled();

    const shared = LocalToolsPage.onShareAppMessage.call(wrapper.vm);
    const expectedQuizPath = '/pages/phonology/filter'
      + '?dialect=%E9%97%BD.%E8%8E%86%E4%BB%99.%E4%BB%99%E6%B8%B8&tool=quiz&quiz=quiz-v1';
    expect(shared.path).toBe(expectedQuizPath);
    if (target === 'mp-qq') expect(shared.query).toBe(`box_share=phonologyFilter&${expectedQuizPath.split('?')[1]}`);
    expect(shared.path).not.toMatch(/score|answer|result|token/iu);
    wrapper.unmount();

    const filterSource = readFileSync(resolve('src/pages/phonology/filter.vue'), 'utf8');
    expect(filterSource).toMatch(/\/\/ #ifdef MP-WEIXIN\s+onShareTimeline\(/u);
    expect(filterSource).toMatch(/\.tools-selector\s*\{[^}]*flex-wrap:\s*wrap;/u);
  });

  it.each(['mp-qq', 'mp-xhs'])('%s enables native open-type="share" on exams/index.vue without leaking score, answers, or token', async (target) => {
    vi.spyOn(platform, 'isQQMiniProgram').mockReturnValue(target === 'mp-qq');
    vi.spyOn(platform, 'canUseNativeMiniProgramShare').mockReturnValue(true);
    const sharePageSpy = vi.spyOn(pageShareService, 'sharePage');
    const showMenuSpy = vi.spyOn(pageShareService, 'showWechatShareMenu');
    const token = 't'.repeat(43);
    const publicShareId = 'r'.repeat(32);
    const questions = Array.from({ length: 20 }, (_, index) => ({
      id: index + 1,
      question: `题目 ${index + 1}`,
      options: ['甲', '乙'],
      audio_url: '',
    }));

    vi.spyOn(examsService, 'readExamToken').mockReturnValue(token);
    vi.spyOn(examsService, 'resumeExam').mockResolvedValueOnce({
      token,
      questions,
      result: {
        score: 95, level: '熟练', correct: 19, total: 20,
      },
      share_id: '',
      expires_at: '',
    });
    vi.spyOn(examsService, 'setExamSharing').mockResolvedValueOnce(publicShareId);

    const wrapper = mount(ExamPage, {
      global: { stubs: { PageShell: { template: '<main><slot /></main>' } } },
    });
    ExamPage.onLoad.call(wrapper.vm);
    await flushPromises();

    // Before enabling public report sharing, onShareAppMessage shares only the clean exam route.
    const beforeOptIn = ExamPage.onShareAppMessage.call(wrapper.vm);
    expect(beforeOptIn.path).toBe('/pages/exams/index');
    expect(JSON.stringify(beforeOptIn)).not.toMatch(/95|token|answer|correct/iu);

    await wrapper.vm.enableShare();
    expect(showMenuSpy).toHaveBeenCalled();
    await wrapper.vm.$nextTick();

    const shareBtn = wrapper.findAllComponents(BaseButton)
      .find((btn) => btn.props('ariaLabel') === '分享成绩' || btn.attributes('title') === '分享成绩');
    expect(shareBtn).toBeDefined();
    expect(shareBtn.props('openType')).toBe('share');
    await shareBtn.vm.$emit('click');
    expect(sharePageSpy).not.toHaveBeenCalled();

    const afterOptIn = ExamPage.onShareAppMessage.call(wrapper.vm);
    expect(afterOptIn.path).toBe(`/pages/exams/report?id=${publicShareId}`);
    expect(JSON.stringify(afterOptIn)).not.toContain(token);
    expect(JSON.stringify(afterOptIn)).not.toContain('95');
    if (target === 'mp-qq') {
      expect(afterOptIn.query).toBe(`box_share=examReport&id=${publicShareId}`);
      vi.spyOn(examsService, 'setExamSharing').mockResolvedValueOnce('');
      await wrapper.vm.revokeShare();
      const revoked = ExamPage.onShareAppMessage.call(wrapper.vm);
      expect(revoked.path).toBe('/pages/exams/index');
      expect(JSON.stringify(revoked)).not.toContain(publicShareId);
    }
    wrapper.unmount();
  });

  it('wires mp-xhs native share menu and onShareAppMessage on concepts/index.vue and concepts/atlas.vue', async () => {
    vi.spyOn(platform, 'canUseNativeMiniProgramShare').mockReturnValue(true);
    const showMenuSpy = vi.spyOn(pageShareService, 'showWechatShareMenu');
    vi.spyOn(lexiconService, 'listLexiconTopics').mockResolvedValue({ results: [], next: null });

    const conceptsWrapper = mount(ConceptsIndexPage, {
      global: {
        stubs: {
          PageShell: { template: '<main><slot /></main>' },
          DialectTreeFilterBar: true,
          RegionalSoundPreviews: true,
        },
      },
    });
    ConceptsIndexPage.onShow.call(conceptsWrapper.vm);
    expect(showMenuSpy).toHaveBeenCalledTimes(1);
    expect(ConceptsIndexPage.onShareAppMessage.call(conceptsWrapper.vm)).toMatchObject({
      path: '/pages/concepts/index',
    });
    conceptsWrapper.unmount();

    const atlasWrapper = mount(AtlasPage, {
      global: {
        stubs: {
          PageShell: { template: '<main><slot /></main>' },
          LexiconAtlas: true,
        },
      },
    });
    AtlasPage.onLoad.call(atlasWrapper.vm, {});
    AtlasPage.onShow.call(atlasWrapper.vm);
    expect(showMenuSpy).toHaveBeenCalledTimes(2);
    expect(AtlasPage.onShareAppMessage.call(atlasWrapper.vm)).toMatchObject({
      path: '/pages/concepts/atlas',
    });
    atlasWrapper.unmount();

    ['src/pages/concepts/index.vue', 'src/pages/concepts/atlas.vue'].forEach((rel) => {
      const src = readFileSync(resolve(rel), 'utf8');
      expect(src).toMatch(/\/\/ #ifdef MP-WEIXIN\s+onShareTimeline\(/u);
    });
  });

  it('exposes inline recording poster entry on MP-XHS in InlinePhonetic and ConceptComparisonMatrix', async () => {
    const inlineSource = readFileSync(resolve('src/components/lexicon/InlinePhonetic.vue'), 'utf8');
    const matrixSource = readFileSync(resolve('src/components/lexicon/ConceptComparisonMatrix.vue'), 'utf8');
    expect(inlineSource).toContain('<!-- #ifdef H5 || MP-WEIXIN || MP-XHS -->');
    expect(matrixSource).toContain('// #ifdef MP-WEIXIN || MP-XHS');

    vi.spyOn(playbackAvailability, 'canPlayRecording').mockResolvedValueOnce(true);
    const openReadingPoster = vi.fn();
    const wrapper = mount(InlinePhonetic, {
      props: {
        recordingId: 77,
        iconOnly: true,
        label: '莆田 落雨',
      },
      global: {
        provide: { openReadingPoster },
      },
    });
    await flushPromises();
    const posterBtn = wrapper.findComponent(BaseButton);
    expect(posterBtn.exists()).toBe(true);
    posterBtn.vm.$emit('click');
    expect(openReadingPoster).toHaveBeenCalledWith(77);
    wrapper.unmount();
  });
});
