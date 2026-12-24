import { endGuestDraftSession } from '@/services/guestDraftSession';
import { ensureGuestVisit, verifiedVisitorHeaders } from '@/services/guestVisit';
import { compiledStation } from '@/const/branding';
import * as platform from '@/services/platform';
import { BASE_URL } from '@/const/urls';
import { currentEditorIntent, saveInterceptIntent } from '@/services/authGuard';
import { livePages } from '@/services/authOrigin';
import { goLogin } from '@/services/navigation';
import {
  hideLoading as hideGlobalLoading,
  notifyError as notifyGlobalError,
  showLoading as showGlobalLoading,
} from '@/services/feedback';

const DEFAULT_OPTIONS = {
  auth: true,
  visitor: true,
  silent: false,
  redirectOnUnauthorized: true,
  loading: true,
  loadingTitle: '加载中',
  timeout: 0,
};

const TOKEN_STORAGE_KEY = 'token';
const VISITOR_STORAGE_KEY = 'visitor_id';

function resolveOptions(options = {}) {
  return {
    ...DEFAULT_OPTIONS,
    ...options,
  };
}

function authHeaders(enabled) {
  if (!enabled) return {};
  const token = uni.getStorageSync(TOKEN_STORAGE_KEY);
  if (!token) return {};
  return {
    Authorization: `Bearer ${token}`,
  };
}

function visitorHeaders() {
  const verified = verifiedVisitorHeaders();
  if (verified['X-Visitor-ID']) return verified;
  const visitorId = uni.getStorageSync(VISITOR_STORAGE_KEY);
  if (!visitorId) return {};
  return {
    'X-Visitor-ID': visitorId,
  };
}

function callPlatform(name) {
  return name in platform && typeof platform[name] === 'function'
    ? Boolean(platform[name]())
    : false;
}

export function stationHeaders() {
  const key = compiledStation || import.meta.env.VITE_BOX_PRODUCT_PROFILE;
  let clientPlatform = '';
  if (callPlatform('isWechatMiniProgram')) clientPlatform = 'mp-weixin';
  else if (callPlatform('isXhsMiniProgram')) clientPlatform = 'mp-xhs';
  return {
    ...(key ? { 'X-Box-Station': key } : {}),
    ...(clientPlatform ? { 'X-Box-Platform': clientPlatform } : {}),
  };
}

function buildHeaders(options) {
  return {
    'content-type': 'application/json',
    ...stationHeaders(),
    ...(options.visitor ? visitorHeaders() : {}),
    ...authHeaders(options.auth),
  };
}

function showLoading(options) {
  if (!options.loading) return;
  showGlobalLoading(options.loadingTitle);
}

function hideLoading(options) {
  if (!options.loading) return;
  hideGlobalLoading();
}

function parseUploadResponseData(data) {
  if (typeof data !== 'string') return data || {};
  if (!data.length) return {};
  try {
    return JSON.parse(data);
  } catch (error) {
    return { data };
  }
}

export function createApiError(error) {
  const statusCode = error && error.statusCode ? error.statusCode : 0;
  // uploadFile returns response.data as a JSON string even for HTTP errors.
  const parsed = parseUploadResponseData(error && error.data);
  const payload = parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : {};
  const transportMessage = error?.errMsg && !/:ok$/.test(error.errMsg) ? error.errMsg : '';
  const serverMessage = typeof payload.message === 'string' ? payload.message.trim() : '';
  const message = serverMessage
    || transportMessage
    || error?.message
    || (statusCode >= 500 ? '服务暂不可用，请稍后重试' : '')
    || (statusCode ? `请求失败（HTTP ${statusCode}）` : '网络错误，请检查网络后重试');
  return {
    statusCode,
    code: payload.code || statusCode,
    message,
    data: payload.data && typeof payload.data === 'object' && !Array.isArray(payload.data) ? payload.data : {},
    requestId: payload.request_id || '',
    payload,
    raw: error,
  };
}

let pendingLogin = null;

function notifyError(error, options) {
  const { canPresent = () => true } = options;
  if (!canPresent()) return;
  if (error.statusCode !== 401 || !options.auth || !options.redirectOnUnauthorized) {
    if (!options.silent) notifyGlobalError(error);
    return;
  }
  const { token, page } = options;
  const stillCurrent = () => {
    const pages = livePages();
    return canPresent() && (uni.getStorageSync(TOKEN_STORAGE_KEY) || '') === token
      && pages[pages.length - 1] === page;
  };
  if (!stillCurrent()) return;
  if (pendingLogin && pendingLogin.token === token && pendingLogin.page === page) return;
  const editor = options.authIntent || currentEditorIntent();
  if (options.silent && !editor) return;
  const ownerId = uni.getStorageSync('id');
  const task = editor || { action: 'resume_page', context: {} };
  if (!options.silent) notifyGlobalError(error);
  const pending = { token, page };
  pendingLogin = pending;
  setTimeout(() => {
    if (pendingLogin !== pending) return;
    pendingLogin = null;
    if (!stillCurrent()) return;
    const latest = options.authIntent ? task : currentEditorIntent() || task;
    saveInterceptIntent({ ...latest, ownerId });
    endGuestDraftSession();
    uni.removeStorageSync('token');
    uni.removeStorageSync('id');
    const state = typeof getApp === 'function' ? getApp()?.globalData : null;
    if (state) {
      delete state.userInfo;
      delete state.contribution;
      delete state.id;
    }
    goLogin();
  }, 1000);
}

function captureAuthRequest(options) {
  const pages = livePages();
  const token = options.auth ? uni.getStorageSync(TOKEN_STORAGE_KEY) || '' : '';
  return { ...options, token, page: pages[pages.length - 1] };
}

function responseHeaderValue(headers, key) {
  if (!headers) return '';
  return headers[key] || headers[key.toLowerCase()] || headers[key.toUpperCase()] || '';
}

function persistVisitorId(res) {
  const visitorId = responseHeaderValue(res && res.header, 'X-Visitor-ID');
  if (visitorId && !verifiedVisitorHeaders()['X-Visitor-ID']) {
    uni.setStorageSync(VISITOR_STORAGE_KEY, visitorId);
  }
}

export async function request(method = 'GET', url = '', data = {}, options = {}) {
  const resolvedOptions = captureAuthRequest(resolveOptions(options));
  const opening = resolvedOptions.visitor && ensureGuestVisit();
  if (opening) await opening;
  const payload = {
    method,
    url: BASE_URL + url,
    data,
    header: buildHeaders(resolvedOptions),
    dataType: 'json',
  };
  const timeout = Number(resolvedOptions.timeout) || 0;
  if (timeout > 0) payload.timeout = timeout;

  let response;
  let requestError;
  showLoading(resolvedOptions);
  try {
    response = await uni.request(payload);
    if (resolvedOptions.visitor) persistVisitorId(response);
    if (response.statusCode < 200 || response.statusCode >= 300) {
      requestError = createApiError(response);
    } else if (resolvedOptions.expectedStatus
      && response.statusCode !== resolvedOptions.expectedStatus) {
      requestError = { statusCode: 0, message: '返回状态异常，结果未知，请先核查历史记录' };
    }
  } catch (rawError) {
    requestError = createApiError(rawError);
  } finally {
    hideLoading(resolvedOptions);
  }

  if (requestError) {
    notifyError(requestError, resolvedOptions);
    throw requestError;
  }
  return response.data;
}

export async function upload(file, options = {}) {
  const resolvedOptions = captureAuthRequest(resolveOptions({
    loadingTitle: '上传中……',
    ...options,
  }));
  let response;
  let requestError;
  showLoading(resolvedOptions);
  try {
    response = await uni.uploadFile({
      url: `${BASE_URL}${options.url || '/files'}`,
      filePath: file,
      name: options.name || 'file',
      ...(options.formData ? { formData: options.formData } : {}),
      header: {
        ...stationHeaders(),
        ...visitorHeaders(),
        ...authHeaders(resolvedOptions.auth),
      },
    });
    persistVisitorId(response);
    if (response.statusCode < 200 || response.statusCode >= 300) {
      requestError = createApiError(response);
    }
  } catch (rawError) {
    requestError = createApiError(rawError);
  } finally {
    hideLoading(resolvedOptions);
  }

  if (requestError) {
    notifyError(requestError, resolvedOptions);
    throw requestError;
  }
  return parseUploadResponseData(response.data);
}

export default {
  request,
  upload,
  createApiError,
};
