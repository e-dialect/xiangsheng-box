import { isZone } from '@/utils/puxianTaxonomy';
import { matchesDialect } from '@/utils/dialectTreeAggregation';
import { productProfile } from '@/services/productProfile';
import { readAppSession } from '@/services/session';
import {
  canonicalDialectCode, isHinghwaDialect, naturalDialectName, readingLocation,
} from '@/utils/dialectTree';

export const LISTEN_FEED_TABS = Object.freeze([
  { key: 'recommended', label: '推荐乡音', shortLabel: '推荐' },
  { key: 'following', label: '关注动态', shortLabel: '关注' },
  { key: 'phrase', label: '日常短语', shortLabel: '短语' },
  { key: 'articles', label: '乡土专栏', shortLabel: '专栏' },
  { key: 'circles', label: '方言圈' },
  { key: 'challenge', label: '趣味挑战', shortLabel: '挑战' },
]);

export function stationListenDialects(rows, root = productProfile.default_dialect) {
  return rows.filter((row) => Number.isSafeInteger(row?.id) && row.id > 0
    && row.qualified_code && matchesDialect(row, root === 'all' ? '' : root));
}

// The published Puxian zones coexist with historical point IDs. Keep the latter
// in the precise picker, without presenting their former parents as public zones.
export function listenTreeDialects(rows) {
  const zones = rows.filter(isZone).map((row) => row.qualified_code);
  if (!zones.length) return rows;
  return rows.filter((row) => !isHinghwaDialect(row) || zones.some((zone) => (
    matchesDialect(row, zone) || matchesDialect(zone, row.qualified_code)
  )));
}

export function listenScopeKey() {
  const session = readAppSession();
  const signedIn = Boolean(uni.getStorageSync('token'));
  const owner = signedIn ? session.id : 'guest';
  return owner ? `listen-scope:${productProfile.key}:${owner}` : '';
}

export function readListenScope() {
  const key = listenScopeKey();
  const saved = key && uni.getStorageSync(key);
  return Number.isSafeInteger(saved?.id) && saved.id > 0 && typeof saved.name === 'string'
    ? saved : null;
}

export function saveListenScope(dialect) {
  const key = listenScopeKey();
  if (!key) return;
  if (!dialect
    || (dialect.qualified_code && dialect.qualified_code === productProfile.default_dialect)) {
    uni.removeStorageSync(key);
  } else {
    const name = ['城里', '城关'].includes(dialect.name)
      ? readingLocation(dialect).replace(/ · /g, '') : dialect.name;
    uni.setStorageSync(key, { id: dialect.id, name });
  }
}

export function defaultListenName() {
  const code = productProfile.default_dialect;
  return code && code !== 'all' ? naturalDialectName(code.split('.').pop()) : '全部地区';
}

export function listenDialectParams(scope) {
  return scope ? { dialect_id: scope.id, dialect_scope: 'subtree' } : {};
}

// The feed and anonymous detail can both omit link publication_state.
// Only the anonymous detail can establish that an otherwise eligible link is public.
export function listenRecordingTarget(recording, entryId, session, stationCode) {
  const positiveId = (value) => /^[1-9]\d*$/u.test(value) && Number.isSafeInteger(Number(value));
  const owner = session?.user;
  const primary = owner?.primary_dialect;
  if (!positiveId(entryId) || !positiveId(session?.id) || String(owner?.id) !== String(session.id)
    || !positiveId(primary?.id) || recording?.visibility !== true
    || recording.status !== 'published') return null;
  const station = canonicalDialectCode(stationCode);
  const code = canonicalDialectCode(primary.qualified_code);
  if (!code || (station && station !== 'all' && code !== station && !code.startsWith(`${station}.`))) return null;
  const current = (recording.entry_links || []).filter((link) => (
    link?.role === 'primary' && link.is_current === true && link.status === 'accepted'
  ));
  const [link] = current;
  if (current.length !== 1 || ![undefined, 'public'].includes(link.publication_state)
    || link.entry?.status !== 'reviewed' || !link.entry.display_writing?.trim()
    || String(link.entry.id) !== String(entryId)) return null;
  return { entry_id: entryId, dialect_id: primary.id };
}
