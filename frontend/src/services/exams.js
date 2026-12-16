import rawRequest from '@/utils/rawRequest';
import { pageUrl, ROUTES } from '@/services/navigation';

export const EXAM_TOKEN_KEY = 'pxm_self_exam_token';
export const EXAM_ANSWERS_KEY = 'pxm_self_exam_answers';
const PUBLIC_OPTIONS = {
  auth: false,
  visitor: false,
  loading: false,
  silent: true,
  redirectOnUnauthorized: false,
};
const RESULT_KEYS = ['score', 'level', 'correct', 'total'];
const CERTIFICATE_ID = /^PLPT(?:[0-9]{10}|[A-F0-9]{20})$/;

function object(value) {
  return value && typeof value === 'object' && !Array.isArray(value) ? value : {};
}

export function publicExamResult(value) {
  const data = object(value);
  const result = RESULT_KEYS.reduce((projected, key) => (
    data[key] !== undefined ? { ...projected, [key]: data[key] } : projected
  ), {});
  if (!Number.isInteger(result.score) || result.score < 0 || result.score > 100
    || !['起步', '基础', '进阶', '熟练'].includes(result.level)
    || !Number.isInteger(result.correct) || result.correct < 0 || result.correct > 20
    || result.total !== 20 || result.score !== result.correct * 5) {
    throw new Error('成绩数据格式无效');
  }
  return result;
}

export function validExamToken(value) {
  return typeof value === 'string' && /^[A-Za-z0-9_-]{32,100}$/.test(value);
}

export function validExamShareId(value) {
  return typeof value === 'string' && /^[A-Za-z0-9_-]{24,64}$/.test(value);
}

export function readExamToken() {
  const token = uni.getStorageSync(EXAM_TOKEN_KEY);
  return validExamToken(token) ? token : '';
}

export function saveExamToken(token) {
  if (!validExamToken(token)) throw new Error('考试凭据格式无效');
  uni.setStorageSync(EXAM_TOKEN_KEY, token);
}

export function clearExamAttempt() {
  uni.removeStorageSync(EXAM_TOKEN_KEY);
  uni.removeStorageSync(EXAM_ANSWERS_KEY);
}

export function readExamAnswers(token) {
  if (!validExamToken(token)) return {};
  const stored = object(uni.getStorageSync(EXAM_ANSWERS_KEY));
  return object(stored[token]);
}

export function saveExamAnswers(token, answers) {
  if (!validExamToken(token)) return;
  uni.setStorageSync(EXAM_ANSWERS_KEY, { [token]: object(answers) });
}

export function validateExamQuestions(questions) {
  if (!Array.isArray(questions) || questions.length !== 20) return false;
  return questions.every((question) => (
    question && (typeof question.id === 'string' || Number.isSafeInteger(question.id))
    && typeof question.question === 'string'
    && Array.isArray(question.options) && question.options.length >= 2
    && question.options.every((option) => typeof option === 'string')
    && (question.audio_url === '' || question.audio_url === undefined
      || /^https:\/\//.test(question.audio_url))
  ));
}

function validateAttempt(payload) {
  const data = object(payload);
  if (!validExamToken(data.token) || !validateExamQuestions(data.questions)) {
    throw new Error('考试卷格式无效，请返回后重新开始');
  }
  return {
    token: data.token,
    expires_at: data.expires_at,
    questions: data.questions.map((question) => ({
      id: question.id,
      question: question.question,
      options: [...question.options],
      audio_url: question.audio_url || '',
    })),
    result: data.result ? publicExamResult(data.result) : null,
    share_id: validExamShareId(data.share_id) ? data.share_id : '',
  };
}

export async function startExam() {
  return validateAttempt(await rawRequest.post('/exams/start/', {}, PUBLIC_OPTIONS));
}

export async function resumeExam(token) {
  if (!validExamToken(token)) throw new Error('本机没有可继续的考试');
  return validateAttempt(await rawRequest.post('/exams/resume/', { token }, PUBLIC_OPTIONS));
}

export async function submitExam(token, answers) {
  if (!validExamToken(token)) throw new Error('考试凭据已失效，请重新开始');
  return publicExamResult(await rawRequest.post('/exams/submit/', { token, answers }, PUBLIC_OPTIONS));
}

export async function setExamSharing(token, enabled) {
  if (!validExamToken(token) || typeof enabled !== 'boolean') throw new Error('分享设置无效');
  const data = object(await rawRequest.post('/exams/share/', { token, enabled }, PUBLIC_OPTIONS));
  if (enabled && !validExamShareId(data.share_id)) throw new Error('成绩分享暂时没有生成，请重试');
  return enabled ? data.share_id : '';
}

export async function loadExamReport(shareId) {
  if (!validExamShareId(shareId)) throw new Error('成绩分享链接无效');
  return publicExamResult(await rawRequest.get(`/exams/reports/${encodeURIComponent(shareId)}/`, null, PUBLIC_OPTIONS));
}

export async function loadExamCertificate(id) {
  const certificateId = String(id || '').trim().toUpperCase();
  if (!CERTIFICATE_ID.test(certificateId)) throw new Error('证书编号无效');
  const data = object(await rawRequest.get(
    `/exams/certificates/${encodeURIComponent(certificateId)}/`,
    null,
    { ...PUBLIC_OPTIONS, auth: true },
  ));
  if (data.status !== 'valid' && data.status !== 'revoked') {
    throw new Error('证书状态格式无效');
  }
  if (data.id && data.id !== certificateId) throw new Error('返回的证书编号不匹配');
  return {
    id: typeof data.id === 'string' ? data.id : certificateId,
    level: data.level,
    status: data.status,
    issued_at: data.issued_at || '',
    name_masked: typeof data.name_masked === 'string' ? data.name_masked : '',
    ...(typeof data.name === 'string' ? { name: data.name } : {}),
    ...(typeof data.place === 'string' ? { place: data.place } : {}),
    ...(Array.isArray(data.scores) ? { scores: data.scores.filter(Number.isFinite) } : {}),
    ...(typeof data.grade === 'string' ? { grade: data.grade } : {}),
    ...(Number.isSafeInteger(data.sequence) ? { sequence: data.sequence } : {}),
  };
}

export function examCertificateVerificationUrl(id, origin, base = '/') {
  if (!CERTIFICATE_ID.test(id || '') || typeof origin !== 'string') return '';
  try {
    const parsed = new URL(origin);
    const loopback = ['localhost', '127.0.0.1', '[::1]'].includes(parsed.hostname);
    if (parsed.origin !== origin || (parsed.protocol !== 'https:' && !(loopback && parsed.protocol === 'http:'))) {
      return '';
    }
    const mount = base === '/' ? '' : base.replace(/\/$/, '');
    if (!/^(?:\/[A-Za-z0-9_-]+)*$/.test(mount)) return '';
    return `${parsed.origin}${mount}${pageUrl(ROUTES.examCertificate, { id })}`;
  } catch (error) {
    return '';
  }
}

export function examReportMessage(shareId) {
  if (!validExamShareId(shareId)) return null;
  return {
    title: '莆仙话自测成绩',
    path: pageUrl(ROUTES.examReport, { id: shareId }),
    query: `id=${encodeURIComponent(shareId)}`,
  };
}

export function legacyExamDestination(path) {
  const pathname = String(path || '').replace(/\?.*$/, '').replace(/\/$/, '') || '/';
  if (/^\/(?:PuxianExam|Quiz)(?:\/.*)?$/i.test(pathname)
    || /^\/pages\/(?:quizzes|exams)(?:\/.*)?$/i.test(pathname)) {
    return { route: ROUTES.exams, params: { legacy: '1' } };
  }
  const certificate = /^\/(?:pages\/)?users\/certificate\/(PLPT(?:[0-9]{10}|[A-F0-9]{20}))\/?$/i.exec(pathname);
  if (certificate) {
    return {
      route: ROUTES.examCertificate,
      params: { id: certificate[1].toUpperCase(), legacy: '1' },
    };
  }
  return null;
}
