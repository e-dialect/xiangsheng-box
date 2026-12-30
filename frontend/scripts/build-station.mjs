/* eslint-disable no-await-in-loop, no-restricted-syntax */
import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync } from 'node:fs';
import {
  appendFile,
  cp,
  lstat,
  mkdir,
  mkdtemp,
  readFile,
  readdir,
  realpath,
  rename,
  rm,
  symlink,
  writeFile,
} from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const frontendRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const repoRoot = path.resolve(frontendRoot, '..');
const profilePath = path.join(frontendRoot, 'profiles', 'stations.json');
const workflowPath = path.join(repoRoot, '.github', 'workflows', 'build-station.yml');
const stationId = /^[a-z][a-z0-9-]{0,39}(?![\s\S])/;
const versionId = /^[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}(?![\s\S])/;
const defaultPlatforms = ['h5', 'mp-weixin'];
const supportedPlatforms = ['h5', 'mp-weixin', 'mp-xhs'];
const environments = ['test', 'production'];
const placeholderXhsAppid = new RegExp(
  '^(?:touristappid|__uni__.*|wx[a-f0-9]{16}|todo|tbd|none|null|undefined'
  + '|placeholder|changeme|example|dummy|test|your[-_]?app[-_]?id|xhs[-_]?0+|0+)$',
  'i',
);
const usage = [
  'Usage: yarn build:region <region> [h5|mp-weixin|mp-xhs|all] [--env test|production] [--dry-run]',
  '       yarn build:region --region <region> [--platform h5|mp-weixin|mp-xhs|all] [--env test|production]',
  '       yarn build:station --station <region> [--platform h5|mp-weixin|mp-xhs|all] [--env test|production]',
  '       yarn build:region --list | --sync-workflow',
].join('\n');

function fail(message) {
  process.stderr.write(`[build-station] ${message}\n${usage}\n`);
  process.exit(2);
}

function validXhsAppid(value) {
  return typeof value === 'string'
    && /^[A-Za-z0-9][A-Za-z0-9_-]{3,63}(?![\s\S])/.test(value)
    && !placeholderXhsAppid.test(value);
}

function validOptionalAppidConfig(value) {
  return value === undefined
    || typeof value === 'string'
    || (Boolean(value) && typeof value === 'object' && !Array.isArray(value)
      && Object.entries(value).every(([key, item]) => (
        environments.includes(key) && typeof item === 'string'
      )));
}

function resolveTargets(rawPlatform) {
  if (rawPlatform === 'all') return [...defaultPlatforms];
  const parts = String(rawPlatform).split(',');
  if (!parts.length || new Set(parts).size !== parts.length
    || parts.some((item) => !supportedPlatforms.includes(item))) {
    fail(`Unsupported platform: ${rawPlatform}`);
  }
  return parts;
}

function argsMap(argv) {
  const result = Object.create(null);
  for (let index = 0; index < argv.length; index += 1) {
    const arg = argv[index];
    if (['--list', '--sync-workflow', '--help', '--dry-run', '--variable-prefix'].includes(arg)) {
      if (result[arg]) fail(`Duplicate argument: ${arg}`);
      result[arg] = true;
    } else if (['--region', '--station', '--platform', '--env'].includes(arg)) {
      const key = arg === '--region' ? 'station' : arg.slice(2);
      if (result[key] || !argv[index + 1] || argv[index + 1].startsWith('-')) fail(`Invalid argument: ${arg}`);
      result[key] = argv[index + 1];
      index += 1;
    } else {
      if (arg.startsWith('-') || (result.station && result.platform)) fail(`Invalid argument: ${arg}`);
      result[result.station ? 'platform' : 'station'] = arg;
    }
  }
  return result;
}

function httpsUrl(value, label) {
  if (typeof value !== 'string') fail(`${label} must be an absolute HTTPS URL`);
  let url;
  try { url = new URL(value); } catch { fail(`${label} must be an absolute HTTPS URL`); }
  if (!/^https:\/\//i.test(value) || url.username || url.password || /[?#]/.test(value)) {
    fail(`${label} must be an HTTPS URL without credentials, query, or fragment`);
  }
  return url;
}

function baseUrl(url) {
  const normalized = new URL(url.href);
  normalized.pathname = `${normalized.pathname.replace(/\/+$/, '')}/`;
  return normalized.href;
}

function hostname(url) {
  return url.hostname.replace(/\.+$/, '');
}

function registeredHosts(profiles, environment) {
  const hosts = new Set();
  const xhsHosts = new Set();
  for (const [station, profile] of Object.entries(profiles)) {
    for (const field of ['api', 'mini_api', 'h5']) {
      const value = profile[field]?.[environment];
      if (value !== undefined) hosts.add(hostname(httpsUrl(value, `${station}.${field}.${environment}`)));
    }
    const raw = profile.xhs_api?.[environment];
    if (raw !== undefined) {
      const host = hostname(httpsUrl(raw, `${station}.xhs_api.${environment}`));
      const label = /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/;
      if ((raw !== `https://${host}` && raw !== `https://${host}/`)
        || host.length > 253 || host.split('.').some((part) => !label.test(part))
        || xhsHosts.has(host)) {
        fail(`${station}.xhs_api requires a unique HTTPS host without port or path`);
      }
      xhsHosts.add(host);
    }
  }
  for (const host of xhsHosts) {
    if (hosts.has(host)) fail(`xhs_api conflicts with a registered web or WeChat host: ${host}`);
  }
  return { hosts, xhsHosts };
}

function gitValue(args, fallback = 'unknown') {
  if (!existsSync(path.join(repoRoot, '.git'))) return fallback;
  const result = spawnSync('git', args, { cwd: repoRoot, encoding: 'utf8' });
  return result.status === 0 ? result.stdout.trim() : fallback;
}

async function readJson(file) {
  return JSON.parse(await readFile(file, 'utf8'));
}

async function pathInfo(file) {
  try {
    return await lstat(file);
  } catch (error) {
    if (error.code !== 'ENOENT') throw error;
    return null;
  }
}

async function exportDirectory(segments) {
  let dir = frontendRoot;
  for (const segment of segments) {
    dir = path.join(dir, segment);
    await mkdir(dir).catch((error) => {
      if (error.code !== 'EEXIST') throw error;
    });
    if (!(await lstat(dir)).isDirectory()) throw new Error(`Invalid export directory: ${dir}`);
  }
  return dir;
}

async function hashTree(root, sizes) {
  const result = Object.create(null);
  async function visit(dir) {
    const entries = (await readdir(dir, { withFileTypes: true }))
      .sort((a, b) => a.name.localeCompare(b.name));
    for (const entry of entries) {
      const full = path.join(dir, entry.name);
      const relative = path.relative(root, full).split(path.sep).join('/');
      if (entry.isDirectory()) await visit(full);
      else if (entry.isFile()) {
        const contents = await readFile(full);
        result[relative] = createHash('sha256').update(contents).digest('hex');
        sizes.set(relative, contents.length);
      } else throw new Error(`Unexpected build output type: ${relative}`);
    }
  }
  await visit(root);
  return result;
}

// Measure the actual compiler output for each station, not the source tree or
// the compressed ZIP. The WeChat development tools report the final upload size.
function packageBytes(app, sizes) {
  const packages = app.subPackages || app.subpackages || [];
  const roots = packages.map(({ root }) => root.replace(/\/+$/, ''));
  const subpackages = Object.fromEntries(roots.map((root) => [root, 0]));
  let main = 0;
  for (const [file, bytes] of sizes) {
    const match = roots.find((root) => file.startsWith(`${root}/`));
    if (match) subpackages[match] += bytes;
    else main += bytes;
  }
  return { main, subpackages };
}

const options = argsMap(process.argv.slice(2));
if (options['--help']) {
  process.stdout.write(`${usage}\n`);
  process.exit(0);
}
const profiles = await readJson(profilePath);
if (!profiles || typeof profiles !== 'object' || Array.isArray(profiles)) fail('Invalid station profile catalog');
const stations = Object.keys(profiles).sort();
for (const id of stations) {
  const {
    name,
    dialect,
    separate_mini_api: separateMiniApi,
    fixed_endpoints: fixedEndpoints,
    xhs_appid: xhsAppidConfig,
  } = profiles[id] || {};
  if (!stationId.test(id) || typeof name !== 'string' || !name.trim()
    || (id !== 'box' && (typeof dialect !== 'string' || dialect.split('.').some((part) => !part || part !== part.trim())))
    || (separateMiniApi !== undefined && typeof separateMiniApi !== 'boolean')
    || !validOptionalAppidConfig(xhsAppidConfig)
    || (fixedEndpoints !== undefined && (!Array.isArray(fixedEndpoints)
      || fixedEndpoints.some((value) => !environments.includes(value))))) {
    fail(`Invalid station profile: ${JSON.stringify(id)}`);
  }
}
if (!stations.length) fail('The station profile catalog is empty');
if (options['--list'] || options['--sync-workflow']) {
  if (Object.keys(options).length !== 1) fail('--list and --sync-workflow are standalone commands');
  if (options['--list']) {
    for (const id of stations) process.stdout.write(`${id}\t${profiles[id].name}\n`);
  } else {
    const workflow = await readFile(workflowPath, 'utf8');
    const marker = /^\s{8}options: \[[^\r\n]*\] # Generated from frontend\/profiles\/stations\.json$/gm;
    if ([...workflow.matchAll(marker)].length !== 1) {
      fail('Missing or duplicate station choice marker in workflow');
    }
    const choices = stations.map((id) => JSON.stringify(id)).join(', ');
    const replacement = `        options: [${choices}] # Generated from frontend/profiles/stations.json`;
    const updated = workflow.replace(marker, replacement);
    if (updated !== workflow) await writeFile(workflowPath, updated);
  }
  process.exit(0);
}

const { station } = options;
const platform = options.platform || 'all';
const environment = options.env || 'production';
if (!station) fail('A region is required');
if (!stationId.test(station) || !Object.hasOwn(profiles, station)) fail(`Unknown station: ${JSON.stringify(station)}`);
const targets = resolveTargets(platform);
if (!environments.includes(environment)) fail(`Unsupported env: ${environment}`);

const profile = profiles[station];
const envPrefix = `STATION_${station.toUpperCase().replaceAll('-', '_')}_`;
if (options['--variable-prefix']) {
  process.stdout.write(`${envPrefix}\n`);
  process.exit(0);
}

function setting(name, fallback) {
  return process.env[`${envPrefix}${environment.toUpperCase()}_${name}`]
    || process.env[`${envPrefix}${name}`]
    || process.env[`REGION_BUILD_${name}`]
    || fallback;
}

const appid = setting('MINI_APPID', profile.appid?.[environment] || profile.appid);
if (typeof appid !== 'string' || !/^wx[a-f0-9]{16}(?![\s\S])/.test(appid)) fail(`${envPrefix}MINI_APPID is missing or invalid`);
const rawEnvXhsValues = [
  process.env[`${envPrefix}${environment.toUpperCase()}_XHS_APPID`],
  process.env[`${envPrefix}XHS_APPID`],
  process.env[`${envPrefix}${environment.toUpperCase()}_XHS_MINI_APPID`],
  process.env[`${envPrefix}XHS_MINI_APPID`],
  process.env.REGION_BUILD_XHS_APPID,
  process.env.XHS_MINI_APPID,
];
const envXhsAppid = rawEnvXhsValues.find((val) => typeof val === 'string' && val.length > 0);
const configuredXhsAppid = typeof profile.xhs_appid === 'object' && profile.xhs_appid !== null
  ? profile.xhs_appid[environment]
  : profile.xhs_appid;
const xhsAppid = envXhsAppid || configuredXhsAppid || '';
if ((targets.includes('mp-xhs') || Boolean(xhsAppid)) && !validXhsAppid(xhsAppid)) {
  fail(`${envPrefix}XHS_APPID is missing or invalid`);
}
const api = httpsUrl(setting('API_URL', profile.api?.[environment]), `${envPrefix}API_URL`);
const miniApi = httpsUrl(setting('MP_API_URL', profile.mini_api?.[environment] || api.origin), `${envPrefix}MP_API_URL`);
const h5 = httpsUrl(setting('H5_BASE', profile.h5?.[environment]), `${envPrefix}H5_BASE`);
const h5BaseUrl = baseUrl(h5);
const otherEnvironment = environments.find((value) => value !== environment);
const currentHosts = registeredHosts(profiles, environment);
const otherHosts = registeredHosts(profiles, otherEnvironment);
for (const [name, url] of [['API_URL', api], ['MP_API_URL', miniApi], ['H5_BASE', h5]]) {
  const host = hostname(url);
  if (currentHosts.xhsHosts.has(host) || otherHosts.xhsHosts.has(host)) {
    fail(`${envPrefix}${name} conflicts with an xhs_api host`);
  }
  if (otherHosts.hosts.has(host) && !currentHosts.hosts.has(host)) {
    fail(`${envPrefix}${name} uses a host registered only for ${otherEnvironment}`);
  }
}
if (profile.fixed_endpoints?.includes(environment)) {
  const configuredApi = httpsUrl(profile.api?.[environment], `${station}.api.${environment}`);
  const configuredMini = httpsUrl(profile.mini_api?.[environment] || configuredApi.origin, `${station}.mini_api.${environment}`);
  const configuredH5 = httpsUrl(profile.h5?.[environment], `${station}.h5.${environment}`);
  if (api.origin !== configuredApi.origin || miniApi.origin !== configuredMini.origin
    || h5BaseUrl !== baseUrl(configuredH5)) {
    fail(`${station} ${environment} requires the API and H5 endpoints in the station catalog`);
  }
}
const hasMiniTarget = targets.some((target) => target === 'mp-weixin' || target === 'mp-xhs');
if (profile.separate_mini_api && hasMiniTarget
  && hostname(miniApi) === hostname(api)) {
  fail(`${station} requires a separate mini-program API host`);
}
// Django pins mini_api to WeChat. XHS needs its own registry-bound host;
// an environment override or a client platform header cannot establish that binding.
let xhsApi;
if (targets.includes('mp-xhs')) {
  const raw = profile.xhs_api?.[environment];
  if (!raw) fail(`${station}.xhs_api.${environment} is required for mp-xhs exports`);
  xhsApi = httpsUrl(raw, `${station}.xhs_api.${environment}`);
  if (otherHosts.hosts.has(hostname(xhsApi))) fail('xhs_api conflicts with another environment');
}
const apiOrigins = { h5: api.origin, 'mp-weixin': miniApi.origin, 'mp-xhs': xhsApi?.origin };
const h5BasePath = new URL(h5BaseUrl).pathname;
const title = setting('TITLE', profile.name);
if (typeof title !== 'string' || !title.trim()) fail(`${envPrefix}TITLE must not be empty`);
const icon = setting('ICON', profile.icon || '');
const { versionName: version } = await readJson(path.join(frontendRoot, 'src/manifest.json'));
if (typeof version !== 'string' || !versionId.test(version) || version.endsWith('.')) {
  fail('src/manifest.json has an unsafe or missing versionName');
}
if (environment === 'production' && version.toLowerCase() === 'test') {
  fail('The version name test is reserved for the test export directory');
}
const exportSegments = ['dist', 'exports', station, ...(environment === 'test' ? ['test'] : [])];
const exportPath = path.posix.join(...exportSegments, version);
const buildIdentity = {
  schema_version: 1,
  station,
  title,
  dialect: profile.dialect || '',
  environment,
  version,
  platforms: targets,
  appid,
  ...(xhsApi ? { xhs_appid: xhsAppid, xhs_api_origin: xhsApi.origin } : {}),
  api_origin: api.origin,
  mini_api_origin: miniApi.origin,
  h5_base: h5BaseUrl,
  export_path: exportPath,
};
if (options['--dry-run']) {
  process.stdout.write(`${JSON.stringify(buildIdentity, null, 2)}\n`);
  process.exit(0);
}

const exportParent = await exportDirectory(exportSegments);
if (environment === 'test' && await pathInfo(path.join(exportParent, 'build-manifest.json'))) {
  throw new Error(`Invalid test export directory: ${exportParent} contains a previous export`);
}
const exportRoot = path.join(frontendRoot, exportPath);
const workRoot = await mkdtemp(path.join(exportParent, `.${version}-stage-`));
const stagedExportRoot = path.join(workRoot, 'export');
const backupRoot = path.join(workRoot, 'previous');
let preserveBackup = false;
let tempRoot;

try {
  // UniApp matches its main module by absolute path. Keep UNI_INPUT_DIR
  // canonical even on systems where the OS temp directory is a symlink.
  tempRoot = await mkdtemp(path.join(await realpath(os.tmpdir()), 'xiangsheng-station-'));
  const tempFrontend = path.join(tempRoot, 'frontend');
  await cp(frontendRoot, tempFrontend, {
    recursive: true,
    filter(source) {
      const relative = path.relative(frontendRoot, source);
      if (!relative) return true;
      const first = relative.split(path.sep)[0];
      const excluded = [
        'node_modules', 'dist', 'output', 'test-results', 'playwright-report', '.env', '.env.local',
      ];
      return !first.startsWith('.env') && !excluded.includes(first);
    },
  });
  await symlink(path.join(frontendRoot, 'node_modules'), path.join(tempFrontend, 'node_modules'), 'dir');
  const sourceDir = path.join(tempFrontend, 'src');
  const manifestFile = path.join(sourceDir, 'manifest.json');
  const pagesFile = path.join(sourceDir, 'pages.json');
  if (!(await lstat(sourceDir)).isDirectory()
    || !(await lstat(manifestFile)).isFile()
    || !(await lstat(pagesFile)).isFile()) {
    throw new Error('Expected ordinary source manifests in the temporary frontend');
  }
  const manifest = await readJson(manifestFile);
  manifest.name = title;
  manifest['mp-weixin'].appid = appid;
  if (targets.includes('mp-xhs')) {
    manifest['mp-xhs'] = { ...(manifest['mp-xhs'] || {}), appid: xhsAppid };
  }
  manifest['app-plus'].distribute.sdkConfigs.oauth.weixin.appid = appid;
  manifest.h5.title = title;
  manifest.h5.router.base = h5BasePath;
  manifest.h5.publicPath = h5BasePath;
  await writeFile(manifestFile, `${JSON.stringify(manifest, null, 2)}\n`);
  const pages = await readJson(pagesFile);
  pages.globalStyle = { ...(pages.globalStyle || {}), navigationBarTitleText: title };
  await writeFile(pagesFile, `${JSON.stringify(pages, null, 2)}\n`);

  await mkdir(stagedExportRoot);
  const files = {};
  let miniProgramBytes;
  let xhsMiniProgramBytes;
  for (const target of targets) {
    const built = path.join(tempFrontend, 'dist', 'build', target);
    const env = {
      ...process.env,
      NODE_ENV: 'production',
      CI: 'true',
      UNI_PLATFORM: target,
      UNI_INPUT_DIR: sourceDir,
      MODE: environment,
      PREVIEW_BASE: h5BasePath,
      VITE_BACKEND_URL: apiOrigins[target],
      VITE_BOX_STATION: station,
      VITE_BOX_PRODUCT_PROFILE: station,
      VITE_PRODUCT_NAME: title,
      VITE_PRODUCT_CREDIT: profile.credit || '',
      VITE_PRODUCT_DIALECT: profile.dialect || '',
      VITE_H5_BASE_URL: h5BaseUrl,
      VITE_STATION_ICON: icon,
      VITE_PRODUCT_ICON: icon,
      UNI_OUTPUT_DIR: built,
    };
    const script = `build:${target}:checked`;
    const result = spawnSync(
      'yarn',
      ['run', script],
      {
        cwd: tempFrontend, env, encoding: 'utf8', stdio: 'inherit',
      },
    );
    if (result.error) throw result.error;
    if (result.status !== 0) throw new Error(`${script} failed with exit code ${result.status}`);
    const entry = path.join(built, target === 'h5' ? 'index.html' : 'app.json');
    if (!(await pathInfo(built))?.isDirectory() || !(await pathInfo(entry))?.isFile()) {
      throw new Error(`Expected build entry point missing: ${entry}`);
    }
    const staged = path.join(stagedExportRoot, target);
    await cp(built, staged, { recursive: true });
    const sizes = new Map();
    files[target] = await hashTree(staged, sizes);
    if (target === 'mp-weixin') {
      miniProgramBytes = packageBytes(await readJson(entry), sizes);
      process.stdout.write(`[build-station] mini program bytes ${JSON.stringify(miniProgramBytes)}\n`);
    } else if (target === 'mp-xhs') {
      xhsMiniProgramBytes = packageBytes(await readJson(entry), sizes);
      process.stdout.write(`[build-station] mp-xhs mini program bytes ${JSON.stringify(xhsMiniProgramBytes)}\n`);
    }
    if (target === 'h5') {
      // Recheck the actual entry after all compiler plugins have finished.
      const html = await readFile(entry, 'utf8');
      if (/<script\b[^>]*\ssrc\s*=\s*["']?\s*(?:https?:)?\/\//i.test(html)) {
        throw new Error('Unexpected external script in the H5 login shell');
      }
      // Compilers may exit successfully with an index.html but no page router.
      const chunks = Object.keys(files[target]).filter((file) => file.endsWith('.js'));
      let foundRoutes = false;
      for (const file of chunks) {
        const js = await readFile(path.join(staged, file), 'utf8');
        if (js.includes('__uniRoutes') && js.includes(pages.pages[0].path)) {
          foundRoutes = true;
          break;
        }
      }
      if (!foundRoutes) throw new Error('H5 build is missing the UniApp page router');
    }
    const zipFile = path.join(stagedExportRoot, `${target}.zip`);
    const archive = spawnSync('zip', ['-qr', zipFile, target], { cwd: stagedExportRoot, encoding: 'utf8' });
    if (archive.error || archive.status !== 0) throw archive.error || new Error(`zip failed for ${target}`);
    const verify = spawnSync('unzip', ['-tq', zipFile], { cwd: stagedExportRoot, encoding: 'utf8' });
    if (verify.error || verify.status !== 0) throw verify.error || new Error(`ZIP verification failed for ${target}`);
  }

  const buildManifest = {
    ...buildIdentity,
    git_commit: gitValue(['rev-parse', 'HEAD']),
    git_dirty: existsSync(path.join(repoRoot, '.git'))
      ? Boolean(gitValue(['status', '--porcelain', '--', '.', ':(exclude).playwright-cli/'], '')) : null,
    built_at: new Date().toISOString(),
    ...(miniProgramBytes || xhsMiniProgramBytes
      ? { mini_program_bytes: miniProgramBytes || xhsMiniProgramBytes }
      : {}),
    ...(xhsMiniProgramBytes ? { xhs_mini_program_bytes: xhsMiniProgramBytes } : {}),
    files,
  };
  await writeFile(
    path.join(stagedExportRoot, 'build-manifest.json'),
    `${JSON.stringify(buildManifest, null, 2)}\n`,
  );

  const lockPath = path.join(exportParent, `.${version.toLowerCase()}-lock`);
  await mkdir(lockPath);
  try {
    const previous = await pathInfo(exportRoot);
    if (previous) {
      const previousManifestPath = path.join(exportRoot, 'build-manifest.json');
      const hasManifestFile = previous.isDirectory()
        && (await pathInfo(previousManifestPath))?.isFile();
      const previousManifest = hasManifestFile ? await readJson(previousManifestPath) : null;
      if (previousManifest?.station !== station || previousManifest?.version !== version
        || previousManifest?.environment !== environment) {
        throw new Error(
          `Existing directory is not an export for ${station}/${environment}/${version}: ${exportRoot}`,
        );
      }
      await rename(exportRoot, backupRoot);
    }
    try {
      await rename(stagedExportRoot, exportRoot);
    } catch (error) {
      if (previous) {
        preserveBackup = true;
        await rename(backupRoot, exportRoot).catch((restoreError) => {
          throw new Error(
            `Cannot restore ${exportRoot}; previous export retained at ${backupRoot}`,
            { cause: restoreError },
          );
        });
        preserveBackup = false;
      }
      throw error;
    }
  } finally {
    await rm(lockPath, { recursive: true, force: true });
  }

  if (process.env.GITHUB_OUTPUT) {
    await appendFile(process.env.GITHUB_OUTPUT, `region=${station}\nexport_path=frontend/${exportPath}\n`);
  }
  process.stdout.write(`[build-station] exported ${station}/${version} (${targets.join(', ')}) to ${exportRoot}\n`);
} finally {
  if (tempRoot) await rm(tempRoot, { recursive: true, force: true });
  if (!preserveBackup) await rm(workRoot, { recursive: true, force: true });
}
