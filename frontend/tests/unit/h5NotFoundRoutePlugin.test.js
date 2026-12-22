import { runInNewContext } from 'node:vm';
import {
  afterEach,
  describe,
  expect,
  it,
} from 'vitest';
import {
  h5NotFoundRoutePlugin,
  injectH5NotFoundRoute,
} from '../../build/h5NotFoundRoutePlugin';

const originalPlatform = process.env.UNI_PLATFORM;

afterEach(() => {
  if (originalPlatform === undefined) {
    delete process.env.UNI_PLATFORM;
  } else {
    process.env.UNI_PLATFORM = originalPlatform;
  }
});

describe('H5 not-found route plugin', () => {
  it('adds one catch-all redirect after UniApp generates the H5 route registry', () => {
    const transformed = injectH5NotFoundRoute('window.__uniRoutes=[];');

    expect(transformed).toContain("path: '/:pathMatch(.*)*'");
    expect(transformed).toContain("path: '/pages/error/not-found'");
    const state = { __uniRoutes: [] };
    runInNewContext(transformed, { window: state, globalThis: state });
    const { __uniRoutes: [route] } = state;
    expect(route.redirect({ path: '/pages/words/details', query: { id: '14', token: 'secret' } }).query)
      .toEqual({ path: '/pages/words/details' });
    const mobile = (id) => route.redirect({ path: '/pages/words/details', query: { id } }).query;
    expect(mobile('14')).toEqual({ path: '/pages/words/details', legacyWord: '14' });
    ['0', '014', '-1', '14a', ['14', '15'], '12345678901234567890'].forEach((id) => {
      expect(mobile(id)).toEqual({ path: '/pages/words/details' });
    });
    expect(route.redirect({ path: '/other', query: { key: 'hidden' } }).query).toEqual({ path: '/other' });
    const search = (query) => route.redirect({ path: '/search', query }).query;
    expect(search({ desktop: '1', token: 'private' })).toEqual({ path: '/search' });
    [{ keywords: '面线', token: 'private' }, { key: '菜', index: '2' },
      { key: '甲', keywords: '乙' }, { key: ['甲', '乙'] }].forEach((query) => {
      expect(search(query)).toEqual({ path: '/search' });
    });
    expect(transformed.match(/guantouH5Routes\.push/g)).toHaveLength(1);
  });

  it('only transforms the H5 module that defines the UniApp route registry', () => {
    const plugin = h5NotFoundRoutePlugin();
    process.env.UNI_PLATFORM = 'h5';

    expect(plugin.transform('window.__uniRoutes=[];')).toEqual(
      expect.objectContaining({ map: null }),
    );
    expect(plugin.transform('export default {};')).toBeNull();

    process.env.UNI_PLATFORM = 'mp-weixin';
    expect(plugin.transform('window.__uniRoutes=[];')).toBeNull();
  });

  it('leaves unrelated pages.json transforms untouched', () => {
    expect(injectH5NotFoundRoute('export default {};')).toBeNull();
  });
});
