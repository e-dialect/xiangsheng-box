import {
  mkdtempSync, mkdirSync, readFileSync, rmSync, writeFileSync,
} from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';
import vm from 'node:vm';
import { flushPromises, mount } from '@vue/test-utils';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';

import BaseButton from '@/components/BaseButton.vue';
import * as ConfirmDialogModule from '@/components/ConfirmDialog';
import LexiconPoster from '@/components/lexicon/LexiconPoster.vue';
import LoginPage from '@/pages/login/login.vue';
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
import * as loginService from '@/services/login';
import * as platform from '@/services/platform';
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
