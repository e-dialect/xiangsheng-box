import rawRequest from '@/utils/rawRequest';
import { afterLogin } from '@/services/login';

export const PHONE_PATTERN = /^1\d{10}$/;

function validationError(message) {
  const error = new Error(message);
  error.statusCode = 400;
  return error;
}

export function normalizePhone(phone) {
  return String(phone || '').replace(/[\s-]+/g, '').trim();
}

export function isValidPhone(phone) {
  return PHONE_PATTERN.test(normalizePhone(phone));
}

export function requestPhoneCode(phone, { bind = false } = {}) {
  const normalized = normalizePhone(phone);
  if (!isValidPhone(normalized)) {
    return Promise.reject(validationError('请输入有效的 11 位手机号'));
  }
  return rawRequest.post('/users/phone-code', {
    phone: normalized,
    ...(bind ? { purpose: 'bind' } : {}),
  }, { auth: bind });
}

export async function loginWithPhone(phone, code) {
  const normalized = normalizePhone(phone);
  if (!isValidPhone(normalized)) {
    throw validationError('请输入有效的 11 位手机号');
  }
  if (!String(code || '').trim()) {
    throw validationError('请输入验证码');
  }
  const response = await rawRequest.post('/login/phone', {
    phone: normalized,
    code: String(code).trim(),
  }, { auth: false });
  if (!response?.ticket || !['choose', 'create'].includes(response.step)) {
    throw validationError('验证已失效，请重新获取验证码');
  }
  return { ticket: response.ticket, step: response.step };
}

export async function verifyXhsPhone(code, detail) {
  const { encryptedData, iv, errMsg } = detail || {};
  if (!code || !encryptedData || !iv || (errMsg && !/:ok$/i.test(errMsg))) {
    throw validationError('未取得手机号授权，请重新选择登录方式');
  }
  const result = await rawRequest.post('/login/xhs/phone', {
    code, encryptedData, iv,
  }, { auth: false });
  if (!isValidPhone(result?.phone) || !result.ticket || !['choose', 'create'].includes(result.step)) {
    throw validationError('请重新授权手机号');
  }
  return { phone: result.phone, ticket: result.ticket, step: result.step };
}

export async function finishPhoneLogin(phone, decision, options = {}, source = 'sms') {
  const url = source === 'xhs' ? '/login/xhs/phone' : '/login/phone';
  const response = await rawRequest.post(url, {
    phone: normalizePhone(phone),
    ...decision,
  }, { auth: false });
  if (!response?.id || !response.token) throw validationError('请重新验证手机号');
  if (options.isCurrent && !options.isCurrent()) return;
  await afterLogin(response, { ...options, isNew: Boolean(response.is_new) });
}
