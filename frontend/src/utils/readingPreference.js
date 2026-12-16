import { shallowRef, triggerRef } from 'vue';
import { productProfile } from '@/services/productProfile';
import { readAppSession } from '@/services/session';
import { canonicalDialectCode, isHinghwaDialect } from '@/utils/dialectTree';
import { schemeSpelling } from '@/utils/pronunciationAlignment';

const temporary = shallowRef(new Map());

function readStorage(key) {
  try {
    return typeof uni === 'undefined' ? null : uni.getStorageSync(key);
  } catch {
    return null;
  }
}

function stationAllows(dialect) {
  const station = canonicalDialectCode(productProfile.default_dialect);
  const code = canonicalDialectCode(dialect.qualified_code);
  if (!station || station === 'all') return true;
  return code === station || code.startsWith(`${station}.`);
}

function activeContext() {
  const { id: owner, user } = readAppSession();
  const accountDialect = user?.primary_dialect || null;
  const primary = isHinghwaDialect(accountDialect) && !stationAllows(accountDialect)
    ? null : accountDialect;
  const host = typeof window === 'undefined' ? '' : window.location.host;
  const key = `reading-accent:${productProfile.key}:${host}:${owner ? `user-${owner}` : 'guest'}`;
  const signature = String(
    accountDialect?.id || canonicalDialectCode(accountDialect?.qualified_code),
  );
  return {
    key, primary, signature, ready: !owner || Boolean(user),
  };
}

function normalizedAccent(dialect) {
  const id = Number(dialect?.id);
  const code = canonicalDialectCode(dialect?.qualified_code);
  if (!Number.isSafeInteger(id) || id <= 0 || !isHinghwaDialect(code)) return null;
  if (typeof dialect.name !== 'string' || !dialect.name.trim()) return null;
  return { id, qualified_code: code, name: String(dialect.name) };
}

function storeAccent(key, row) {
  try {
    if (row) uni.setStorageSync(key, row);
    else uni.removeStorageSync(key);
    temporary.value.delete(key);
  } catch {
    temporary.value.set(key, row);
  }
}

export function refreshReadingAccent() {
  triggerRef(temporary);
}

export function setReadingAccent(dialect) {
  const {
    key, signature, ready,
  } = activeContext();
  const value = normalizedAccent(dialect);
  if (!value || !stationAllows(value) || !ready) return null;
  storeAccent(key, { signature, value });
  refreshReadingAccent();
  return value;
}

export function clearReadingAccent() {
  storeAccent(activeContext().key, null);
  refreshReadingAccent();
}

export function primaryAccent() {
  const {
    key, primary, signature, ready,
  } = activeContext();
  const cache = temporary.value;
  if (!ready) return primary;
  const stored = cache.has(key) ? cache.get(key) : readStorage(key);
  if (!stored) return primary;
  if (stored.signature !== signature) {
    storeAccent(key, null);
    return primary;
  }
  const preferred = normalizedAccent(stored.value);
  return preferred && stationAllows(preferred) ? preferred : primary;
}

// A broad preference can use a documented point within it. A leaf can only
// match itself; its parent and neighboring points are offered separately.
export function accentRank(region, local) {
  if (!region || !local) return 0;
  const target = canonicalDialectCode(local.qualified_code);
  const code = canonicalDialectCode(region.qualified_code);
  if (!target || !code) {
    return region.id && local.id && String(region.id) === String(local.id) ? 3 : 0;
  }
  if (code === target) return 3;
  return code.startsWith(`${target}.`) ? 2 : 0;
}

export function orderByAccent(rows, local, regionFor = (item) => item.dialect) {
  const rank = (item) => accentRank(regionFor(item), local);
  return [...rows].sort((a, b) => rank(b) - rank(a));
}

// Select a recorded reading, never respell a different accent as the preferred one.
export function preferredReadings(entry, variantId = 0, dialectId = 0, local = primaryAccent()) {
  const rows = entry?.pronunciation_variants || [];
  const match = Number(variantId || entry?.reading_match?.variant_id);
  function score(row) {
    const dialect = row.dialect || {};
    const plan = schemeSpelling(row.plan_romanization);
    let rank = 0;
    if (match && row.id === match) rank = 10;
    else if (dialectId && Number(dialectId) === dialect.id) rank = 9;
    else if (accentRank(dialect, local)) rank = 5 + accentRank(dialect, local);
    else if (entry.usage_dialect?.id && dialect.id === entry.usage_dialect.id) rank = 6;
    const quality = (plan.complete ? 3 : Number(Boolean(plan.text))) + Number(row.status === 'reviewed');
    return rank * 10 + quality;
  }
  return rows.map((row, index) => ({ row, index, rank: score(row) }))
    .sort((a, b) => b.rank - a.rank || a.index - b.index)
    .map(({ row }) => row);
}
