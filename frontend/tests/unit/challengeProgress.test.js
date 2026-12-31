import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import rawRequest from '@/utils/rawRequest';
import { productProfile } from '@/services/productProfile';
import { loadAccentCatalog } from '@/services/accentCatalog';
import { loadCachedAccentCatalog } from '@/services/challengeProgress';

vi.mock('@/services/productProfile', () => ({ productProfile: { key: '' } }));
vi.mock('@/utils/rawRequest', () => ({ default: { get: vi.fn() } }));

const key = 'xsb_accent_catalog_cache_v1';
const live = { dialects: [{ id: 1 }], branches: [], places: [] };
const old = { ...live, dialects: [{ id: 2 }] };
const disk = new Map();
const now = 1800000000000;
let station = 0;

beforeEach(() => {
  station += 1;
  productProfile.key = `station-${station}`;
  disk.clear();
  vi.spyOn(Date, 'now').mockReturnValue(now);
  vi.stubGlobal('uni', {
    getStorageSync: (name) => disk.get(name),
    setStorageSync: (name, value) => disk.set(name, value),
  });
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

function save(stationKey = productProfile.key, age = 0) {
  disk.set(key, { stationKey, at: now - age, catalog: old });
}

it('persists a resolved directory response even over fresh but older disk data', async () => {
  save();
  rawRequest.get.mockResolvedValueOnce(live);
  await loadAccentCatalog();
  expect(await loadCachedAccentCatalog()).toBe(live);
  expect(disk.get(key)).toEqual({ stationKey: productProfile.key, at: now, catalog: live });
  expect(rawRequest.get).toHaveBeenCalledOnce();
});

it.each(['same', 'other'])('handles a shared pending rejection with %s-station disk data', async (scope) => {
  save(scope === 'same' ? productProfile.key : 'another');
  let reject;
  rawRequest.get.mockReturnValueOnce(new Promise((_, fail) => { reject = fail; }));
  const directory = loadAccentCatalog();
  const challenge = loadCachedAccentCatalog();
  reject(new Error('offline'));
  const [first, second] = await Promise.allSettled([directory, challenge]);
  expect(first.status).toBe('rejected');
  if (scope === 'same') expect(second).toEqual({ status: 'fulfilled', value: old });
  else expect(second).toMatchObject({ status: 'rejected', reason: { message: 'offline' } });
  expect(rawRequest.get).toHaveBeenCalledOnce();
});

it('persists a cold fetch and reuses valid disk data without fetching', async () => {
  rawRequest.get.mockResolvedValueOnce(live);
  await loadCachedAccentCatalog();
  expect(disk.get(key)).toEqual({ stationKey: productProfile.key, at: now, catalog: live });
  productProfile.key = 'fresh';
  save();
  expect(await loadCachedAccentCatalog()).toBe(old);
  expect(rawRequest.get).toHaveBeenCalledOnce();
});

it('falls back to expired same-station data on ordinary failure without renewing it', async () => {
  save(productProfile.key, 900001);
  rawRequest.get.mockRejectedValueOnce(new Error('offline'));
  expect(await loadCachedAccentCatalog()).toBe(old);
  expect(disk.get(key).at).toBe(now - 900001);
  expect(rawRequest.get).toHaveBeenCalledOnce();
});

it('does not overwrite another station’s disk cache after switching mid-request', async () => {
  rawRequest.get.mockResolvedValueOnce(live);
  const directory = loadAccentCatalog();
  const challenge = loadCachedAccentCatalog();
  productProfile.key = 'new-station';
  save();
  await Promise.all([directory, challenge]);
  expect(disk.get(key)).toEqual({ stationKey: 'new-station', at: now, catalog: old });
});
