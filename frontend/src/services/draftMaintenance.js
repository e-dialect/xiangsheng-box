import { draftOwner, GUEST_OWNER } from './guestDraftSession';
import { removeDraftAudio, SAVED_FILE_KEY, webDraftAudioKeys } from './recordingDraftAudio';

const PREFIX = 'recording_drafts:v2:';
const GRACE_MS = 24 * 60 * 60 * 1000;
const MANAGED_ID = /^(user:[1-9]\d*|guest:session_\d{13}_[a-z0-9-]+):.+:(\d{13})$/u;
const reference = (audio) => (audio.storage === 'saved-file'
  ? `file:${audio.path}` : `web:${audio.mediaId}`);

function keys() {
  const names = uni.getStorageInfoSync()?.keys;
  if (!Array.isArray(names)) throw new Error('本机存储暂时无法检查');
  return names;
}

// An unreadable index might still reference any file. Never guess ownership
// from a file name or scan the platform's general saved-file directory.
function snapshot(owner) {
  const expired = new Map();
  const used = new Set();
  const native = [];
  let count = 0;
  let blocked = false;
  keys().forEach((name) => {
    if (name.startsWith(SAVED_FILE_KEY)) {
      const path = uni.getStorageSync(name);
      if (typeof path === 'string' && path.trim()) {
        native.push({
          storage: 'saved-file', path, mediaId: name.slice(SAVED_FILE_KEY.length), persisted: true,
        });
      }
      return;
    }
    const legacy = name === 'can_drafts' || name.startsWith('can_drafts:');
    if (!legacy && !name.startsWith(PREFIX)) return;
    const scope = name.slice(PREFIX.length);
    const raw = uni.getStorageSync(name);
    let items;
    try {
      items = JSON.parse(raw);
    } catch {
      blocked = true;
      return;
    }
    if (!Array.isArray(items) || items.some((item) => !item || typeof item !== 'object'
      || (!legacy && (item.owner !== scope || !item.id
        || (item.schemaVersion && item.schemaVersion !== 2)
        || (item.formatVersion && item.formatVersion !== 2)
        || (item.audio && !['indexeddb', 'saved-file'].includes(item.audio.storage)))))) {
      blocked = true;
      return;
    }
    if (!legacy && GUEST_OWNER.test(scope) && scope !== owner) {
      expired.set(name, raw);
      count += items.length;
    }
    items.forEach(({ audio }) => {
      if (audio) used.add(reference(audio));
    });
  });
  return {
    expired, count, used, native, blocked,
  };
}

function eligible(audio, owner, now) {
  const match = MANAGED_ID.exec(audio.mediaId);
  return match && (match[1] === owner || GUEST_OWNER.test(match[1]))
    && now - Number(match[2]) >= GRACE_MS;
}

export default async function planDraftCleanup(owner) {
  const web = await webDraftAudioKeys().catch(() => null);
  if (draftOwner() !== owner) throw new Error('当前身份已变化');
  const state = snapshot(owner);
  if (web === null) state.blocked = true;
  const candidates = [
    ...state.native,
    ...(web || []).map((mediaId) => ({ storage: 'indexeddb', mediaId, persisted: true })),
  ];
  const orphaned = state.blocked ? [] : candidates.filter((audio) => (
    eligible(audio, owner, Date.now()) && !state.used.has(reference(audio))
  ));
  // Keep previous guests' data out of the page's reactive state. Only counts
  // and an explicit, single-use confirmation action leave this module.
  const summary = {
    sessions: state.expired.size,
    drafts: state.count,
    files: orphaned.length,
    blocked: state.blocked,
  };
  let used = false;
  async function clean() {
    if (used) throw new Error('请重新检查');
    used = true;
    const assertCurrent = () => {
      if (draftOwner() !== owner) throw new Error('身份已变更，请重新检查');
    };
    assertCurrent();
    const pending = [...orphaned];
    state.expired.forEach((raw, name) => {
      if (uni.getStorageSync(name) !== raw) throw new Error('草稿已变化，请重新检查');
    });
    state.expired.forEach((raw, name) => {
      const scope = name.slice(PREFIX.length);
      if (uni.getStorageSync(name) !== raw) throw new Error('草稿已变化，请重新检查');
      JSON.parse(raw).forEach(({ audio }) => {
        if (!audio?.persisted || MANAGED_ID.exec(audio.mediaId)?.[1] !== scope) return;
        if (audio.storage === 'saved-file' && audio.path) {
          uni.setStorageSync(`${SAVED_FILE_KEY}${audio.mediaId}`, audio.path);
        }
        pending.push(audio);
      });
      uni.removeStorageSync(name);
    });
    // Serialize native operations so a change of session can stop the sweep.
    return pending.reduce(async (previous, audio) => {
      const failed = await previous;
      assertCurrent();
      const latest = snapshot(owner);
      if (latest.blocked || latest.used.has(reference(audio))) return failed;
      if (audio.storage === 'saved-file'
        && uni.getStorageSync(`${SAVED_FILE_KEY}${audio.mediaId}`) !== audio.path) return failed;
      return await removeDraftAudio(audio) === false ? failed + 1 : failed;
    }, Promise.resolve(0));
  }
  return { summary, clean };
}
