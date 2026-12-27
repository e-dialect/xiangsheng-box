import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import {
  copyFileSync,
  existsSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  rmSync,
  symlinkSync,
  unlinkSync,
  writeFileSync,
} from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  afterEach, beforeEach, describe, expect, it,
} from 'vitest';

const frontendRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const repoRoot = path.dirname(frontendRoot);
const script = 'scripts/build-station.mjs';
const profilePath = 'profiles/stations.json';
const manifestPath = 'src/manifest.json';
const pagesPath = 'src/pages.json';
const workflowPath = '.github/workflows/build-station.yml';
const synthetic = {
  name: '临时地区',
  dialect: '示例方言',
  credit: '示例署名',
  appid: { test: 'wx0000000000000001', production: 'wx0000000000000002' },
  api: { test: 'https://api.test.example.org', production: 'https://api.example.org' },
  mini_api: { test: 'https://mp-api.test.example.org', production: 'https://mp-api.example.org' },
  h5: { test: 'https://test.example.org/demo', production: 'https://example.org/demo/' },
  icon: 'https://example.org/logo.png',
  separate_mini_api: true,
};

const cleanEnv = Object.fromEntries(Object.entries(process.env).filter(
  ([key]) => !/^(STATION_|REGION_BUILD_|XHS_MINI_APPID$|GITHUB_OUTPUT$)/.test(key),
));

function run(args, env = {}, cwd = frontendRoot) {
  return spawnSync(process.execPath, [script, ...args], {
    cwd,
    encoding: 'utf8',
    env: { ...cleanEnv, ...env },
  });
}

describe('station build CLI validation', () => {
  it('rejects missing and unknown selections before creating build output', () => {
    const missing = run([]);
    expect(missing.status).toBe(2);
    expect(missing.stderr).toContain('A region is required');
    ['unknown', 'constructor', '../pxm', 'pxm\n', 'pxm;bad'].forEach((station) => {
      const unknown = run(['--station', station, '--platform', 'h5', '--env', 'test']);
      expect(unknown.status).toBe(2);
      expect(unknown.stderr).toContain('Unknown station');
    });
    expect(run(['--station', '--list']).status).toBe(2);
  });

  it('rejects unsafe or malformed build identity overrides', () => {
    const invalidApp = run(
      ['--station', 'pxm', '--platform', 'h5', '--env', 'test'],
      { STATION_PXM_MINI_APPID: 'not-an-appid' },
    );
    expect(invalidApp.status).toBe(2);
    expect(invalidApp.stderr).toContain('STATION_PXM_MINI_APPID is missing or invalid');
    const unsafeApi = run(
      ['--station', 'pxm', '--platform', 'h5', '--env', 'test'],
      { STATION_PXM_API_URL: 'http://localhost:8000' },
    );
    expect(unsafeApi.status).toBe(2);
    expect(unsafeApi.stderr).toContain('must be an HTTPS URL');
  });

  it('retains the two shipped configurations and legacy flag syntax', () => {
    const production = run(['--station', 'pxm', '--platform', 'all', '--env', 'production', '--dry-run']);
    expect(production.status, production.stderr).toBe(0);
    expect(JSON.parse(production.stdout)).toMatchObject({
      station: 'pxm',
      api_origin: 'https://api.pxm.example.invalid',
      mini_api_origin: 'https://mp-api.pxm.example.invalid',
    });
    const test = run(['box', '--env', 'test', '--dry-run']);
    expect(test.status, test.stderr).toBe(0);
    expect(JSON.parse(test.stdout)).toMatchObject({
      environment: 'test',
      platforms: ['h5', 'mp-weixin'],
      api_origin: 'https://api.test.example.invalid',
      mini_api_origin: 'https://api.test.example.invalid',
    });
  });

  it('keeps both pxm test API surfaces on the registered test endpoints', () => {
    const args = ['pxm', 'mp-weixin', '--env', 'test', '--dry-run'];
    const baseline = run(args);
    expect(baseline.status, baseline.stderr).toBe(0);
    expect(JSON.parse(baseline.stdout).mini_api_origin).toBe('https://mp-api.pxm.test.example.invalid');
    const wrongEnvironment = run(args, {
      STATION_PXM_MP_API_URL: 'https://MP-API.PXM.example.invalid.:4443',
    });
    expect(wrongEnvironment.status).toBe(2);
    expect(wrongEnvironment.stderr).toContain('host registered only for production');
    [
      { REGION_BUILD_MP_API_URL: 'https://unregistered.example.org' },
      { STATION_PXM_TEST_API_URL: 'https://unregistered.example.org' },
      { STATION_PXM_TEST_H5_BASE: 'https://pxm.test.example.invalid/alternate/' },
    ].forEach((env) => {
      const overridden = run(args, env);
      expect(overridden.status).toBe(2);
      expect(overridden.stderr).toContain(
        'requires the API and H5 endpoints in the station catalog',
      );
    });
  });
});

describe('region added only to a temporary station catalog', () => {
  let root;
  let frontend;
  let profiles;

  beforeEach(() => {
    root = mkdtempSync(path.join(os.tmpdir(), 'xiangsheng-station-test-'));
    frontend = path.join(root, 'frontend');
    [script, profilePath, manifestPath, pagesPath].forEach((file) => {
      const dest = path.join(frontend, file);
      mkdirSync(path.dirname(dest), { recursive: true });
      copyFileSync(path.join(frontendRoot, file), dest);
    });
    mkdirSync(path.dirname(path.join(root, workflowPath)), { recursive: true });
    copyFileSync(path.join(repoRoot, workflowPath), path.join(root, workflowPath));
    profiles = {
      ...JSON.parse(readFileSync(path.join(frontend, profilePath))),
      'sample-region': { ...synthetic },
    };
    writeFileSync(path.join(frontend, profilePath), JSON.stringify(profiles));
  });

  afterEach(() => rmSync(root, { recursive: true, force: true }));

  function runFixture(args, env) {
    return run(args, env, frontend);
  }

  it('rejects a regional build with no dialect scope', () => {
    profiles['sample-region'].dialect = '示例..地区';
    writeFileSync(path.join(frontend, profilePath), JSON.stringify(profiles));
    expect(runFixture(['sample-region', '--dry-run']).status).toBe(2);
  });

  function stubCompiler() {
    const bin = path.join(root, 'bin');
    mkdirSync(bin);
    writeFileSync(path.join(bin, 'yarn'), `#!/usr/bin/env node
const { mkdirSync, readFileSync, writeFileSync } = require('node:fs');
const path = require('node:path');
const { env } = process;
const manifest = JSON.parse(readFileSync('src/manifest.json', 'utf8'));
const pages = JSON.parse(readFileSync('src/pages.json', 'utf8'));
const entry = env.UNI_PLATFORM === 'h5' ? 'index.html' : 'app.json';
mkdirSync(env.UNI_OUTPUT_DIR, { recursive: true });
if (env.UNI_PLATFORM === 'mp-weixin' || env.UNI_PLATFORM === 'mp-xhs') {
  mkdirSync(path.join(env.UNI_OUTPUT_DIR, 'pages/mails'), { recursive: true });
  writeFileSync(path.join(env.UNI_OUTPUT_DIR, 'pages/mails/send.js'), '乡音');
  writeFileSync(path.join(env.UNI_OUTPUT_DIR, 'pages/mails-extra.js'), 'abc');
}
if (env.UNI_PLATFORM === 'h5' && !env.SKIP_ROUTES) {
  writeFileSync(path.join(env.UNI_OUTPUT_DIR, 'app.js'), 'window.__uniRoutes=["/' + pages.pages[0].path + '"]');
}
writeFileSync(path.join(env.UNI_OUTPUT_DIR, entry), env.STUB_H5_ENTRY || JSON.stringify({
  subPackages: pages.subPackages,
  args: process.argv.slice(2),
  appid: manifest['mp-weixin'].appid,
  xhsAppid: manifest['mp-xhs'] && manifest['mp-xhs'].appid,
  base: manifest.h5.router.base,
  publicPath: manifest.h5.publicPath,
  navigationTitle: pages.globalStyle.navigationBarTitleText,
  api: env.VITE_BACKEND_URL,
  station: env.VITE_BOX_STATION,
  profile: env.VITE_BOX_PRODUCT_PROFILE,
  title: env.VITE_PRODUCT_NAME,
  dialect: env.VITE_PRODUCT_DIALECT,
  credit: env.VITE_PRODUCT_CREDIT,
  icon: env.VITE_PRODUCT_ICON,
  website: env.VITE_H5_BASE_URL,
}));
`, { mode: 0o755 });
    return { PATH: [bin, path.dirname(process.execPath), process.env.PATH].join(path.delimiter) };
  }

  it('lists the third region, resolves it with defaults, and syncs the optional dropdown', () => {
    const list = runFixture(['--list']);
    expect(list.status, list.stderr).toBe(0);
    expect(list.stdout).toContain('sample-region\t临时地区');
    const dryRun = runFixture(['sample-region', '--dry-run']);
    expect(dryRun.status, dryRun.stderr).toBe(0);
    expect(JSON.parse(dryRun.stdout)).toMatchObject({
      station: 'sample-region',
      environment: 'production',
      platforms: ['h5', 'mp-weixin'],
      appid: synthetic.appid.production,
    });
    const named = runFixture(['--region', 'sample-region', '--dry-run']);
    expect(named.stdout).toEqual(dryRun.stdout);
    expect(runFixture(['--station', 'pxm', '--region', 'sample-region', '--dry-run']).status).toBe(2);
    const prefix = runFixture(['--station', 'sample-region', '--variable-prefix']);
    expect(prefix.status, prefix.stderr).toBe(0);
    expect(prefix.stdout.trim()).toBe('STATION_SAMPLE_REGION_');
    const sync = runFixture(['--sync-workflow']);
    expect(sync.status, sync.stderr).toBe(0);
    const workflow = readFileSync(path.join(root, workflowPath), 'utf8');
    expect(workflow).toContain('options: ["box", "pxm", "sample-region"]');
    expect(runFixture(['--sync-workflow']).status).toBe(0);
    expect(readFileSync(path.join(root, workflowPath), 'utf8')).toBe(workflow);
    expect(existsSync(path.join(frontend, 'dist'))).toBe(false);
  });

  it('takes endpoint and AppID overrides and applies the catalog mini-program host rule', () => {
    const env = {
      STATION_SAMPLE_REGION_TEST_API_URL: 'https://override.example.org',
      STATION_SAMPLE_REGION_API_URL: 'https://general.example.org',
      STATION_SAMPLE_REGION_MP_API_URL: 'https://override.example.org.:443',
      REGION_BUILD_MINI_APPID: 'wx0000000000000003',
      REGION_BUILD_H5_BASE: 'https://override-web.example.org/path',
    };
    const shared = runFixture(['sample-region', 'mp-weixin', '--env', 'test', '--dry-run'], env);
    expect(shared.status).toBe(2);
    expect(shared.stderr).toContain('requires a separate mini-program API host');
    const h5 = runFixture(['sample-region', 'h5', '--env', 'test', '--dry-run'], env);
    expect(h5.status, h5.stderr).toBe(0);
    expect(JSON.parse(h5.stdout)).toMatchObject({
      appid: 'wx0000000000000003',
      api_origin: 'https://override.example.org',
      h5_base: 'https://override-web.example.org/path/',
      platforms: ['h5'],
    });
    const otherRegion = runFixture(['sample-region', '--env', 'test', '--dry-run'], {
      ...env,
      STATION_SAMPLE_REGION_MP_API_URL: 'https://override-mini.example.org',
    });
    expect(otherRegion.status, otherRegion.stderr).toBe(0);
    expect(JSON.parse(otherRegion.stdout)).toMatchObject({
      api_origin: 'https://override.example.org',
      mini_api_origin: 'https://override-mini.example.org',
      h5_base: 'https://override-web.example.org/path/',
    });
  });

  it('rejects configured hosts from another environment on any platform', () => {
    const crossEnvironment = [
      ['test', { REGION_BUILD_API_URL: synthetic.api.production }],
      ['test', { STATION_SAMPLE_REGION_MP_API_URL: 'https://api.example.invalid' }],
      ['production', { STATION_SAMPLE_REGION_PRODUCTION_H5_BASE: synthetic.h5.test }],
    ];
    crossEnvironment.forEach(([environment, env]) => {
      const result = runFixture(['sample-region', 'h5', '--env', environment, '--dry-run'], env);
      expect(result.status).toBe(2);
      expect(result.stderr).toContain('uses a host registered only for');
    });
    const sameEnvironment = runFixture(['sample-region', 'h5', '--env', 'test', '--dry-run'], {
      STATION_SAMPLE_REGION_TEST_H5_BASE: `${synthetic.h5.test}/custom/`,
    });
    expect(sameEnvironment.status, sameEnvironment.stderr).toBe(0);
    expect(JSON.parse(sameEnvironment.stdout).h5_base).toBe(`${synthetic.h5.test}/custom/`);
  });

  it('stages both checked build commands and exports hashed output and ZIPs', () => {
    const manifestBefore = readFileSync(path.join(frontend, manifestPath), 'utf8');
    const pagesBefore = readFileSync(path.join(frontend, pagesPath), 'utf8');
    const outputFile = path.join(root, 'github-output');
    const env = { ...stubCompiler(), GITHUB_OUTPUT: outputFile };
    const result = runFixture(['sample-region', '--env', 'test'], env);
    expect(result.status, result.stderr).toBe(0);
    const version = JSON.parse(manifestBefore).versionName;
    const exportRel = `dist/exports/sample-region/test/${version}`;
    const output = path.join(frontend, exportRel);
    expect(readFileSync(outputFile, 'utf8')).toBe(
      `region=sample-region\nexport_path=frontend/${exportRel}\n`,
    );
    const provenance = JSON.parse(readFileSync(path.join(output, 'build-manifest.json')));
    expect(provenance).toMatchObject({
      station: 'sample-region',
      version,
      environment: 'test',
      platforms: ['h5', 'mp-weixin'],
      appid: synthetic.appid.test,
      export_path: exportRel,
    });
    const dryRun = runFixture(['sample-region', '--env', 'test', '--dry-run']);
    expect(JSON.parse(dryRun.stdout).export_path).toBe(exportRel);
    [
      ['h5', 'index.html', synthetic.api.test],
      ['mp-weixin', 'app.json', synthetic.mini_api.test],
    ].forEach(([target, entry, api]) => {
      const source = readFileSync(path.join(output, target, entry), 'utf8');
      expect(JSON.parse(source)).toMatchObject({
        args: ['run', `build:${target}:checked`],
        appid: synthetic.appid.test,
        base: '/demo/',
        publicPath: '/demo/',
        navigationTitle: synthetic.name,
        api,
        station: 'sample-region',
        profile: 'sample-region',
        title: synthetic.name,
        credit: synthetic.credit,
        dialect: synthetic.dialect,
        icon: synthetic.icon,
        website: `${synthetic.h5.test}/`,
      });
      expect(provenance.files[target][entry]).toBe(
        createHash('sha256').update(source).digest('hex'),
      );
      if (target === 'mp-weixin') {
        expect(provenance.mini_program_bytes.main).toBe(Buffer.byteLength(source) + 3);
        expect(provenance.mini_program_bytes.subpackages['pages/mails']).toBe(6);
      }
      const archive = spawnSync(
        'unzip',
        ['-p', path.join(output, `${target}.zip`), `${target}/${entry}`],
        { encoding: 'utf8' },
      );
      expect(archive.status, archive.stderr).toBe(0);
      expect(archive.stdout).toBe(source);
    });
    expect(readFileSync(path.join(frontend, manifestPath), 'utf8')).toBe(manifestBefore);
    expect(readFileSync(path.join(frontend, pagesPath), 'utf8')).toBe(pagesBefore);

    const production = runFixture(['sample-region', 'h5'], env);
    expect(production.status, production.stderr).toBe(0);
    const productionRel = `dist/exports/sample-region/${version}`;
    const productionManifest = JSON.parse(
      readFileSync(path.join(frontend, productionRel, 'build-manifest.json')),
    );
    expect(productionManifest).toMatchObject({
      environment: 'production', export_path: productionRel,
    });
    expect(readFileSync(outputFile, 'utf8')).toBe(
      `region=sample-region\nexport_path=frontend/${exportRel}\nregion=sample-region\nexport_path=frontend/${productionRel}\n`,
    );
    expect(JSON.parse(readFileSync(path.join(output, 'build-manifest.json')))).toEqual(provenance);
  });

  it.each([
    '<script src="https://example.invalid/cloud-auth.js"></script>',
    "<script async SRC = '//example.invalid/new.js'></script>",
  ])('rejects a remote script injected into the H5 login shell %s', (html) => {
    const result = runFixture(['sample-region', 'h5'], { ...stubCompiler(), STUB_H5_ENTRY: html });
    expect(result.status).not.toBe(0);
    expect(result.stderr).toContain('Unexpected external script');
  });

  it('rejects a successful compiler output with a blank H5 shell', () => {
    const result = runFixture(['sample-region', 'h5'], { ...stubCompiler(), SKIP_ROUTES: '1' });
    expect(result.status).not.toBe(0);
    expect(result.stderr).toContain('missing the UniApp page router');
  });

  it('rejects unsafe version paths, including trailing line breaks', () => {
    const file = path.join(frontend, manifestPath);
    const manifest = JSON.parse(readFileSync(file, 'utf8'));
    ['../unrelated', '1.0\n'].forEach((value) => {
      writeFileSync(file, JSON.stringify({ ...manifest, versionName: value }));
      const result = runFixture(['sample-region', '--dry-run']);
      expect(result.status).toBe(2);
      expect(result.stderr).toContain('unsafe or missing versionName');
    });
    writeFileSync(file, JSON.stringify({ ...manifest, versionName: 'TEST' }));
    expect(runFixture(['sample-region', '--dry-run']).stderr)
      .toContain('reserved for the test export directory');
    expect(existsSync(path.join(frontend, 'dist'))).toBe(false);
  });

  it('leaves a symlinked export destination and an unrelated same-version directory intact', () => {
    const elsewhere = path.join(root, 'elsewhere');
    mkdirSync(elsewhere);
    const dist = path.join(frontend, 'dist');
    symlinkSync(elsewhere, dist, 'dir');
    const symlink = runFixture(['sample-region', 'h5']);
    expect(symlink.status).not.toBe(0);
    expect(symlink.stderr).toContain('Invalid export directory');
    expect(existsSync(path.join(elsewhere, 'exports'))).toBe(false);
    unlinkSync(dist);
    const { versionName } = JSON.parse(readFileSync(path.join(frontend, manifestPath)));
    const existing = path.join(dist, 'exports', 'sample-region', versionName);
    mkdirSync(existing, { recursive: true });
    writeFileSync(path.join(existing, 'keep.txt'), 'unrelated');
    const collision = runFixture(['sample-region', 'h5'], stubCompiler());
    expect(collision.status).not.toBe(0);
    expect(collision.stderr).toContain('Existing directory is not an export');
    expect(readFileSync(path.join(existing, 'keep.txt'), 'utf8')).toBe('unrelated');
  });

  it('leaves symlinks in both levels of the test export path intact', () => {
    const elsewhere = path.join(root, 'elsewhere');
    mkdirSync(elsewhere);
    writeFileSync(path.join(elsewhere, 'keep.txt'), 'untouched');
    const parent = path.join(frontend, 'dist', 'exports', 'sample-region', 'test');
    mkdirSync(path.dirname(parent), { recursive: true });
    symlinkSync(elsewhere, parent, 'dir');
    const args = ['sample-region', 'h5', '--env', 'test'];
    const unsafeParent = runFixture(args);
    expect(unsafeParent.status).not.toBe(0);
    expect(unsafeParent.stderr).toContain('Invalid export directory');
    unlinkSync(parent);

    const { versionName } = JSON.parse(readFileSync(path.join(frontend, manifestPath)));
    mkdirSync(parent);
    const destination = path.join(parent, versionName);
    symlinkSync(elsewhere, destination, 'dir');
    const unsafeDestination = runFixture(args, stubCompiler());
    expect(unsafeDestination.status).not.toBe(0);
    expect(unsafeDestination.stderr).toContain('Existing directory is not an export');
    expect(readFileSync(path.join(destination, 'keep.txt'), 'utf8')).toBe('untouched');
    expect(existsSync(path.join(elsewhere, 'build-manifest.json'))).toBe(false);
  });

  it('preserves a legacy test export still at the production path', () => {
    const { versionName } = JSON.parse(readFileSync(path.join(frontend, manifestPath)));
    const legacy = path.join(frontend, 'dist', 'exports', 'sample-region', versionName);
    mkdirSync(legacy, { recursive: true });
    const manifest = JSON.stringify({
      station: 'sample-region', environment: 'test', version: versionName,
    });
    writeFileSync(path.join(legacy, 'build-manifest.json'), manifest);
    const production = runFixture(['sample-region', 'h5'], stubCompiler());
    expect(production.status).not.toBe(0);
    expect(production.stderr).toContain('Existing directory is not an export');
    expect(readFileSync(path.join(legacy, 'build-manifest.json'), 'utf8')).toBe(manifest);
  });

  it('refuses XHS exports without an independent gateway bound in the shared catalog', () => {
    const env = { XHS_MINI_APPID: '65f1a2b3c4d5e6f7a8b9c0d1' };
    ['mp-xhs', 'h5,mp-weixin,mp-xhs'].forEach((targets) => {
      const result = runFixture(['pxm', targets, '--env', 'test', '--dry-run'], env);
      expect(result.status, result.stdout).toBe(2);
      expect(result.stderr).toContain('xhs_api');
    });
    [synthetic.api.test, synthetic.mini_api.test, synthetic.h5.test,
      'https://mp-api.pxm.test.example.invalid', 'https://unrelated.test:8443'].forEach((host) => {
      profiles['sample-region'].xhs_api = { test: host };
      writeFileSync(path.join(frontend, profilePath), JSON.stringify(profiles));
      const result = runFixture(['sample-region', 'mp-xhs', '--env', 'test', '--dry-run'], env);
      expect(result.status, host).toBe(2);
    });
    expect(existsSync(path.join(frontend, 'dist'))).toBe(false);
  });

  it('validates Xiaohongshu AppIDs, routes mp-xhs to its dedicated API, and exports budgets', () => {
    expect(runFixture(['sample-region', '--platform', 'mp-xhs', '--dry-run']).status).toBe(2);
    ['touristappid', 'placeholder', '__UNI__0000000', 'wx0000000000000001', 'todo', '   ']
      .forEach((bad) => {
        const rejected = runFixture(['sample-region', '--platform', 'mp-xhs', '--dry-run'], {
          STATION_SAMPLE_REGION_XHS_APPID: bad,
        });
        expect(rejected.status).toBe(2);
        expect(rejected.stderr).toContain('STATION_SAMPLE_REGION_XHS_APPID is missing or invalid');
      });
    expect(runFixture(['sample-region', '--platform', 'mp-xhs,mp-xhs', '--dry-run'], {
      XHS_MINI_APPID: '65f1a2b3c4d5e6f7a8b9c0d1',
    }).status).toBe(2);

    const xhsApi = 'https://xhs-api.test.example.org';
    profiles['sample-region'].xhs_api = { test: xhsApi };
    writeFileSync(path.join(frontend, profilePath), JSON.stringify(profiles));
    const xhsDryArgs = ['sample-region', '--platform', 'mp-xhs', '--env', 'test', '--dry-run'];
    const sharedHost = runFixture(xhsDryArgs, {
      XHS_MINI_APPID: '65f1a2b3c4d5e6f7a8b9c0d1',
      STATION_SAMPLE_REGION_MP_API_URL: synthetic.api.test,
    });
    expect(sharedHost.status).toBe(2);
    expect(sharedHost.stderr).toContain('requires a separate mini-program API host');

    const xhsDryRun = runFixture(xhsDryArgs, {
      XHS_MINI_APPID: '65f1a2b3c4d5e6f7a8b9c0d1',
      REGION_BUILD_XHS_APPID: '',
    });
    expect(xhsDryRun.status, xhsDryRun.stderr).toBe(0);
    expect(JSON.parse(xhsDryRun.stdout)).toMatchObject({
      station: 'sample-region',
      environment: 'test',
      platforms: ['mp-xhs'],
      xhs_appid: '65f1a2b3c4d5e6f7a8b9c0d1',
      xhs_api_origin: xhsApi,
      api_origin: synthetic.api.test,
      mini_api_origin: synthetic.mini_api.test,
    });

    profiles['sample-region'].xhs_appid = {
      test: 'xhs_catalog_test_01',
      production: 'xhs_catalog_prod_01',
    };
    writeFileSync(path.join(frontend, profilePath), JSON.stringify(profiles));

    const env = {
      ...stubCompiler(),
      STATION_SAMPLE_REGION_XHS_APPID: '65f1a2b3c4d5e6f7a8b9c0d9',
    };
    const exported = runFixture(['sample-region', '--platform', 'mp-xhs', '--env', 'test'], env);
    expect(exported.status, exported.stderr).toBe(0);

    const { versionName } = JSON.parse(readFileSync(path.join(frontend, manifestPath), 'utf8'));
    const output = path.join(frontend, 'dist', 'exports', 'sample-region', 'test', versionName);
    const provenance = JSON.parse(readFileSync(path.join(output, 'build-manifest.json'), 'utf8'));
    const appJsonRaw = readFileSync(path.join(output, 'mp-xhs', 'app.json'), 'utf8');
    expect(JSON.parse(appJsonRaw)).toMatchObject({
      args: ['run', 'build:mp-xhs:checked'],
      xhsAppid: '65f1a2b3c4d5e6f7a8b9c0d9',
      api: xhsApi,
      station: 'sample-region',
    });
    expect(provenance).toMatchObject({
      platforms: ['mp-xhs'],
      xhs_appid: '65f1a2b3c4d5e6f7a8b9c0d9',
    });
    expect(provenance.mini_program_bytes).toEqual({
      main: Buffer.byteLength(appJsonRaw) + 3,
      subpackages: expect.objectContaining({ 'pages/mails': 6 }),
    });
    expect(provenance.xhs_mini_program_bytes).toEqual(provenance.mini_program_bytes);
    const archive = spawnSync('unzip', ['-p', path.join(output, 'mp-xhs.zip'), 'mp-xhs/app.json'], {
      encoding: 'utf8',
    });
    expect(archive.status, archive.stderr).toBe(0);
    expect(archive.stdout).toBe(appJsonRaw);

    const workflow = readFileSync(path.join(root, workflowPath), 'utf8');
    expect(workflow).toContain('mp-xhs');
    expect(workflow).toContain('REGION_BUILD_XHS_APPID');
  });
});
