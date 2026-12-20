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
      key: 'sample-region',
      name: '岭上乡音',
      credit: '',
      default_dialect: '示例.地方话',
      local_tools_dialect: '示例.地方话',
      enabled_tools: ['quiz'],
      switchTargets: [],
    });
  });

  it('applies an authorized publication on the next load inside the compiled scope', async () => {
    vi.stubEnv('VITE_BOX_STATION', 'sample-region');
    vi.stubEnv('VITE_PRODUCT_NAME', '构建时名称');
    vi.stubEnv('VITE_PRODUCT_CREDIT', '构建时署名');
    vi.stubEnv('VITE_PRODUCT_DIALECT', '示例.地方话');
    const profile = {
      key: 'sample-region',
      version: 23,
      name: '山间乡音',
      credit: '',
      default_dialect: '示例.地方话.北片',
      local_tools_dialect: '示例.地方话外',
      enabled_tools: [],
      home_sections: ['tools'],
    };
    vi.stubGlobal('uni', { request: vi.fn().mockResolvedValue({ statusCode: 200, data: { profile } }) });
    const { loadProductProfile } = await import('@/services/productProfile');
    expect(await loadProductProfile()).toMatchObject({
      ...profile, local_tools_dialect: '示例.地方话.北片', switchTargets: [],
    });
  });

  it('reloads published and restored profiles only on a new app lifetime', async () => {
    vi.stubEnv('VITE_BOX_STATION', 'sample-region');
    vi.stubEnv('VITE_PRODUCT_DIALECT', '示例.地方话');
    const original = { key: 'sample-region', name: '山间乡音', version: 7 };
    const published = { ...original, name: '山间新声', version: 8 };
    const edited = { ...original, name: '山间再会', version: 9 };
    let live = original;
    const request = vi.fn(async () => ({ statusCode: 200, data: { profile: live } }));
    vi.stubGlobal('uni', { request });
    const first = await import('@/services/productProfile');
    expect(await first.loadProductProfile()).toMatchObject(original);
    live = published;
    expect(await first.loadProductProfile()).toMatchObject(original);
    vi.resetModules();
    const second = await import('@/services/productProfile');
    expect(await second.loadProductProfile()).toMatchObject(published);
    live = original;
    expect(await second.loadProductProfile()).toMatchObject(published);
    vi.resetModules();
    const third = await import('@/services/productProfile');
    expect(await third.loadProductProfile()).toMatchObject(original);
    live = edited;
    expect(await third.loadProductProfile()).toMatchObject(original);
    vi.resetModules();
    const fourth = await import('@/services/productProfile');
    expect(await fourth.loadProductProfile()).toMatchObject(edited);
    expect(request).toHaveBeenCalledTimes(4);
  });

  it.each([null, { key: 'another', version: 21, name: '其他站' }])(
    'retains the build fallback when the profile is missing or belongs to another station',
    async (profile) => {
      vi.stubEnv('VITE_BOX_STATION', 'sample-region');
      vi.stubEnv('VITE_PRODUCT_NAME', '构建时名称');
      vi.stubEnv('VITE_PRODUCT_CREDIT', '原署名');
      vi.stubGlobal('uni', { request: vi.fn().mockResolvedValue({ statusCode: 200, data: { profile } }) });
      const { loadProductProfile } = await import('@/services/productProfile');
      expect(await loadProductProfile()).toMatchObject({
        key: 'sample-region', name: '构建时名称', credit: '原署名', version: null,
      });
    },
  );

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
