import { ROUTES as REGISTERED_ROUTES } from '@/routers/pages';
import { membershipSession } from '@/services/circleMembership';

const REVISION_STATUSES = Object.freeze([
  'rejected',
  'disputed',
  'draft',
  'needs_revision',
  'returned',
]);

const APPROVED_STATUSES = Object.freeze([
  'published',
  'reviewed',
  'accepted',
  'approved',
  'redirected',
]);

const ENTRY_FAMILY_TYPES = Object.freeze([
  'entry',
  'sense',
  'writing',
  'pronunciation',
]);

const COLLAPSED_LINE_LIMIT = 2;
const LINE_VISUAL_UNITS = 34;

function positiveId(value) {
  if (value === null || value === undefined || typeof value === 'boolean') return null;
  const text = String(value).trim();
  return /^[1-9]\d{0,18}$/.test(text) ? value : null;
}

function decodeQueryComponent(part) {
  const plusNormalized = String(part || '').replace(/\+/g, ' ');
  try {
    return decodeURIComponent(plusNormalized);
  } catch {
    return plusNormalized;
  }
}

function parseQueryString(rawQuery) {
  const parsed = Object.create(null);
  String(rawQuery || '')
    .replace(/^\?/, '')
    .split('&')
    .forEach((segment) => {
      if (!segment) return;
      const eqIndex = segment.indexOf('=');
      const rawKey = eqIndex < 0 ? segment : segment.slice(0, eqIndex);
      const rawValue = eqIndex < 0 ? '' : segment.slice(eqIndex + 1);
      const key = decodeQueryComponent(rawKey);
      if (!key || key === '__proto__' || key === 'constructor' || key === 'prototype') return;
      const value = decodeQueryComponent(rawValue);
      if (value !== '') parsed[key] = value;
    });
  return { ...parsed };
}

function parseAllowlistedUrl(rawUrl, routes = REGISTERED_ROUTES) {
  if (typeof rawUrl !== 'string') return null;
  const trimmed = rawUrl.trim();
  if (!trimmed.startsWith('/') || trimmed.startsWith('//')) return null;
  const hashFree = trimmed.split('#', 1)[0];
  const queryIndex = hashFree.indexOf('?');
  const pathname = queryIndex < 0 ? hashFree : hashFree.slice(0, queryIndex);
  const allowedPaths = Object.values(routes || {}).filter(Boolean);
  if (!allowedPaths.includes(pathname)) return null;
  const params = queryIndex >= 0 ? parseQueryString(hashFree.slice(queryIndex + 1)) : {};
  return { path: pathname, params };
}

export function resolveNotificationTarget(target, routes = REGISTERED_ROUTES) {
  if (!target || typeof target !== 'object') return null;
  const parsedUrl = parseAllowlistedUrl(target.url, routes);
  const type = String(target.type || '').trim();
  if (type === 'curator_application' && routes?.curatorApplication) {
    const params = parsedUrl?.path === routes.curatorApplication
      ? { ...parsedUrl.params }
      : {};
    return { path: routes.curatorApplication, params };
  }
  const id = positiveId(target.id);
  const idRoutes = {
    entry: routes?.entryDetail,
    recording: routes?.recordingDetail,
    user: routes?.userDetail,
    article: routes?.articleDetail,
    collection: routes?.collectionDetail,
    concept: routes?.conceptDetail,
    circle: routes?.circleDetail,
    curation_action: routes?.curationActionDetail,
  };
  const mappedPath = idRoutes[type];
  if (mappedPath && id !== null) {
    const params = parsedUrl?.path === mappedPath ? { ...parsedUrl.params } : {};
    params.id = id;
    const commentId = positiveId(target.comment_id);
    if (commentId !== null && (type === 'entry' || type === 'recording')) {
      const parentId = positiveId(target.parent_comment_id);
      params.comment = commentId;
      params.root = parentId !== null ? parentId : commentId;
    }
    return { path: mappedPath, params };
  }
  return parsedUrl;
}

export function extractNotificationReview(item) {
  const raw = item?.review && typeof item.review === 'object' ? item.review : null;
  const status = String(raw?.status || item?.status || '').trim();
  const reason = String(raw?.reason || item?.reason || '').trim();
  const actionType = String(raw?.action_type || item?.action_type || '').trim();
  const isReview = item?.verb === 'curation.review' || Boolean(status || reason);
  return {
    isReview,
    status,
    reason,
    actionType,
  };
}

export function reviewStatusMeta(item) {
  const { isReview, status } = extractNotificationReview(item);
  if (!isReview) return null;
  const targetType = String(item?.target?.type || '').trim();
  if (status === 'published') return { label: '已公开', tone: 'positive' };
  if (status === 'reviewed') return { label: '已整理', tone: 'positive' };
  if (status === 'accepted' || status === 'approved') {
    return {
      label: targetType === 'recording_link' ? '已建立关联' : '已采用',
      tone: 'positive',
    };
  }
  if (status === 'redirected') return { label: '已并入词条', tone: 'neutral' };
  if (status === 'disputed') return { label: '有不同说法', tone: 'caution' };
  if (status === 'draft' || status === 'needs_revision' || status === 'returned') {
    return { label: '待修改', tone: 'caution' };
  }
  if (status === 'rejected') return { label: '已退回', tone: 'danger' };
  return { label: '审核反馈', tone: 'neutral' };
}

export function reviewReasonLabel(item) {
  const { status } = extractNotificationReview(item);
  if (status === 'rejected' || status === 'needs_revision' || status === 'returned') {
    return '退回原因';
  }
  if (status === 'disputed') return '整理说明';
  return '审核说明';
}

export function notificationSummaryContent(item) {
  const content = String(item?.content || '').trim();
  if (!content) return '';
  const { reason } = extractNotificationReview(item);
  if (!reason) return content;
  if (content === reason) return '';
  if (content.endsWith(reason)) {
    return content
      .slice(0, content.length - reason.length)
      .replace(/[：:\s—-]+$/u, '')
      .trim();
  }
  return content;
}

export function notificationActionCopy(item, box = 'inbox', hasTarget = false) {
  if (box === 'sent' || !hasTarget) return '阅读消息';
  const { isReview, status } = extractNotificationReview(item);
  if (!isReview) return '查看相关内容';
  if (REVISION_STATUSES.includes(status)) return '去修改重提';
  const targetType = String(item?.target?.type || '').trim();
  const resolved = resolveNotificationTarget(item?.target);
  const isRecording = targetType === 'recording'
    || resolved?.path === REGISTERED_ROUTES.recordingDetail;
  const isEntry = ENTRY_FAMILY_TYPES.includes(targetType)
    || resolved?.path === REGISTERED_ROUTES.entryDetail;
  if (APPROVED_STATUSES.includes(status)) {
    if (isRecording) return '查看已发布录音';
    if (isEntry) return '查看词条';
    return '查看审核结果';
  }
  if (isRecording) return '查看录音详情';
  if (isEntry) return '查看词条';
  return '查看审核结果';
}

export function reviewTargetDescription(item) {
  const { isReview, status } = extractNotificationReview(item);
  if (!isReview) return '';
  if (REVISION_STATUSES.includes(status)) {
    return '可根据审核说明补充修改后重新提交。';
  }
  const targetType = String(item?.target?.type || '').trim();
  if (APPROVED_STATUSES.includes(status)) {
    if (targetType === 'recording') return '这段录音已公开，可前往试听或查看详情。';
    if (ENTRY_FAMILY_TYPES.includes(targetType)) return '词条已完成整理，可前往查看最新词条内容。';
  }
  return '可前往查看本次整理审核对应的资料。';
}

export function exceedsCollapsedLines(text) {
  const normalized = String(text || '').trim();
  if (!normalized) return false;
  const segments = normalized.split(/\r?\n/u);
  let lines = 0;
  for (let i = 0; i < segments.length; i += 1) {
    const segment = segments[i];
    let units = 0;
    for (let j = 0; j < segment.length; j += 1) {
      units += segment.charCodeAt(j) > 127 ? 2 : 1;
    }
    lines += Math.max(1, Math.ceil(units / LINE_VISUAL_UNITS));
    if (lines > COLLAPSED_LINE_LIMIT) return true;
  }
  return lines > COLLAPSED_LINE_LIMIT;
}

export function canExpandNotification(item) {
  return exceedsCollapsedLines(notificationSummaryContent(item))
    || exceedsCollapsedLines(extractNotificationReview(item).reason);
}

export function opensMail(item, box) {
  const target = item?.target;
  if (box === 'sent') return true;
  if (target?.comment_id && ['entry', 'recording'].includes(target.type)) return false;
  return !resolveNotificationTarget(target);
}

export function matchesMailbox(item, { owner, box }) {
  if (!owner || !opensMail(item, box)) return false;
  if (box === 'sent') {
    return String(item.from?.id) === owner && String(item.to?.id) !== owner
      && (!item.verb || item.verb === 'system.message');
  }
  return String(item.to?.id) === owner;
}

// One-use, short-lived handoff. No message previews, recipients or filter
// parameters travel in the URL. Only the detail route fetches the opened ID.
let pending;
let timer;

export function carryMailSequence(id, sequence) {
  clearTimeout(timer);
  pending = { id: Number(id), sequence };
  timer = setTimeout(() => { pending = null; }, 5000);
}

export function takeMailSequence(id) {
  const last = pending;
  clearTimeout(timer);
  pending = null;
  return last?.id === id ? last.sequence : null;
}

export function startMailSequence(id, rows, owner, box, filter, verbs) {
  const scope = { owner, box };
  const ids = rows.filter((item) => matchesMailbox(item, scope)
    && (box === 'sent' || ((filter !== 'unread' || item.unread)
      && (!verbs || verbs.includes(item.verb)))))
    .map((item) => Number(item.id)).filter((value) => Number.isSafeInteger(value) && value > 0);
  carryMailSequence(id, {
    ...scope,
    session: membershipSession(),
    unread: box === 'inbox' && filter === 'unread',
    ids: [...new Set(ids)],
  });
}
