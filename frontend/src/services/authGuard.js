import { goLogin } from '@/services/navigation';
import { publicTrail, livePages } from '@/services/authOrigin';
import { isH5Runtime } from '@/services/platform';
import { notify } from '@/services/feedback';

export const PROTECTED_ACTIONS = {
  suggest_entry: '提交词条修订建议',
  interact_entry: '参与词条讨论',
  interact_recording: '回应乡音',
  manage_collection: '收纳乡音',
  record_recording: '录制乡音',
  attest_usage: '确认本地使用',
  follow: '关注',
  circle_join: '加入方言圈',
  dm: '私信',
  content_feedback: '反馈内容链接',
  open_mine: '查看我的',
  bookmark_entry: '收藏词条',
  wechat_bind: '绑定已有账号',
  resume_page: '继续浏览',
};

const STORAGE_KEY = 'auth_intercept_intent';
const INTENT_VERSION = 1;
const MAX_AGE_MS = 24 * 60 * 60 * 1000;

const RESUMED = 'auth_resumed_task';
const editors = new Map();

function tabStorage() {
  try {
    return isH5Runtime() && typeof window !== 'undefined' ? window.sessionStorage : null;
  } catch {
    return null;
  }
}

function read(key) {
  const tab = tabStorage();
  if (!tab) return uni.getStorageSync(key);
  const current = tab.getItem(key);
  if (current || key !== STORAGE_KEY) return current;
  // Older clients kept one public destination in shared storage.
  const legacy = uni.getStorageSync(key);
  if (legacy) {
    tab.setItem(key, legacy);
    uni.removeStorageSync(key);
  }
  return legacy;
}

function write(key, value) {
  const data = JSON.stringify(value);
  const tab = tabStorage();
  if (tab) tab.setItem(key, data);
  else uni.setStorageSync(key, data);
}

function remove(key) {
  tabStorage()?.removeItem(key);
  uni.removeStorageSync(key);
}

export function isProtectedAction(action) {
  return Object.prototype.hasOwnProperty.call(PROTECTED_ACTIONS, action);
}

export function actionLabel(action) {
  return PROTECTED_ACTIONS[action] || action || '';
}

export function isLoggedIn() {
  return Boolean(uni.getStorageSync('token'));
}

export function registerAuthEditor(provider) {
  const pages = livePages();
  const page = pages[pages.length - 1];
  editors.set(provider, page);
  return () => editors.delete(provider);
}

export function currentEditorIntent() {
  const pages = livePages();
  const page = pages[pages.length - 1];
  let intent = null;
  Array.from(editors.entries()).reverse().some(([provider, ownerPage]) => {
    if (ownerPage !== page) return false;
    const candidate = provider();
    if (!candidate || !isProtectedAction(candidate.action)) return false;
    intent = candidate;
    return true;
  });
  return intent;
}

export function stageResumedTask(intent, userId) {
  if (!userId || !intent) return;
  write(RESUMED, { ...intent, ownerId: String(userId) });
}

export function peekResumedTask() {
  const raw = read(RESUMED);
  if (!raw) return null;
  try {
    const task = JSON.parse(raw);
    if (Date.now() - task.createdAt <= MAX_AGE_MS && isLoggedIn()
      && task.ownerId === String(uni.getStorageSync('id'))) return task;
  } catch { /* Ignore unrecognised local data. */ }
  return null;
}

export function clearResumedTask() {
  remove(RESUMED);
}

function draftKey(userId) {
  return `auth_editor:${userId}`;
}

function retainedEditors(userId) {
  try {
    const saved = JSON.parse(read(draftKey(userId)) || '[]');
    return saved.filter((draft) => draft.ownerId === String(userId)
      && Date.now() - draft.createdAt <= MAX_AGE_MS);
  } catch {
    return [];
  }
}

export function takeResumedEditor(action, matchContext = {}) {
  const id = uni.getStorageSync('id');
  if (!id || !isLoggedIn()) return null;
  const task = peekResumedTask();
  const matches = (draft) => draft?.action === action && Object.entries(matchContext).every(
    ([key, value]) => String(draft.context[key] ?? '') === String(value ?? ''),
  );
  if (matches(task)) {
    clearResumedTask();
    return task.context;
  }
  const drafts = retainedEditors(id);
  const index = drafts.findIndex(matches);
  if (index < 0) return null;
  const [draft] = drafts.splice(index, 1);
  if (drafts.length) write(draftKey(id), drafts);
  else remove(draftKey(id));
  return draft.context;
}

export function keepCancelledEditor(intent) {
  if (!intent?.ownerId || !intent.context) return;
  if (!intent.context.editor && !['dm', 'content_feedback'].includes(intent.action)) return;
  const fields = ['entryId', 'recordingId', 'userId', 'object_type', 'object_id', 'parentId', 'replyToId'];
  const drafts = retainedEditors(intent.ownerId).filter((draft) => draft.action !== intent.action
    || fields.some((key) => String(draft.context[key] ?? '') !== String(intent.context[key] ?? '')));
  drafts.unshift({ ...intent, ownerId: String(intent.ownerId) });
  write(draftKey(intent.ownerId), drafts);
}

export function saveInterceptIntent(intent) {
  const payload = {
    version: INTENT_VERSION,
    action: intent.action,
    context: intent.context || {},
    createdAt: intent.createdAt || Date.now(),
    voluntary: Boolean(intent.voluntary),
    trail: intent.trail || publicTrail(),
    ownerId: intent.ownerId || null,
  };
  write(STORAGE_KEY, payload);
  return payload;
}

export function peekInterceptIntent() {
  const raw = read(STORAGE_KEY);
  if (!raw) return null;
  try {
    const intent = JSON.parse(raw);
    if (
      intent.version !== INTENT_VERSION
      || !isProtectedAction(intent.action)
      || !intent.createdAt
      || Date.now() - intent.createdAt > MAX_AGE_MS
      || !intent.context
      || typeof intent.context !== 'object'
      || Array.isArray(intent.context)
    ) {
      remove(STORAGE_KEY);
      return null;
    }
    return intent;
  } catch (error) {
    remove(STORAGE_KEY);
    return null;
  }
}

export function clearInterceptIntent() {
  remove(STORAGE_KEY);
}

export function requireAuth(action, context = {}) {
  if (!isProtectedAction(action)) return true;
  if (isLoggedIn()) return true;
  saveInterceptIntent({ action, context });
  notify({ title: '请先登录' });
  goLogin();
  return false;
}

export default {
  PROTECTED_ACTIONS,
  actionLabel,
  clearInterceptIntent,
  isLoggedIn,
  isProtectedAction,
  peekInterceptIntent,
  requireAuth,
  saveInterceptIntent,
};
