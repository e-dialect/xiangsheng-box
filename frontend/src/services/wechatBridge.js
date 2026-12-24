/* eslint-env browser */
/* global plus */
import rawRequest from '@/utils/rawRequest';
import * as platform from '@/services/platform';

function isH5() {
  return 'isH5Runtime' in platform && typeof platform.isH5Runtime === 'function'
    ? Boolean(platform.isH5Runtime())
    : false;
}

function canUseWechatAuth() {
  if ('default' in platform && typeof platform.default === 'function' && platform.default()) {
    return true;
  }
  if ('isWechatMiniProgram' in platform && typeof platform.isWechatMiniProgram === 'function') {
    return Boolean(platform.isWechatMiniProgram());
  }
  return false;
}

const BRIDGE = '/login/wechat/bridge';
const STORAGE_KEY = 'wechat_login_request';
const options = {
  auth: false, visitor: false, loading: false, timeout: 18000,
};

export function bridgeChannel() {
  if (!isH5()) return 'app';
  const { userAgent, maxTouchPoints } = window.navigator;
  const mobile = /Android|iPhone|iPad|iPod|Mobile/i.test(userAgent)
    || (/Macintosh/i.test(userAgent) && maxTouchPoints > 1);
  return mobile ? 'web' : 'web_qr';
}

export function readBridgeAttempt() {
  if (!isH5()) return null;
  try {
    return JSON.parse(window.sessionStorage.getItem(STORAGE_KEY));
  } catch {
    return null;
  }
}

export function storeBridgeAttempt(attempt) {
  if (!isH5()) return;
  try {
    if (attempt) window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(attempt));
    else window.sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    // Storage may be unavailable; the initiator can still redeem in the open page.
  }
}

export function openBridgeLink(url, onError) {
  if (isH5()) {
    window.location.assign(url);
    return;
  }
  // #ifdef APP-PLUS
  if (typeof plus !== 'undefined' && plus.runtime?.openURL) {
    plus.runtime.openURL(url, onError);
    return;
  }
  // #endif
  onError();
}

export function getBridgeAvailability() {
  return rawRequest.get(`${BRIDGE}/availability`, {}, options);
}

export function startBridge(channel) {
  return rawRequest.post(`${BRIDGE}/start`, { channel }, options);
}

function exchangeParams(attempt) {
  return { request_id: attempt.request_id, exchange_key: attempt.exchange_key };
}

export function exchangeBridge(attempt) {
  return rawRequest.post(`${BRIDGE}/exchange`, exchangeParams(attempt), options);
}

export function cancelBridge(attempt) {
  return rawRequest.post(`${BRIDGE}/cancel`, exchangeParams(attempt), options);
}

export function bridgeDetails(requestId) {
  return rawRequest.get(`${BRIDGE}/details`, { request_id: requestId }, options);
}

export function getBridgeRequestId(query = {}) {
  const id = query.request_id || query.scene || '';
  return typeof id === 'string' && /^[0-9a-f]{32}$/.test(id) ? id : '';
}

export async function getWechatCode() {
  if (!canUseWechatAuth()) throw new Error('当前平台不支持微信授权');
  const result = await uni.login();
  if (!result?.code) throw new Error('无法取得微信登录凭证，请重试');
  return result.code;
}

export async function confirmBridge(requestId, action, accountId, isCurrent = () => true) {
  const paths = { bound: 'confirm-bound', register: 'confirm-register', bind: 'bind-confirm' };
  const payload = { request_id: requestId, jscode: await getWechatCode() };
  if (!isCurrent()) return null;
  if (action === 'bind') payload.account_id = accountId;
  return rawRequest.post(`${BRIDGE}/${paths[action]}`, payload, { ...options, auth: action === 'bind' });
}
