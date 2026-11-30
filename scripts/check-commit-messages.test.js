const assert = require('node:assert/strict');
const { execFileSync, spawnSync } = require('node:child_process');
const { mkdtempSync, rmSync } = require('node:fs');
const { tmpdir } = require('node:os');
const { join } = require('node:path');
const test = require('node:test');

test('checks author issue references without rejecting the squash base', (t) => {
  const directory = mkdtempSync(join(tmpdir(), 'xsb-commit-check-'));
  t.after(() => rmSync(directory, { recursive: true, force: true }));
  const git = (args, input) => execFileSync('git', args, {
    cwd: directory, encoding: 'utf8', input, stdio: ['pipe', 'pipe', 'pipe'],
  }).trim();
  git(['init', '--quiet']);
  git(['config', 'user.name', 'Test Contributor']);
  git(['config', 'user.email', 'contributor@example.invalid']);
  const tree = git(['mktree'], '');
  const base = git(['commit-tree', tree, '-m', 'feat(entries): expose evidence (#71)']);
  const checker = join(__dirname, 'check-commit-messages.js');

  for (const [subject, exit] of [
    ['fix(search): return results', 0],
    ['build(deps-dev): bump rollup', 0],
    ['fix(search): resolve #468', 1],
    ['fix(search): resolve e-dialect/xiangsheng-box#468', 1],
    ['fix(search): resolve (owner/repo.name#468)', 1],
    ['fix(search): return results (#468)', 1],
  ]) {
    const head = git(['commit-tree', tree, '-p', base, '-m', subject]);
    const result = spawnSync(process.execPath, [checker, base, head], {
      cwd: directory, encoding: 'utf8',
    });
    assert.equal(result.status, exit, `${subject}\n${result.stderr}`);
  }
});
