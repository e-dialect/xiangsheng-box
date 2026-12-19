import {
  afterEach, describe, expect, it, vi,
} from 'vitest';
import { alternateSpelling, puxianSpelling, setPuxianSpelling } from '@/services/puxianSpelling';

vi.mock('station-materials.json', () => import('../fixtures/stationExample'));


const row = {
  status: 'reviewed',
  dialect: { qualified_code: '闽.莆仙.莆田.城里' },
  plan_romanization: 'gua3',
  plan_version: 'pxm-plan-x',
};
afterEach(() => vi.unstubAllGlobals());

describe('per-language reading display', () => {
  it('isolates preferences by account and leaves other languages and evidence alone', () => {
    const store = new Map();
    vi.stubGlobal('uni', {
      setStorageSync: (key, value) => store.set(key, value),
      getStorageSync: (key) => store.get(key),
    });
    expect(puxianSpelling()).toBe('default');
    expect(setPuxianSpelling('buc')).toBe(true);
    expect(alternateSpelling('我', row).text).toBe('guâ');
    expect(alternateSpelling('我', { ...row, dialect: { qualified_code: '甲.乙' } })).toBeNull();
    expect(alternateSpelling('我', { ...row, questionable: true })?.fallback).toBe(true);
    expect(setPuxianSpelling('unsupported')).toBe(false);
    store.set('token', 'test');
    store.set('id', 11);
    expect(puxianSpelling()).toBe('default');
    expect(setPuxianSpelling('contour')).toBe(true);
    expect(alternateSpelling('我', row)?.fallback).toBe(true);
    store.delete('id');
    expect(puxianSpelling()).toBe('buc');
    expect(row.plan_romanization).toBe('gua3');
  });

  it('only offers a complete, published source contour and never guesses missing tones', () => {
    const phrase = { ...row, plan_romanization: 'ga2 na2', surface_romanization: 'ga21na13' };
    expect(alternateSpelling('甲禾', phrase, 'default')).toBeNull();
    expect(alternateSpelling('甲禾', phrase, 'contour').fallback).toBe(true);
    expect(alternateSpelling('甲禾', { ...phrase, shared_contour: true }, 'contour').text)
      .toBe('ga21 na13');
    expect(alternateSpelling('甲禾', phrase, 'buc').fallback).toBe(true);
    expect(alternateSpelling('甲禾', {
      ...phrase, shared_contour: true, status: 'disputed',
    }, 'contour').fallback).toBe(true);
  });
});
