import {
  afterEach, describe, expect, it, vi,
} from 'vitest';

describe('compiled regional distributions', () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.resetModules();
  });

  it.each([
    ['box', '', '乡声集盒', '乡声集盒'],
    ['pxm', '闽.莆仙', '兴化语记 2.0', '兴化语记'],
    ['sample-region', '测试.另一地区', '地方站样例', '地方站样例'],
  ])('pins %s without inheriting a different hostname’s default region', async (key, dialect, compiledName, name) => {
    vi.stubEnv('VITE_BOX_STATION', key);
    vi.stubEnv('VITE_PRODUCT_NAME', compiledName);
    vi.stubEnv('VITE_PRODUCT_DIALECT', dialect);
    const { fallbackProductProfile } = await import('@/services/productProfile');
    const profile = fallbackProductProfile(key === 'box' ? 'pxm.test.example.invalid' : 'box.test.example.invalid');
    expect(profile).toMatchObject({
      key, name, default_dialect: dialect, switchTargets: [],
    });
    if (dialect) expect(profile.local_tools_dialect).toBe(dialect);
  });
});
