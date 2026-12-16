import { productProfile } from '@/services/productProfile';
import { readAppSession } from '@/services/session';
import { isHinghwaDialect, readingLocation } from '@/utils/dialectTree';

export const LISTEN_FEED_TABS = Object.freeze([
  { key: 'recommended', label: '最新' },
  { key: 'phrase', label: '短语' },
  { key: 'following', label: '关注' },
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
  if (!dialect || (productProfile.key === 'pxm' && dialect.qualified_code === '闽.莆仙')) {
    uni.removeStorageSync(key);
  } else {
    const name = isHinghwaDialect(dialect) && ['城里', '城关'].includes(dialect.name)
      ? readingLocation(dialect).replace(/ · /g, '') : dialect.name;
    uni.setStorageSync(key, { id: dialect.id, name });
  }
}

export function defaultListenName() {
  return productProfile.key === 'pxm' ? '莆仙话' : '全部地区';
}

export function listenDialectParams(scope) {
  return scope ? { dialect_id: scope.id, dialect_scope: 'subtree' } : {};
}
