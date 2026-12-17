// @vitest-environment node
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { expect, it } from 'vitest';

const root = resolve(process.cwd(), '..');
const ignored = new Set(['node_modules', 'dist', 'uni_modules', '__pycache__', 'staticfiles']);

function guides(folder) {
  const result = [];
  for (const entry of readdirSync(join(root, folder), { withFileTypes: true })) {
    if (entry.name.startsWith('.') || ignored.has(entry.name)) continue;
    const path = join(folder, entry.name);
    if (entry.isDirectory() && path !== join('backend', 'guantou', 'media')) result.push(...guides(path));
    const document = folder.startsWith('docs') ? entry.name.endsWith('.md') : entry.name === 'README.md';
    if (entry.isFile() && document) result.push(path);
  }
  return result;
}

it('keeps platform, station and module documentation linked to real files', () => {
  const pages = [
    'README.md', 'CONTRIBUTING.md', 'backend/guantou/PUBLIC_MATERIALS.md',
    'frontend/DESIGN.md', 'frontend/AGENTS.md',
    ...['docs', 'backend/guantou', 'frontend/build', 'frontend/profiles', 'frontend/src', 'tools/materials']
      .flatMap(guides),
  ];
  const missing = [];
  for (const name of pages) {
    const file = join(root, name);
    const body = readFileSync(file, 'utf8').replace(/```[\s\S]*?```/g, '');
    for (const [, href] of body.matchAll(/\]\(([^\s)]+)\)/g)) {
      if (/^(?:[a-z]+:|#|\/\/)/i.test(href)) continue;
      const path = decodeURIComponent(href.split(/[?#]/)[0]);
      if (!existsSync(resolve(dirname(file), path))) missing.push([name, href]);
    }
  }
  expect(missing).toEqual([]);
});
