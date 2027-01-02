// Yarn Classic fetches absolute tarball URLs from yarn.lock even with --registry.
// Install from a private projection without editing the checkout or package hashes.
import { spawnSync } from 'node:child_process';
import { copyFileSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join, resolve } from 'node:path';

const mode = process.env.BOX_BUILD_MIRROR ?? 'official';
if (!['official', 'cn'].includes(mode)) {
  throw new Error('BOX_BUILD_MIRROR must be official or cn');
}
const registry = mode === 'cn' ? 'https://registry.npmmirror.com' : 'https://registry.npmjs.org';
const lock = readFileSync('yarn.lock', 'utf8');
const tarball = /^  resolved "https:\/\/registry\.(?:npmjs\.org|yarnpkg\.com|npmmirror\.com)(\/[^"]+)"$/;
let count = 0;
const projected = lock.replace(/^[ \t]*resolved[ \t]+.*$/gm, (line) => {
  const match = tarball.exec(line);
  if (!match) throw new Error('Unexpected yarn.lock source, review before installing');
  count += 1;
  return '  resolved "' + registry + match[1] + '"';
});
// A global line count cannot detect one package borrowing another's integrity.
// Yarn v1 top-level selectors are unindented; nested dependency keys are not.
const entries = lock.split(/\n(?=[^\s#])/).filter(block => /^[^\s#].*:\r?$/m.test(block));
if (!count || entries.length !== count || entries.some(block =>
  (block.match(/^  resolved /gm) || []).length !== 1 ||
  (block.match(/^  integrity sha512-/gm) || []).length !== 1
)) {
  throw new Error('Expected exactly one resolved URL and SHA-512 integrity per yarn.lock package entry');
}
console.log('Yarn build registry:', registry, 'locked packages:', count);
const dir = mkdtempSync(join(tmpdir(), 'box-yarn-'));
try {
  copyFileSync('package.json', join(dir, 'package.json'));
  writeFileSync(join(dir, 'yarn.lock'), projected);
  const result = spawnSync('yarn', [
    'install', '--frozen-lockfile', '--production=false', '--registry', registry,
    '--modules-folder', resolve('node_modules'),
  ], { cwd: dir, stdio: 'inherit' });
  if (result.error) throw result.error;
  process.exitCode = result.status ?? 1;
} finally {
  rmSync(dir, { recursive: true, force: true });
}
