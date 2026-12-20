// @vitest-environment node
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import {
  dirname, join, resolve, sep,
} from 'node:path';
import { expect, it } from 'vitest';

const root = resolve(process.cwd(), '..');
const ignored = new Set(['node_modules', 'dist', 'uni_modules', '__pycache__', 'staticfiles']);

function guides(folder) {
  return readdirSync(join(root, folder), { withFileTypes: true }).flatMap((entry) => {
    if (entry.name.startsWith('.') || ignored.has(entry.name)) return [];
    const path = join(folder, entry.name);
    if (entry.isDirectory()) return path === join('backend', 'guantou', 'media') ? [] : guides(path);
    const document = folder.startsWith('docs') ? entry.name.endsWith('.md') : entry.name === 'README.md';
    return entry.isFile() && document ? [path] : [];
  });
}

function guideBody(file) {
  return readFileSync(file, 'utf8').replace(/```[\s\S]*?```/g, '');
}

// Prefer explicit ids for links across guides so titles can be rewritten freely.
function hasSection(file, anchor) {
  const source = guideBody(file);
  if (source.includes(`id="${anchor}"`)) return true;
  return [...source.matchAll(/^#+\s+(.+)$/gm)].some(([, title]) => (
    title.trim().toLowerCase().replace(/[^\p{L}\p{N}\s_-]/gu, '').replace(/ /g, '-') === anchor
  ));
}

it('keeps platform, station and module documentation linked to real files', () => {
  const pages = [
    'README.md', 'CONTRIBUTING.md', 'backend/guantou/PUBLIC_MATERIALS.md',
    'frontend/DESIGN.md', 'frontend/AGENTS.md',
    ...['docs', 'backend/guantou', 'frontend/build', 'frontend/profiles', 'frontend/src', 'tools/materials']
      .flatMap(guides),
  ];
  const missing = [];
  pages.forEach((name) => {
    const file = join(root, name);
    const body = guideBody(file);
    [...body.matchAll(/\]\(([^\s)]+)\)/g)].forEach(([, href]) => {
      if (/^(?:[a-z]+:|\/\/)/i.test(href)) return;
      const [url, hash] = href.split('#');
      const path = decodeURIComponent(url.split('?')[0]);
      const target = path ? resolve(dirname(file), path) : file;
      const inRepo = target === root || target.startsWith(`${root}${sep}`);
      const checkSection = hash && target.endsWith('.md');
      if (!inRepo || !existsSync(target)
        || (checkSection && !hasSection(target, decodeURIComponent(hash)))) {
        missing.push([name, href]);
      }
    });
  });
  expect(missing).toEqual([]);
});
