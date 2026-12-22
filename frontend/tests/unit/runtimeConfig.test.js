import {
  afterEach, describe, expect, it, vi,
} from 'vitest';
import { pinyinAudioBase, runtimeApiOrigin, runtimeStation } from '@/const/runtimeConfig';

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

describe('spelling guide public media directory', () => {
  it('keeps the build directory for mini programs and fixed station exports', () => {
    vi.stubEnv('VITE_PINYIN_AUDIO_BASE_URL', 'https://media.example.invalid/guide/');
    vi.stubGlobal('window', undefined);
    expect(pinyinAudioBase()).toBe('https://media.example.invalid/guide');
    vi.stubGlobal('window', { __BOX_PUBLIC_CONFIG__: { pinyinAudioBase: 'https://demo.example.invalid' } });
    vi.stubEnv('VITE_BOX_STATION', 'pxm');
    expect(pinyinAudioBase()).toBe('https://media.example.invalid/guide');
    vi.stubEnv('VITE_BOX_STATION', '');
    expect(pinyinAudioBase()).toBe('https://demo.example.invalid');
  });

  it.each(['http://media.example.invalid', 'https://name@media.example.invalid',
    'https://media.example.invalid/guide?version=1', 'https://media.example.invalid/guide#top',
    'https://media.example.invalid/../guide', 'https://media.example.invalid:70000',
  ])('ignores an invalid public media setting: %s', (value) => {
    vi.stubEnv('VITE_BOX_STATION', '');
    vi.stubGlobal('window', { __BOX_PUBLIC_CONFIG__: { pinyinAudioBase: value } });
    expect(pinyinAudioBase()).toBe('');
  });
});

describe('public H5 runtime configuration', () => {
  it('preserves compiled settings on a standalone H5 or mini package', () => {
    vi.stubGlobal('window', undefined);
    expect(runtimeApiOrigin()).toBe('');
    expect(runtimeStation()).toBe('');
  });

  it.each([['pxm', 'https://api.pxm.example.invalid'],
    ['box', 'https://api.box.example.invalid'], ['', 'http://api.guantou.localhost'],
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
    'https://api.example.invalid\n', 'https://api.example.invalid:99999',
  ])('does not use an invalid API origin: %s', (apiOrigin) => {
    vi.stubGlobal('window', { __BOX_PUBLIC_CONFIG__: { apiOrigin } });
    expect(runtimeApiOrigin()).toBe('');
  });
});
