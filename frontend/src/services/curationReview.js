import { watch } from 'vue';
import { readAppSession } from '@/services/session';
import request from '@/utils/request';
import { buildDialectTree, findDialectPath, dialectBreadcrumb } from '@/utils/dialectTree';

const OPTIONS = Object.freeze({ loading: false });

// Only the authenticated owner's response exposes is_staff. Keep no profile cache.
export async function getReviewStaff() {
  const id = Number(uni.getStorageSync('id'));
  if (!uni.getStorageSync('token') || !Number.isSafeInteger(id) || id <= 0) return false;
  const response = await request.get(`/users/${id}`, {}, true, OPTIONS);
  return Number(response?.user?.id) === id && response.user.is_staff === true;
}

export function listEntryEvidence(id, page = 1) {
  return request.get('/evidence-records/', { entry_id: id, page, page_size: 20 }, true, OPTIONS);
}

export function getEvidence(id) {
  return request.get(`/evidence-records/${id}/`, {}, true, OPTIONS);
}

export function listEntryActions(id, page = 1) {
  return request.get('/curation/actions/', {
    entry_id: id, page, page_size: 20,
  }, true, OPTIONS);
}

export function getAction(id) {
  return request.get(`/curation/actions/${id}/`, {}, true, OPTIONS);
}

export function submitNarrowScope(payload) {
  return request.post('/curation/actions/', payload, true, { ...OPTIONS, expectedStatus: 201 });
}

export function strictDescendants(dialects, ancestorId) {
  if (!ancestorId) return [];
  const tree = buildDialectTree(dialects);
  return dialects.filter((dialect) => findDialectPath(tree, dialect.id)
    .slice(0, -1).some((parent) => String(parent.id) === String(ancestorId)));
}

export function canNarrow(summary, dialect, dialects) {
  if (!dialect?.id || !summary) return false;
  if (summary.is_staff === true) return true;
  const ancestors = findDialectPath(buildDialectTree(dialects), dialect.id);
  return (summary.grants || []).some((grant) => (
    grant.is_active === true && grant.role === 'regional_curator'
    && ancestors.some((node) => String(node.id) === String(grant.dialect?.id))
  ));
}

export function narrowPayload(entryId, dialectId, evidenceIds, reason) {
  return {
    action_type: 'narrow_scope',
    target_type: 'entry',
    target_id: Number(entryId),
    reason: String(reason || '').trim(),
    evidence_ids: evidenceIds.map(Number),
    changes: { dialect_id: Number(dialectId) },
  };
}

export function reviewError(error) {
  return ({
    401: '登录已失效，请重新登录后再试',
    403: '当前账号不允许执行此操作',
    404: '记录不存在或你无权读取',
  })[error?.statusCode] || error?.message || '加载失败，请重试';
}

export function senseListError(values) {
  if (!Array.isArray(values) || values.length < 2 || values.length > 20) {
    return '请保留 2 至 20 个义项';
  }
  const clean = values.map((item) => (typeof item === 'string' ? item.trim() : ''));
  if (clean.some((value) => !value)) return '请补全空白义项';
  if (clean.some((value) => [...value].length > 2000)) return '每个义项最多 2000 字';
  return new Set(clean).size === clean.length ? '' : '请合并重复义项';
}

export function hasReviewDetails(task) {
  return ['entry', 'sense', 'pronunciation', 'legacy_candidate'].includes(task.kind);
}

export function decisionOptions(task) {
  const actions = Array.isArray(task.actions) ? task.actions : [];
  if (task.kind !== 'legacy_candidate' && task.target_type !== 'legacy_candidate') {
    if (!hasReviewDetails(task)) return actions;
    const card = task.review;
    const present = (value) => typeof value === 'string' && value.trim();
    if (task.kind !== task.target_type || !Number.isSafeInteger(card?.entry_id)
      || card.entry_id < 1 || !present(card.writing) || !present(card.gloss)
      || !['draft', 'disputed'].includes(card.status)) return [];
    if (task.kind === 'pronunciation'
      && ![card.plan, card.original, card.ipa].some(present)) return [];
    return actions;
  }
  // Older responses carry just a source key. Never infer a proposal or
  // the authority to edit it from the presence of accepted/rejected.
  const plan = task.suggestion;
  if (task.kind !== task.target_type || plan?.reviewable !== true
    || !Number.isSafeInteger(plan.entry_id) || plan.entry_id <= 0
    || ![plan.version, plan.writing, plan.original_gloss, plan.reason, plan.impact]
      .every((value) => typeof value === 'string' && value.trim())
    || senseListError(plan.proposed_senses)) return [];
  return [
    ...(actions.includes('accepted') ? ['accepted', 'revised'] : []),
    ...(actions.includes('rejected') ? ['rejected'] : []),
  ];
}

export function actionLabel(type) {
  return ({
    narrow_scope: '缩小地区范围',
    review: '审核',
    resolve_legacy: '处理词条整理建议',
    split_entry: '拆分',
    merge_entries: '合并',
    link_concept: '关联概念',
    preserve_competing: '保留竞争解释',
  })[type] || '整理操作';
}

export function authorityLines(snapshot) {
  if (!snapshot || snapshot.status !== 'captured') return ['旧记录未保存当时授权'];
  const role = ({ regional_curator: '地区整理员', lexical_curator: '词条整理员', staff: '站点审核员' })[snapshot.role] || '角色未提供';
  let scope = dialectBreadcrumb(snapshot.dialect);
  if (snapshot.mode === 'staff') scope = '站点审核权限';
  else if (snapshot.mode === 'grant' && snapshot.role === 'lexical_curator') scope = '词条整理授权（不限定地区）';
  return [role, scope,
    snapshot.valid_from ? `有效期：${snapshot.valid_from} 至 ${snapshot.valid_until || '未提供'}` : '',
    snapshot.captured_at ? `快照时间：${snapshot.captured_at}` : ''].filter(Boolean);
}

export function evidenceSummary(source) {
  return [
    ['原文', source.original_text],
    ['原写法', source.original_writing],
    ['原读音', source.original_pronunciation],
    ['原大意', source.original_gloss],
    ['出处', source.citation],
  ].filter(([, value]) => value).map(([label, value]) => `${label}：${value}`).join('；')
    || '内容与出处均未提供';
}

// No shared evidence/history cache. Invalidate pending work on hide/unload and
// compare the authenticated session before committing any asynchronous result.
const sessionListeners = new WeakMap();

export const reviewIdentity = {
  data() { return { reviewEpoch: 0 }; },
  mounted() {
    let token = uni.getStorageSync('token');
    let id = uni.getStorageSync('id');
    const check = () => {
      const nextToken = uni.getStorageSync('token');
      const nextId = uni.getStorageSync('id');
      if (token === nextToken && id === nextId) return;
      const renewed = Boolean(token && nextToken && id && String(id) === String(nextId));
      token = nextToken; id = nextId;
      this.clearReview();
      this.sessionChanged(renewed);
    };
    // The app's startup renewal updates this tab without a storage event.
    // Discard old decisions and recheck access instead of reusing the old queue.
    const unwatch = watch(readAppSession, check);
    // #ifdef H5
    window.addEventListener('storage', check);
    window.addEventListener('focus', check);
    document.addEventListener('visibilitychange', check);
    // #endif
    sessionListeners.set(this, () => {
      unwatch();
      // #ifdef H5
      window.removeEventListener('storage', check);
      window.removeEventListener('focus', check);
      document.removeEventListener('visibilitychange', check);
      // #endif
    });
  },
  beforeUnmount() { sessionListeners.get(this)?.(); sessionListeners.delete(this); },
  onUnload() { this.clearReview(); },
  methods: {
    clearReview() {
      this.reviewEpoch += 1;
      this.resetReview();
    },
    reviewGuard() {
      const epoch = this.reviewEpoch;
      const token = uni.getStorageSync('token');
      const id = uni.getStorageSync('id');
      return () => epoch === this.reviewEpoch && token === uni.getStorageSync('token')
        && id === uni.getStorageSync('id');
    },
  },
};

// Full-page evidence views drop their state on navigation. The workbench
// retains an unfinished form on return within the same authenticated session.
export const reviewSession = {
  ...reviewIdentity,
  onHide() { this.clearReview(); },
};
