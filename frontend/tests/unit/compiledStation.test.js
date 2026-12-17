import {
  afterEach, describe, expect, it, vi,
} from 'vitest';

describe('compiled regional distributions', () => {
  afterEach(() => {
    vi.unstubAllEnvs();
    vi.unstubAllGlobals();
    vi.resetModules();
  });

  it('preserves the chosen station while hydrating its capabilities and branded title', async () => {
    vi.stubEnv('VITE_BOX_STATION', 'sample-region');
    vi.stubEnv('VITE_BOX_PRODUCT_PROFILE', 'other-region');
    vi.stubEnv('VITE_PRODUCT_NAME', '岭上乡音');
    vi.stubEnv('VITE_PRODUCT_CREDIT', '');
    vi.stubEnv('VITE_PRODUCT_DIALECT', '示例.地方话');
    const request = vi.fn().mockResolvedValue({
      statusCode: 200,
      data: {
        profile: {
          key: 'sample-region',
          name: '服务端名字',
          default_dialect: '其他地区',
          local_tools_dialect: '其他地区',
          enabled_tools: ['quiz', 'unknown', 'quiz'],
          credit: '其他致谢',
        },
        switch_targets: [{ key: 'box', name: '通用站', origin: 'https://shared.example.invalid' }],
      },
    });
    vi.stubGlobal('uni', { request });
    const { loadProductProfile } = await import('@/services/productProfile');
    const profile = await loadProductProfile();
    expect(request).toHaveBeenCalledWith(expect.objectContaining({
      url: expect.stringMatching(/\/site-settings\/product-profile\/sample-region$/),
    }));
    expect(profile).toMatchObject({
      key: 'sample-region', name: '岭上乡音', credit: '',
      default_dialect: '示例.地方话', local_tools_dialect: '示例.地方话',
      enabled_tools: ['quiz'], switchTargets: [],
    });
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
