import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import {
  accentRank, clearReadingAccent, primaryAccent, preferredReadings, setReadingAccent,
} from '@/utils/readingPreference';
import { dialectBreadcrumb, findDialectByCode, readingLocation } from '@/utils/dialectTree';
import { fallbackProductProfile, productProfile } from '@/services/productProfile';

vi.mock('station-materials.json', () => import('../fixtures/stationExample'));


const fengt = { id: 4, name: '枫亭', qualified_code: '闽.莆仙.仙游.枫亭' };
const xianyou = { id: 5, name: '仙游', qualified_code: '闽.莆仙.仙游' };
const city = { id: 6, name: '城里', qualified_code: '闽.莆仙.莆田.城里' };
const shanli = { id: 8, name: '白沙', qualified_code: '闽.莆仙.山里.白沙' };
const east = { id: 9, name: '东海西片', qualified_code: '闽.莆仙.莆田.界外.东海西片' };
const state = {};
let storage;

beforeEach(() => {
  storage = new Map();
  state.userInfo = null;
  Object.assign(productProfile, fallbackProductProfile('pxm.example.invalid'));
  vi.stubGlobal('getApp', () => ({ globalData: state }));
  vi.stubGlobal('uni', {
    getStorageSync: (key) => storage.get(key),
    setStorageSync: (key, value) => storage.set(key, value),
    removeStorageSync: (key) => storage.delete(key),
  });
});

afterEach(() => {
  Object.assign(productProfile, fallbackProductProfile());
  vi.unstubAllGlobals();
});

function signIn(id, primary) {
  storage.set('token', `session-${id}`);
  storage.set('id', id);
  state.userInfo = { id, primary_dialect: primary };
}

describe('site reading preference', () => {
  it('isolates guests, accounts and station profiles', () => {
    expect(setReadingAccent(fengt)).toEqual(fengt);
    expect(primaryAccent()).toEqual(fengt);
    signIn(1, city);
    expect(primaryAccent()).toEqual(city);
    expect(setReadingAccent(shanli)).toEqual(shanli);
    signIn(2, xianyou);
    expect(primaryAccent()).toEqual(xianyou);
    signIn(1, city);
    expect(primaryAccent()).toEqual(shanli);

    Object.assign(productProfile, fallbackProductProfile('box.test.example.invalid'));
    expect(primaryAccent()).toEqual(city);
    Object.assign(productProfile, fallbackProductProfile('pxm.example.invalid'));
    expect(primaryAccent()).toEqual(shanli);
    clearReadingAccent();
    expect(primaryAccent()).toEqual(city);

    storage.delete('token');
    expect(primaryAccent()).toEqual(fengt);
  });

  it('waits for the active account and invalidates its preference when the primary dialect changes', () => {
    signIn(1, city);
    setReadingAccent(shanli);
    state.userInfo = null;
    expect(primaryAccent()).toBeNull();
    expect(setReadingAccent(fengt)).toBeNull();
    signIn(1, city);
    expect(primaryAccent()).toEqual(shanli);
    signIn(1, xianyou);
    expect(primaryAccent()).toEqual(xianyou);
    signIn(1, city);
    expect(primaryAccent()).toEqual(city);
  });

  it('normalizes moved dialects and keeps their full local labels', () => {
    const old = { ...shanli, qualified_code: '闽.莆仙.莆田.白沙' };
    expect(setReadingAccent(old)).toEqual(shanli);
    expect(findDialectByCode([shanli], old.qualified_code)).toBe(shanli);
    expect(dialectBreadcrumb(old)).toBe('莆仙话 › 北山大片 › 广业小片 › 新县微片 › 白沙');
    expect(readingLocation(east)).toBe('下路 · 枫亭');
    expect(dialectBreadcrumb(east, [])).toBe('莆仙话 › 下路大片 › 枫亭小片 › 东海微片 › 东海西片');
  });

  it('restricts stored accent preferences to the active regional station', () => {
    productProfile.default_dialect = xianyou.qualified_code;
    expect(setReadingAccent(city)).toBeNull();
    expect(setReadingAccent(fengt)).toEqual(fengt);
    productProfile.default_dialect = '闽.闽南';
    expect(primaryAccent()).toBeNull();
  });

  it('prefers documented readings within the actual accent and preserves explicit choices', () => {
    const variants = [city, fengt, shanli].map((dialect, index) => ({ id: index + 1, dialect }));
    const entry = { usage_dialect: city, pronunciation_variants: variants };
    expect(preferredReadings(entry, 0, 0, fengt)[0]).toBe(variants[1]);
    expect(preferredReadings(entry, 1, 0, fengt)[0]).toBe(variants[0]);
    expect(accentRank(xianyou, fengt)).toBe(0);
    expect(accentRank(shanli, fengt)).toBe(0);
    expect(accentRank(fengt, xianyou)).toBe(2);
  });
});
