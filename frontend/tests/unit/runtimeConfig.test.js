import { afterEach, describe, expect, it, vi } from 'vitest';
import { runtimeApiOrigin, runtimeStation } from '@/const/runtimeConfig';

afterEach(() => vi.unstubAllGlobals());

describe('public H5 runtime configuration', () => {
  it('preserves compiled settings on a standalone H5 or mini package', () => {
    vi.stubGlobal('window', undefined);
    expect(runtimeApiOrigin()).toBe('');
    expect(runtimeStation()).toBe('');
  });

  it.each([['pxm', 'https://api.pxm.example.invalid'],
    ['box', 'https://api.box.example.invalid'], ['', 'http://api.guantou.localhost']
  ])('reads deployment-specific config for %s', (station, apiOrigin) => {
    vi.stubGlobal('window', { __BOX_PUBLIC_CONFIG__: { station, apiOrigin } });
    expect(runtimeApiOrigin()).toBe(apiOrigin);
    expect(runtimeStation()).toBe(station);
  });

  it.each([['https://API.Example.INVALID:443', 'https://api.example.invalid'],
    ['http://LOCALHOST:80', 'http://localhost'],
    ['https://api.example.invalid:8443', 'https://api.example.invalid:8443'],
  ])('canonicalizes a valid API origin: %s', (apiOrigin, expected) => {
    vi.stubGlobal('window', { __BOX_PUBLIC_CONFIG__: { apiOrigin } });
    expect(runtimeApiOrigin()).toBe(expected);
  });

  it.each(['http://api.example.invalid', 'https://name:secret@api.example.invalid',
    'https://api.example.invalid/path', 'https://api.example.invalid?x=1',
    'https://api.example.invalid#part', '//api.example.invalid', 'https://api.example.invalid/',
    'https://api.example.invalid\n', 'https://api.example.invalid:99999'
  ])('does not use an invalid API origin: %s', (apiOrigin) => {
    vi.stubGlobal('window', { __BOX_PUBLIC_CONFIG__: { apiOrigin } });
    expect(runtimeApiOrigin()).toBe('');
  });
});
