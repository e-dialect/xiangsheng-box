// @vitest-environment node
import { existsSync, readdirSync, readFileSync } from 'node:fs';
import { dirname, join, resolve } from 'node:path';
import { expect, it } from 'vitest';

const root = resolve(process.cwd(), '..');
const guides = readdirSync(join(root, 'docs'), { recursive: true })
  .filter((name) => name.endsWith('.md'))
  .map((name) => join('docs', name));

it('keeps documentation and source links intact when moving a route or guide', () => {
  const missing = [];
  const pages = ['README.md', 'CONTRIBUTING.md', 'frontend/DESIGN.md', 'frontend/profiles/README.md', ...guides];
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
