import {
  goHome, goLogin, goSearch, openPage, ROUTES,
} from '@/services/navigation';
import {
  clearInterceptIntent,
  peekInterceptIntent,
  saveInterceptIntent,
  stageResumedTask,
  keepCancelledEditor,
  currentEditorIntent,
} from '@/services/authGuard';
import {
  AUTH_DESTINATION_KINDS,
  resolveAuthDestination,
} from '@/services/authJourney';
import {
  needsDialectOnboarding,
  ONBOARDING_REASONS,
  toDialectOnboarding,
} from '@/services/dialectOnboarding';
import { readTrail, returnToTask } from '@/services/authOrigin';
import { notify } from '@/services/feedback';
import * as platform from '@/services/platform';
import { hydrateAppSessionFromStorage } from '@/services/session';
import { getWechatCode } from '@/services/wechatBridge';
import { endGuestDraftSession } from '@/services/recordingDrafts';
import { detachVisitForLogin, transferVisit } from '@/services/guestVisit';
import { afterThemeLogin, afterThemeLogout } from '@/services/themeApi';
import rawRequest from '../utils/rawRequest';

function canUseWechatAuth() {
  if ('default' in platform && typeof platform.default === 'function' && platform.default()) {
    return true;
  }
  if ('isWechatMiniProgram' in platform && typeof platform.isWechatMiniProgram === 'function') {
    return Boolean(platform.isWechatMiniProgram());
  }
  return false;
}

function canUseXhsAuth() {
  return 'isXhsMiniProgram' in platform && typeof platform.isXhsMiniProgram === 'function'
    ? Boolean(platform.isXhsMiniProgram())
    : false;
}

export async function getXhsCode() {
  if (!canUseXhsAuth()) throw new Error('当前平台不支持小红书授权');
  if (typeof uni === 'undefined' || typeof uni.login !== 'function') {
    throw new Error('无法取得小红书登录凭证，请重试');
  }
  const code = await new Promise((resolve, reject) => {
    let settled = false;
    const finish = (fn, val) => {
      if (settled) return;
      settled = true;
      fn(val);
    };
    try {
      const maybePromise = uni.login({
        success: (res) => finish(resolve, res?.code || ''),
        fail: (err) => finish(reject, err || new Error('获取小红书授权失败')),
      });
      if (maybePromise && typeof maybePromise.then === 'function') {
        maybePromise.then(
          (res) => finish(resolve, Array.isArray(res) ? (res[1]?.code || '') : (res?.code || '')),
          (err) => finish(reject, err),
        );
      }
    } catch (err) {
      finish(reject, err);
    }
  });
  if (!code) throw new Error('无法取得小红书登录凭证，请重试');
  return code;
}

export function resumeInterruptedPageAfterLogin(userId = uni.getStorageSync('id')) {
  const intent = peekInterceptIntent();
  if (!intent) return false;
  const destination = resolveAuthDestination(intent);
  clearInterceptIntent();
  if (intent.ownerId && String(intent.ownerId) !== String(userId)) {
    keepCancelledEditor(intent);
    goSearch({ reset: true });
    return true;
  }
  if (destination.kind === AUTH_DESTINATION_KINDS.URL) {
    if (intent.action === 'wechat_bind' && !intent.context.requestId && intent.context.returnIntent) {
      saveInterceptIntent(intent.context.returnIntent);
    } else {
      stageResumedTask(intent, userId);
    }
    const editor = intent.context.editor || ['dm', 'content_feedback', 'record_recording'].includes(intent.action);
    returnToTask(destination, readTrail(intent), { reuse: !editor });
  } else {
    goHome(true);
  }
  return true;
}

/**
 * 加载用户信息到 app.globalData
 */
export async function loadUserInfo(isCurrent = () => true) {
  if (!isCurrent()) return null;
  const id = hydrateAppSessionFromStorage();
  if (!id) {
    return null;
  }
  const app = getApp();
  const token = uni.getStorageSync('token');
  return rawRequest.get(`/users/${id}`).then((res) => {
    if (!isCurrent() || token !== uni.getStorageSync('token') || String(id) !== String(uni.getStorageSync('id'))) {
      return null;
    }
    if (String(res?.user?.id) !== String(id) || typeof res?.user?.has_password !== 'boolean') {
      // An expired bearer token can still read the public form of this profile.
      throw Object.assign(new Error('登录已过期，请重新验证账号'), { statusCode: 401 });
    }
    app.globalData.userInfo = res.user;
    app.globalData.contribution = res.contribution;
    app.globalData.id = res.user.id;
    hydrateAppSessionFromStorage(app.globalData);
    return res.user;
  });
}

function expireSession(token, message, returnToLogin = false) {
  if (uni.getStorageSync('token') !== token) return;
  const editor = currentEditorIntent();
  if (editor) saveInterceptIntent({ ...editor, ownerId: uni.getStorageSync('id') });
  endGuestDraftSession();
  uni.removeStorageSync('token');
  uni.removeStorageSync('id');
  uni.removeStorageSync('auth_pending_profile');
  hydrateAppSessionFromStorage();
  afterThemeLogout();
  if (editor || returnToLogin) goLogin();
  uni.showToast({ title: message || '登录已过期，请重新登录', icon: 'error' });
}

export function pendingLoginProfileKey() {
  const pending = uni.getStorageSync('auth_pending_profile');
  if (!pending || !uni.getStorageSync('token') || pending.id !== String(uni.getStorageSync('id'))) return '';
  return pending.key || `legacy:${pending.id}`;
}

export function pendingLoginProfile() {
  return Boolean(pendingLoginProfileKey());
}

export async function retryLoginProfile(key = pendingLoginProfileKey()) {
  const isCurrent = () => key && pendingLoginProfileKey() === key;
  if (!isCurrent()) return false;
  const pending = uni.getStorageSync('auth_pending_profile');
  const token = uni.getStorageSync('token');
  let user;
  try {
    user = await loadUserInfo(isCurrent);
  } catch (error) {
    if (isCurrent() && error.statusCode === 401) expireSession(token, error.message, true);
    return false;
  }
  if (!user || !isCurrent() || pending.id !== String(user.id)) return false;
  uni.removeStorageSync('auth_pending_profile');
  if (needsDialectOnboarding(user)) {
    const reason = pending.isNew ? ONBOARDING_REASONS.NEW_USER : ONBOARDING_REASONS.MISSING_DIALECT;
    toDialectOnboarding(reason, true);
  } else if (!resumeInterruptedPageAfterLogin(user.id)) {
    goHome(true);
  }
  return true;
}

export async function afterLogin(res, options = {}) {
  if (options.isCurrent && !options.isCurrent()) return;
  uni.showToast({
    title: '登录成功',
    icon: 'success',
  });
  detachVisitForLogin(res.id);
  endGuestDraftSession();
  uni.setStorageSync('token', res.token);
  uni.setStorageSync('id', res.id);
  const key = globalThis.crypto?.randomUUID?.() || `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
  uni.setStorageSync('auth_pending_profile', { id: String(res.id), key, isNew: Boolean(options.isNew) });
  hydrateAppSessionFromStorage();
  options.onProfilePending?.(key);
  const isCurrent = () => pendingLoginProfileKey() === key;
  try {
    await Promise.all([afterThemeLogin(res.id, isCurrent), transferVisit(res.id)]);
  } catch {
    // Theme merge is handled on theme-center; login must not fail.
  }
  if (isCurrent() && !await retryLoginProfile(key) && isCurrent()) {
    options.onProfileRetry?.(key);
    openPage(ROUTES.login, { profile_retry: key }, { replace: true });
  }
}

/**
 * 小程序一键登录
 */
function generateUsernameSuffix(length = 10) {
  const chars = 'abcdefghijklmnopqrstuvwxyz0123456789';
  let suffix = '';
  for (let i = 0; i < length; i += 1) {
    suffix += chars.charAt(Math.floor(Math.random() * chars.length));
  }
  return suffix;
}

/**
 * 使用微信 code 进行一键注册
 */
export async function registerWithWechatCode(code, options = {}) {
  if (!canUseWechatAuth()) throw new Error('当前平台不支持微信授权');
  const { isCurrent = () => true } = options;
  if (!isCurrent()) return;
  const res = await rawRequest.post('/users/wechat/register', {
    jscode: code,
    username: `wx_${generateUsernameSuffix()}`,
  }, { auth: false });
  if (isCurrent()) await afterLogin(res, { ...options, isNew: true });
}

export async function mpLogin(onFallback = () => goLogin(), options = {}) {
  const { isCurrent = () => true } = options;
  if (!canUseWechatAuth()) {
    if (isCurrent()) onFallback();
    return;
  }
  let code;
  try {
    code = await getWechatCode();
  } catch {
    if (isCurrent()) onFallback();
    return;
  }
  if (!isCurrent()) return;
  try {
    const result = await rawRequest.post('/login/wechat', { jscode: code }, { auth: false });
    if (isCurrent()) await afterLogin(result, options);
  } catch (error) {
    if (!isCurrent()) return;
    if (error.statusCode === 404 && (error.data?.reason === 'wechat_unbound' || error.message === '当前微信未绑定账号')) {
      openPage(ROUTES.wechatConfirm, { native: 1 });
      return;
    }
    uni.showToast({ title: error.message || '微信登录失败，请重试', icon: 'none' });
  }
}

export async function xhsLogin(onFallback = () => goLogin(), options = {}) {
  const { isCurrent = () => true } = options;
  if (!canUseXhsAuth()) {
    if (isCurrent()) onFallback();
    return null;
  }
  let code;
  try {
    code = await getXhsCode();
  } catch (error) {
    if (isCurrent()) {
      notify({ title: error?.message || '小红书授权失败，请重试', icon: 'none' });
      onFallback();
    }
    return null;
  }
  if (!isCurrent()) return null;
  try {
    const result = await rawRequest.post(
      '/login/xhs',
      { code, auto_register: true },
      { auth: false },
    );
    if (isCurrent()) {
      await afterLogin(result, { ...options, isNew: Boolean(result?.is_new) });
    }
    return result;
  } catch (error) {
    if (!isCurrent()) return null;
    notify({ title: error?.message || '小红书登录失败，请重试', icon: 'none' });
    return null;
  }
}

/**
 * 账号密码登录
 * @param username 用户名
 * @param password 密码
 */
export async function normalLogin(username, password, options = {}) {
  if (!username) {
    uni.showToast({
      title: '请输入用户名',
      icon: 'error',
    });
    return null;
  }
  if (!password) {
    uni.showToast({
      title: '请输入密码',
      icon: 'error',
    });
    return null;
  }
  try {
    const res = await rawRequest.post('/login', {
      username,
      password,
    }, { auth: false, visitor: false });
    if (options.isCurrent && !options.isCurrent()) return null;
    await afterLogin(res, options);
    return res;
  } catch (err) {
    if (options.isCurrent && !options.isCurrent()) return null;
    switch (err.statusCode) {
      case 401:
        uni.showToast({
          title: '用户名或密码错误',
          icon: 'error',
        });
        break;
      default:
        uni.showToast({
          title: err.statusCode === 429 ? '尝试次数过多，请稍后再试' : '暂时无法登录，请稍后重试',
        });
    }
    return null;
  }
}

/**
 * 更新 Token 并登录
 * @returns {Promise<boolean>} 是否登录成功
 */
export async function getLoginStatus() {
  const owner = hydrateAppSessionFromStorage();
  let token = uni.getStorageSync('token');
  let storedId = uni.getStorageSync('id');
  const sameOwner = () => String(storedId || '') === String(uni.getStorageSync('id') || '');
  if (!token || (storedId && !owner) || pendingLoginProfile()) {
    return false;
  }

  try {
    const res = await rawRequest.put('/login', {});
    if (!sameOwner() || token !== uni.getStorageSync('token')) return false;
    if (storedId && String(storedId) !== String(res.id)) return false;
    token = res.token;
    storedId = res.id;
    uni.setStorageSync('token', token);
    uni.setStorageSync('id', storedId);
    return Boolean(await loadUserInfo());
  } catch (error) {
    if (error.statusCode === 401 && sameOwner()) expireSession(token, error.message);
    return false;
  }
}

export function getLoginStatusSync() {
  return !!(uni.getStorageSync('token'));
}
