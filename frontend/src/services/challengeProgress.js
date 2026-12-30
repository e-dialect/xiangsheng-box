import { ACCENT_ROOT } from '@/utils/accentClues';
import { productProfile } from './productProfile';
import { loadAccentCatalog, peekAccentCatalog } from './accentCatalog';

const catalogKey = 'xsb_accent_catalog_cache_v1';
const ttl = 15 * 60000;
const notebookKey = () => `xsb_challenge_notebook_v1:${productProfile.key}:${ACCENT_ROOT}`;

function read(key) {
  try { return uni.getStorageSync(key); } catch { return null; }
}

export async function loadCachedAccentCatalog({ localOnly = false } = {}) {
  const { key: stationKey } = productProfile;
  const memory = peekAccentCatalog();
  const saved = read(catalogKey);
  const catalog = saved?.catalog;
  const valid = saved?.stationKey === stationKey
    && [catalog?.dialects, catalog?.places, catalog?.branches].every(Array.isArray)
    && Number.isFinite(saved.at) && saved.at <= Date.now();
  if (localOnly) return valid ? catalog : null;
  if (!memory && valid && Date.now() - saved.at < ttl) return catalog;
  try {
    const data = await (memory ?? loadAccentCatalog());
    if (productProfile.key === stationKey) {
      try {
        uni.setStorageSync(catalogKey, { stationKey, at: Date.now(), catalog: data });
      } catch { /* Private browsing and storage quotas must not block play. */ }
    }
    return data;
  } catch (error) {
    if (valid) return catalog;
    throw error;
  }
}

function ids(values) {
  return Array.isArray(values)
    ? [...new Set(values.filter((id) => typeof id === 'string' && id && id.length <= 128))]
    : [];
}

function count(n) {
  return Number.isSafeInteger(n) && n > 0 ? n : 0;
}

function normalize(value) {
  const stats = value?.stats;
  return {
    unlockedClues: ids(value?.unlockedClues),
    solvedMishearings: ids(value?.solvedMishearings),
    stats: {
      roundsPlayed: count(stats?.roundsPlayed),
      correctCount: count(stats?.correctCount),
      zeroClueWins: count(stats?.zeroClueWins),
    },
  };
}

export function readNotebook() {
  return normalize(read(notebookKey()));
}

export function clearNotebook() {
  uni.removeStorageSync(notebookKey());
  return normalize();
}

// Arrays are in discovery order. Keep a compact cross-list order so that
// alternating modes cannot evict a newer discovery in the other list.
function bytes(value) {
  return encodeURIComponent(JSON.stringify(value)).replace(/%../gu, '.').length;
}

export function recordAnswer({
  correct, zeroClue = false, clues = [], solved = '',
}) {
  const saved = read(notebookKey());
  const book = normalize(saved);
  const { unlockedClues, solvedMishearings, stats } = book;
  let order = saved?.order;
  if (typeof order !== 'string' || /[^cs]/u.test(order)
    || order.split('c').length - 1 !== unlockedClues.length
    || order.length !== unlockedClues.length + solvedMishearings.length) {
    order = 'c'.repeat(unlockedClues.length) + 's'.repeat(solvedMishearings.length);
  }
  ids(clues).forEach((key) => {
    if (!unlockedClues.includes(key)) {
      unlockedClues.push(key);
      order += 'c';
    }
  });
  if (correct && ids([solved]).length && !solvedMishearings.includes(solved)) {
    solvedMishearings.push(solved);
    order += 's';
  }
  stats.roundsPlayed += 1;
  if (correct) stats.correctCount += 1;
  if (correct && zeroClue) stats.zeroClueWins += 1;
  while (order && bytes({ ...book, order }) > 8192) {
    (order[0] === 'c' ? unlockedClues : solvedMishearings).shift();
    order = order.slice(1);
  }
  uni.setStorageSync(notebookKey(), { ...book, order });
  return book;
}
