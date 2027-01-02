const LABELS = Object.freeze({ entry: '词条', recording: '录音', collection: '集盒' });

export function contentFeedbackParams(type, id) {
  if (type === 'kinship') {
    const dialect = typeof id === 'string' ? id.trim() : '';
    if (!dialect || dialect.length > 512 || /[\r\n]/.test(dialect)) return null;
    return { id: '-1', object_type: type, object_id: dialect };
  }
  if (!Object.prototype.hasOwnProperty.call(LABELS, type)) return null;
  const value = String(id ?? '');
  return {
    id: '-1',
    object_type: type,
    object_id: /^[1-9]\d{0,18}$/.test(value) ? value : '',
  };
}

function feedbackHeader(params) {
  const label = LABELS[params.object_type];
  const site = typeof window !== 'undefined' && window.location?.hostname;
  const version = typeof uni !== 'undefined' && uni.getAppBaseInfo?.()?.appVersion;
  const kinship = params.object_type === 'kinship';
  return [
    `站点：${site || '乡声集盒客户端'}`,
    kinship ? `方言：${params.object_id}` : `对象：${label} ${params.object_id || '编号缺失'}`,
    ...(version ? [`客户端版本：${version}`] : []),
  ];
}

export function contentFeedbackDraft(options = {}) {
  if (String(options.id) !== '-1') return null;
  const params = contentFeedbackParams(options.object_type, options.object_id);
  if (!params) return null;
  const label = LABELS[params.object_type];
  const kinship = params.object_type === 'kinship';
  return {
    title: kinship ? '补充当地亲戚称谓' : `${label}链接反馈`,
    content: [
      ...feedbackHeader(params),
      ...(kinship ? ['亲属关系和当地叫法：', '适用地区和资料来源：'] : ['遇到的问题：']),
    ].join('\n'),
  };
}

// One navigation only. Keep the relationship out of links, share data and
// persistent storage. Login interruptions use the existing mail editor flow.
let nextDraft = null;
let sequence = 0;

export function kinshipEditor(params, material, role, path) {
  const base = contentFeedbackDraft(params);
  if (!base || !role?.id || !material?.version || !path) return params;
  const senses = [...new Set((role.terms || [])
    .filter((term) => term.status === 'bound' && Number.isSafeInteger(term.sense_id))
    .map((term) => term.sense_id))];
  const content = [
    ...feedbackHeader(params),
    `资料版本：${material.version}`,
    material.reference_dialect ? `参考自：${material.reference_dialect_code || material.reference_dialect}（非本点实证）` : '',
    `路径（可更正）：我 → ${path}`,
    `角色：${role.label}（${role.id}）`,
    `已有义项（仅供核对）：${senses.join('、') || '未知'}`,
    '当地还有的说法或纸面词形：',
    '适用地区、小片、面称或背称、长幼条件：',
    '读音（不确定可留空）：',
    '资料来源、页码和公开许可（仅填可分享的信息）：',
  ].filter(Boolean).join('\n');
  if (content.length > 1000) return params;
  return {
    ...params, editor: 'mail', title: base.title, content,
  };
}

export function kinshipMailRoute(params, editor) {
  const owner = uni.getStorageSync('id');
  if (!owner || !editor.content) return params;
  sequence += 1;
  const ticket = String(sequence);
  nextDraft = {
    ticket,
    owner,
    dialect: params.object_id,
    expires: Date.now() + 60000,
    title: editor.title,
    content: editor.content,
  };
  return { ...params, ticket };
}

export function takeKinshipDraft(options) {
  const draft = nextDraft;
  if (!draft) return null;
  if (Date.now() >= draft.expires || uni.getStorageSync('id') !== draft.owner) {
    nextDraft = null;
    return null;
  }
  if (options.ticket !== draft.ticket || options.object_type !== 'kinship'
    || String(options.id) !== '-1' || options.object_id !== draft.dialect) return null;
  nextDraft = null;
  return { title: draft.title, content: draft.content };
}
