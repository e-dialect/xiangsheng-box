import { shallowRef, triggerRef } from 'vue';
import { productProfile } from '@/services/productProfile';
import { readAppSession } from '@/services/session';
import { canonicalDialectCode } from '@/utils/dialectTree';
import { schemeSpelling } from '@/utils/pronunciationAlignment';
import { inZone } from './puxianTaxonomy';
import { selectionPriority } from './regionalReadings';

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
  const primary = accountDialect && !stationAllows(accountDialect)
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
  if (!Number.isSafeInteger(id) || id <= 0 || !code) return null;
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
  return code.startsWith(`${target}.`) || inZone(code, target) ? 2 : 0;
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
    const priority = selectionPriority({ dialect }, local);
    const home = entry.usage_dialect?.id && dialect.id === entry.usage_dialect.id;
    const rank = priority ? 1 + priority : Number(Boolean(home));
    const quality = (plan.complete ? 3 : Number(Boolean(plan.text))) + Number(row.status === 'reviewed');
    const pinned = (match && row.id === match) ? 2
      : Number(Boolean(dialectId && Number(dialectId) === dialect.id));
    return { pinned, rank, quality };
  }
  return rows.map((row, index) => ({ row, index, ...score(row) }))
    .sort((a, b) => b.pinned - a.pinned || b.rank - a.rank || b.quality - a.quality
      || a.index - b.index)
    .map(({ row }) => row);
}
