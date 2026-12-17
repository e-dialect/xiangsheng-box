import { productProfile } from '@/services/productProfile';
import { readAppSession } from '@/services/session';
import { naturalDialectName, readingLocation } from '@/utils/dialectTree';

export const LISTEN_FEED_TABS = Object.freeze([
  { key: 'recommended', label: '推荐乡音', shortLabel: '推荐' },
  { key: 'phrase', label: '日常短语', shortLabel: '短语' },
  { key: 'articles', label: '乡土专栏', shortLabel: '专栏' },
  { key: 'circles', label: '方言圈' },
  { key: 'challenge', label: '趣味挑战', shortLabel: '挑战' },
]);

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
