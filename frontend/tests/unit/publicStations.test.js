// @vitest-environment node
import { describe, expect, it } from 'vitest';
import { publicStations } from '../../build/publicStations.mjs';

const catalog = {
  box: { name: '共享站', dialect: '', h5: { test: 'https://hub.example.invalid/' } },
  example: {
    name: '岭上乡音',
    credit: '示例致谢',
    dialect: '示例.地方话',
    appid: 'sample-app-id',
    api: { production: 'https://backend.example.invalid' },
    mini_api: { test: 'https://mini.example.invalid' },
    h5: {
      production: 'https://voice.example.invalid/app/',
      test: 'https://test.voice.example.invalid/',
    },
  },
};

describe('public station catalog', () => {
  it('only emits public display fields and exact browser hosts', () => {
    const index = publicStations(catalog);
    expect(index.stations[1]).toEqual({
      key: 'example',
      name: '岭上乡音',
      credit: '示例致谢',
      dialect: '示例.地方话',
      hosts: ['voice.example.invalid', 'test.voice.example.invalid'],
    });
    expect(index.roots).toEqual(['示例.地方话']);
    expect(JSON.stringify(index)).not.toMatch(/appid|api|sample-app-id|backend|mini/);
  });

  it('never embeds another site’s name or domain in a pinned distribution', () => {
    expect(publicStations(catalog, 'example')).toEqual({
      stations: [{
        key: 'example', name: '岭上乡音', credit: '示例致谢', dialect: '示例.地方话', hosts: [],
      }],
      roots: [],
    });
    expect(publicStations(catalog, 'box')).toEqual({
      stations: [{
        key: 'box', name: '共享站', credit: '', dialect: '', hosts: [],
      }],
      roots: ['示例.地方话'],
    });
    expect(publicStations(catalog, 'unregistered')).toEqual({ stations: [], roots: [] });
  });
});
