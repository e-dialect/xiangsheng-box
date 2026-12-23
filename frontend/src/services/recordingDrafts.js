import {
  persistDraftAudio, restoreDraftAudio, removeDraftAudio, isDraftAudioAvailable,
} from './recordingDraftAudio';
import { draftOwner, endGuestDraftSession } from './guestDraftSession';

export { draftOwner, endGuestDraftSession };

export const RECORDING_DRAFT_SCHEMA_VERSION = 2;
export const MAX_RECORDING_DRAFTS = 20;
export const RECORDING_DRAFT_LIMIT_ERROR = 'recording-draft-limit';

const STORAGE_PREFIX = 'recording_drafts:v2:';
const LEGACY_PREFIX = 'can_drafts:';
const LEGACY_UNSCOPED_KEY = 'can_drafts';

const key = (owner) => `${STORAGE_PREFIX}${owner}`;
const interruptedSaves = new Map();

export function createRecordingDraftId() {
  return `draft_${Date.now()}_${Math.random().toString(36).slice(2)}`;
}

function draftLimitError() {
  const error = new Error(`草稿箱已满（最多 ${MAX_RECORDING_DRAFTS} 条），请先到草稿箱删除不需要的草稿`);
  error.code = RECORDING_DRAFT_LIMIT_ERROR;
  error.limit = MAX_RECORDING_DRAFTS;
  return error;
}

function isRecord(value) {
  return value && typeof value === 'object' && !Array.isArray(value);
}

function parseItems(owner, { strict = false } = {}) {
  if (owner.startsWith('guest:') && draftOwner() !== owner) {
    if (strict) throw new Error('游客会话已结束');
    return [];
  }
  try {
    const items = JSON.parse(uni.getStorageSync(key(owner)) || '[]');
    if (!Array.isArray(items)) throw new Error('草稿列表格式异常');
    if (strict && items.some((item) => !isRecord(item) || item.owner !== owner)) {
      throw new Error('草稿归属异常');
    }
    return items
      .filter((item) => item && typeof item === 'object' && item.owner === owner)
      .map((item) => ({
        ...item,
        schemaVersion: item.schemaVersion || RECORDING_DRAFT_SCHEMA_VERSION,
        formatVersion: item.formatVersion || item.schemaVersion || RECORDING_DRAFT_SCHEMA_VERSION,
        form: item.form && typeof item.form === 'object' ? { ...item.form } : {},
        recordingType: item.recordingType || item.form?.recording_type || 'word',
      }));
  } catch (error) {
    if (strict) throw new Error('暂时读不到草稿，请保留本页并重试');
    return [];
  }
}

export function listRecordingDrafts(owner = draftOwner()) {
  return parseItems(owner);
}

function sameAudio(left, right) {
  if (!left || !right) return false;
  return left.mediaId === right.mediaId
    && left.storage === right.storage
    && left.path === right.path;
}

export async function saveRecordingDraft({
  id,
  form = {},
  audio,
  entryId,
  recordingType,
}, owner = draftOwner()) {
  const draftId = id || createRecordingDraftId();
  const current = parseItems(owner, { strict: true });
  const old = current.find((item) => item.id === draftId);
  if (!old && current.length >= MAX_RECORDING_DRAFTS) throw draftLimitError();
  const revision = createRecordingDraftId();
  // Only the existing draft can safely keep its key. An unindexed Blob
  // may already be queued for deletion by another tab.
  const copyAudio = audio?.persisted && audio.storage === 'indexeddb' && audio.mediaId
    && (old?.audio?.storage !== 'indexeddb' || old.audio.mediaId !== audio.mediaId);
  let storedAudio = null;
  let audioError = false;
  try {
    const mediaId = `${owner}:${draftId}:${revision}:${Date.now()}`;
    storedAudio = await persistDraftAudio(audio, mediaId, Boolean(copyAudio));
  } catch (error) {
    if (error.persistedAudio) throw error;
    if (copyAudio && !old?.audio) throw new Error('音频保存失败，请保留本页重试');
    if (old?.audio) throw new Error('音频保存失败，原草稿已保留，请保留本页重试');
    audioError = true;
  }

  const item = {
    id: draftId,
    revision,
    ...(old?.legacySource ? { legacySource: old.legacySource } : {}),
    owner,
    schemaVersion: RECORDING_DRAFT_SCHEMA_VERSION,
    formatVersion: RECORDING_DRAFT_SCHEMA_VERSION,
    form: { ...form },
    recordingType: recordingType || form.recording_type || 'word',
    entryId: entryId || null,
    audio: storedAudio,
    audioError,
    audioInvalid: Boolean(audio?.invalid),
    createdAt: old?.createdAt || old?.updatedAt || Date.now(),
    updatedAt: Date.now(),
  };

  // Re-read after async audio persistence so another draft's save is not overwritten.
  try {
    const latest = parseItems(owner, { strict: true });
    const saved = latest.find((draft) => draft.id === draftId);
    if (JSON.stringify(old) !== JSON.stringify(saved)) throw new Error('草稿已在别处修改，请重新打开');
    const existing = latest.filter((draft) => draft.id !== draftId);
    if (existing.length >= MAX_RECORDING_DRAFTS) throw draftLimitError();
    try {
      uni.setStorageSync(key(owner), JSON.stringify([item, ...existing]));
    } catch (error) {
      throw new Error('草稿空间不足，请保留本页并重试');
    }
  } catch (error) {
    // saveFile moves the temporary file. Keep its new path available for retry.
    if (storedAudio?.storage === 'saved-file') error.persistedAudio = storedAudio;
    else if (!sameAudio(storedAudio, old?.audio)) await removeDraftAudio(storedAudio);
    throw error;
  }
  if (old?.audio && !sameAudio(old.audio, storedAudio)) await removeDraftAudio(old.audio);
  return item;
}

// The old account can finish a save while its login page is already open.
// A quick sign-in must wait for that exact draft before trying to reopen it.
export function saveInterruptedRecordingDraft(snapshot, owner, previousSave) {
  const storageKey = `${owner}:${snapshot.id}`;
  const save = Promise.resolve(previousSave).catch(() => null).then((previous) => {
    let { audio } = snapshot;
    if (snapshot.audio.path && previous?.sourceAudioPath === snapshot.audio.path) {
      const saved = listRecordingDrafts(owner).find((draft) => draft.id === snapshot.id);
      if (saved?.audio) {
        audio = { ...saved.audio, path: saved.audio.path || snapshot.audio.path };
      }
    }
    return saveRecordingDraft({ ...snapshot, audio }, owner);
  });
  interruptedSaves.set(storageKey, save);
  save.finally(() => {
    if (interruptedSaves.get(storageKey) === save) interruptedSaves.delete(storageKey);
  }).catch(() => {});
  return save;
}

export async function restoreRecordingDraft(id, owner = draftOwner()) {
  await interruptedSaves.get(`${owner}:${id}`);
  const item = listRecordingDrafts(owner).find((draft) => draft.id === id);
  if (!item) throw new Error('草稿不存在或属于其他账号');
  const audio = await restoreDraftAudio(item.audio);
  return {
    ...item,
    audio,
    audioInvalid: audio ? Boolean(audio.invalid) : Boolean(item.audioInvalid),
  };
}

export async function deleteRecordingDraft(id, owner = draftOwner(), revision = '') {
  const items = parseItems(owner, { strict: true });
  const item = items.find((draft) => draft.id === id);
  if (revision && item?.revision !== revision) return false;
  uni.setStorageSync(key(owner), JSON.stringify(items.filter((draft) => draft.id !== id)));
  await removeDraftAudio(item?.audio);
  return true;
}

export async function listRecordingDraftsWithAudioStatus(owner = draftOwner()) {
  return Promise.all(parseItems(owner, { strict: true }).map(async (item) => {
    if (!item.audio) return item;
    const available = await isDraftAudioAvailable(item.audio);
    return {
      ...item,
      audio: { ...item.audio, available, invalid: !available || item.audio.invalid },
    };
  }));
}

/** Remove broken audio references while deliberately retaining the text draft. */
export async function clearInvalidRecordingDraftAudio(owner = draftOwner()) {
  const items = parseItems(owner, { strict: true });
  const availability = await Promise.all(items.map((item) => (
    item.audio ? isDraftAudioAvailable(item.audio) : true
  )));
  const invalid = items.filter((item, index) => item.audio && !availability[index]);
  if (!invalid.length) return 0;

  // Availability checks yield to other pages/tabs saving or deleting drafts.
  // Apply their results only to the same audio in the latest stored draft list.
  const invalidAudio = new Map(invalid.map((item) => [item.id, item.audio]));
  const cleared = [];
  const updatedAt = Date.now();
  const next = parseItems(owner, { strict: true }).map((item) => {
    if (!sameAudio(item.audio, invalidAudio.get(item.id))) return item;
    cleared.push(item.audio);
    return {
      ...item,
      audio: null,
      audioError: false,
      audioInvalid: true,
      updatedAt,
    };
  });
  if (!cleared.length) return 0;
  uni.setStorageSync(key(owner), JSON.stringify(next));
  await Promise.all(cleared.map((audio) => removeDraftAudio(audio)));
  return cleared.length;
}

function storageKeys() {
  try {
    return uni.getStorageInfoSync()?.keys || [];
  } catch (error) {
    return [];
  }
}

function parseLegacy(raw) {
  try {
    const items = JSON.parse(raw || '[]');
    return Array.isArray(items) ? items.filter((item) => item && typeof item === 'object') : [];
  } catch (error) {
    return [];
  }
}

function legacyKeys() {
  return new Set([
    LEGACY_UNSCOPED_KEY,
    ...storageKeys().filter((storageKey) => storageKey.startsWith(LEGACY_PREFIX)),
  ]);
}

/**
 * Return old Can drafts without importing them. The caller can explain these
 * records to the user when their fields cannot be mapped to Recording V2.
 */
export function listLegacyRecordingDrafts() {
  const owner = draftOwner();
  return [...legacyKeys()].filter((legacyKey) => (
    legacyKey === LEGACY_UNSCOPED_KEY || legacyKey === `${LEGACY_PREFIX}${owner}`
  )).flatMap((legacyKey) => (
    parseLegacy(uni.getStorageSync(legacyKey)).map((draft) => ({
      ...draft,
      legacyKey,
      legacyOwner: legacyKey.startsWith(LEGACY_PREFIX)
        ? legacyKey.slice(LEGACY_PREFIX.length)
        : null,
    }))
  ));
}

function hasOnlyKeys(value, keys) {
  return isRecord(value) && Object.keys(value).every((field) => keys.includes(field));
}

function emptyLegacyValue(value) {
  return value === undefined || value === null || value === '' || value === 0;
}

// Reject conflicting aliases rather than silently choosing one user's text/region.
function legacyAlias(values, valid, normalize = (value) => value) {
  const present = values.filter((value) => !emptyLegacyValue(value));
  if (!present.length || !present.every(valid)) return null;
  const normalized = present.map(normalize);
  return normalized.every((value) => value === normalized[0]) ? normalized[0] : null;
}

function isPositiveId(value) {
  return ['string', 'number'].includes(typeof value)
    && /^(?:[1-9][0-9]*)$/.test(String(value)) && Number.isSafeInteger(Number(value));
}

function mapLegacyDraft(draft, owner) {
  if (!hasOnlyKeys(draft, [
    'id', 'ownerScope', 'owner', 'mode', 'targetFlavor', 'dialectName', 'form', 'label',
    'audio', 'reason', 'createdAt', 'updatedAt', 'entryId', 'recordingType',
  ]) || typeof draft.id !== 'string' || !draft.id
    || (draft.ownerScope && draft.ownerScope !== owner)
    || (draft.owner && draft.owner !== owner)
    || (draft.mode && draft.mode !== 'free')
    || (draft.targetFlavor && (!hasOnlyKeys(draft.targetFlavor, ['id', 'name'])
      || Object.values(draft.targetFlavor).some((value) => !emptyLegacyValue(value))))) return null;

  const { form } = draft;
  const label = draft.label || {};
  if (!hasOnlyKeys(form, [
    'concept_text', 'submitted_dialect_id', 'dialect', 'audio_url', 'source_note',
    'duration_ms', 'county', 'town', 'original_gloss', 'usage_dialect_id',
    'original_writing', 'original_pronunciation', 'citation', 'rights_statement', 'recording_type',
  ]) || !hasOnlyKeys(label, [
    'text_content', 'definition', 'pronunciation_text', 'package_type',
    'evidence_level', 'source', 'source_citation',
  ])) return null;

  // Flavor links, evidence claims and old location text have no safe V2 equivalent.
  if (['audio_url', 'source_note', 'county', 'town'].some((field) => !emptyLegacyValue(form[field]))
    || !emptyLegacyValue(label.source_citation)
    || (label.package_type && label.package_type !== 'uncertain')
    || (label.evidence_level !== undefined && label.evidence_level !== 1)) return null;
  if (label.source && (!hasOnlyKeys(label.source, ['type', 'title', 'attributed_to', 'locator', 'note'])
    || (label.source.type && label.source.type !== 'creator')
    || ['title', 'attributed_to', 'locator', 'note'].some((field) => !emptyLegacyValue(label.source[field])))) return null;

  const text = (value) => typeof value === 'string';
  const gloss = [form.original_gloss, form.concept_text, label.definition];
  const originalGloss = legacyAlias(gloss, text);
  const usageDialectId = legacyAlias(
    [form.usage_dialect_id, form.submitted_dialect_id, form.dialect],
    isPositiveId,
    Number,
  );
  const writing = [form.original_writing, label.text_content];
  const pronunciation = [form.original_pronunciation, label.pronunciation_text];
  const originalWriting = legacyAlias(writing, text);
  const originalPronunciation = legacyAlias(pronunciation, text);
  if (!originalGloss?.trim() || !usageDialectId
    || (writing.some((value) => !emptyLegacyValue(value)) && originalWriting === null)
    || (pronunciation.some((value) => !emptyLegacyValue(value)) && originalPronunciation === null)
    || ['citation', 'rights_statement'].some((field) => form[field] !== undefined && !text(form[field]))) return null;
  const types = [draft.recordingType, form.recording_type];
  const validType = (value) => ['word', 'phrase', 'example', 'other'].includes(value);
  const recordingType = types.every(emptyLegacyValue) ? 'word' : legacyAlias(types, validType);
  // Only explicitly V2-shaped records can already carry a V2 Entry reference.
  const hasEntry = !emptyLegacyValue(draft.entryId);
  if (!recordingType || (hasEntry && (!form.original_gloss
    || !isPositiveId(form.usage_dialect_id) || !isPositiveId(draft.entryId)))) return null;

  // Old IndexedDB uses guantou-can-drafts, NOT V2's database. Do not move temporary
  // files or drop an unreadable reference. Native saved files can be reused as-is.
  const { audio } = draft;
  if (audio && (!hasOnlyKeys(audio, [
    'path', 'name', 'durationMs', 'origin', 'mediaId', 'storage', 'persisted', 'available', 'invalid',
  ]) || audio.storage !== 'saved-file' || audio.persisted !== true
    || typeof audio.path !== 'string' || !audio.path)) return null;
  if (!emptyLegacyValue(form.duration_ms) && form.duration_ms !== audio?.durationMs) return null;

  return {
    id: draft.id,
    // Retain labels/provenance verbatim for later inspection; references only, no audio bytes.
    legacySource: { key: `${LEGACY_PREFIX}${owner}`, record: draft },
    owner,
    schemaVersion: RECORDING_DRAFT_SCHEMA_VERSION,
    formatVersion: RECORDING_DRAFT_SCHEMA_VERSION,
    form: {
      original_gloss: originalGloss,
      usage_dialect_id: usageDialectId,
      original_writing: originalWriting || '',
      original_pronunciation: originalPronunciation || '',
      citation: form.citation || '',
      rights_statement: form.rights_statement || '',
      recording_type: recordingType,
    },
    recordingType,
    entryId: hasEntry ? Number(draft.entryId) : null,
    audio: audio ? { ...audio } : null,
    audioError: false,
    audioInvalid: Boolean(audio?.invalid),
    createdAt: draft.createdAt || draft.updatedAt || Date.now(),
    updatedAt: draft.updatedAt || draft.createdAt || Date.now(),
  };
}

/** Recover only unambiguous owned records; leave all other legacy bytes available. */
export async function migrateLegacyRecordingDrafts(owner = draftOwner()) {
  if (owner.startsWith('guest:') && owner !== draftOwner()) return 0;
  const legacyKey = `${LEGACY_PREFIX}${owner}`;
  let records;
  let current;
  try {
    records = JSON.parse(uni.getStorageSync(legacyKey) || '[]');
    current = JSON.parse(uni.getStorageSync(key(owner)) || '[]');
  } catch (error) { return 0; }
  if (!Array.isArray(records) || !records.length) return 0;
  // Do not overwrite a corrupt/foreign V2 index by treating it as an empty list.
  if (!Array.isArray(current)
    || current.some((item) => !isRecord(item) || item.owner !== owner)) return 0;
  const remaining = [];
  const recovered = [];
  records.forEach((draft) => {
    const item = mapLegacyDraft(draft, owner);
    if (!item || current.length + recovered.length >= MAX_RECORDING_DRAFTS
      || [...current, ...recovered].some((existing) => existing.id === item.id)) {
      remaining.push(draft);
    } else recovered.push(item);
  });
  if (!recovered.length) return 0;
  // Keep existing drafts accessible when automatic recovery cannot write.
  try {
    uni.setStorageSync(key(owner), JSON.stringify([...recovered, ...current]));
  } catch (error) { return 0; }
  try {
    if (remaining.length) uni.setStorageSync(legacyKey, JSON.stringify(remaining));
    else uni.removeStorageSync(legacyKey);
  } catch (error) {
    // Recovery has already been saved. A later attempt skips matching V2 IDs.
    return recovered.length;
  }
  return recovered.length;
}

export function discardLegacyRecordingDrafts({
  owner = draftOwner(), includeUnscoped = false,
} = {}) {
  const keys = [`${LEGACY_PREFIX}${owner}`];
  if (includeUnscoped) keys.push(LEGACY_UNSCOPED_KEY);
  let removed = 0;
  keys.forEach((legacyKey) => {
    const raw = uni.getStorageSync(legacyKey);
    const items = parseLegacy(raw);
    // Never discard unreadable or partially decoded records alongside valid rows.
    if (!items.length || JSON.parse(raw).length !== items.length) return;
    removed += items.length;
    uni.removeStorageSync(legacyKey);
  });
  return removed;
}

export default {
  clearInvalidRecordingDraftAudio,
  deleteRecordingDraft,
  discardLegacyRecordingDrafts,
  draftOwner,
  endGuestDraftSession,
  listLegacyRecordingDrafts,
  listRecordingDrafts,
  listRecordingDraftsWithAudioStatus,
  migrateLegacyRecordingDrafts,
  restoreRecordingDraft,
  saveRecordingDraft,
};
