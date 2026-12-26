import rawRequest from '@/utils/rawRequest';
import { productProfile } from '@/services/productProfile';

// A station may offer only part of the tree. Cache successful catalogues per
// station in memory, never the user's address, coordinates, answers or voice.
let cached;

export function peekAccentCatalog() {
  return cached?.key === productProfile.key && cached.expires > Date.now() ? cached.response : null;
}

export function loadAccentCatalog() {
  const { key } = productProfile;
  const hit = peekAccentCatalog();
  if (hit) return hit;
  const item = { key, expires: Date.now() + 5 * 60_000 };
  item.response = rawRequest.get('/lexicon/accents/', {}, {
    auth: false, visitor: false, loading: false,
  }).then((data) => {
    const { dialects, branches, places } = data || {};
    if (![dialects, branches, places].every(Array.isArray)) {
      throw new Error('口音资料暂不可用');
    }
    return data;
  }).catch((error) => {
    if (cached === item) cached = null;
    throw error;
  });
  cached = item;
  return item.response;
}

export function accentByCode(catalog, code) {
  if (!code) return null;
  return catalog?.dialects?.find((point) => point.code === code)
    || catalog?.dialects?.find((point) => point.aliases?.includes(code)) || null;
}

export function asDialect(point) {
  if (!point?.id || !point.code || !point.label) return null;
  return { id: point.id, qualified_code: point.code, name: point.label };
}
