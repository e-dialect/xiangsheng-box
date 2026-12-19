import { readdirSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it } from 'vitest';

import catalog from '@/pages.json';
import { axisForPage } from '@/services/axisNavigation';
import { PANEL_PATHS, registeredPagePaths, ROUTES } from '@/routers/pages';

const paths = registeredPagePaths(catalog);
const sourceDir = resolve(process.cwd(), 'src/pages');

describe('Uni-App routes, page files and navigation', () => {
  it('maps every registered URL to a single page and keeps widgets out of the page list', () => {
    const files = readdirSync(sourceDir, { recursive: true })
      .map((name) => name.replaceAll('\\', '/'))
      .filter((name) => name.endsWith('.vue') && !name.split('/').includes('components'))
      .map((name) => '/pages/' + name.slice(0, -4));
    expect([...paths].sort()).toEqual(files.sort());
    expect(new Set(paths).size).toBe(paths.length);
    expect(Object.values(ROUTES).sort()).toEqual([...paths].sort());
    expect(ROUTES.home).toBe(paths[0]);
    Object.values(PANEL_PATHS).forEach((url) => expect(paths).toContain(url));
  });

  it('keeps the linked page index in sync with the navigation names and source paths', () => {
    const index = readFileSync(resolve(process.cwd(), '../docs/platform/routes.md'), 'utf8');
    const rows = [...index.matchAll(/^\| \[`(\/pages\/[\w/-]+)`\]\(([^)]+)\) \| `(\w+)` \|/gm)];
    expect(rows.map(([, url]) => url).sort()).toEqual([...paths].sort());
    rows.forEach(([, url, file, key]) => {
      expect(ROUTES[key]).toBe(url);
      expect(file).toBe('../../frontend/src' + url + '.vue');
    });
  });

  it('keeps secondary pages on their parent axis, including mounted queries', () => {
    expect(axisForPage(ROUTES.recordingDetail + '?id=2')).toBe('listen');
    expect(axisForPage(ROUTES.media)).toBe('me');
    expect(axisForPage(ROUTES.recordingDrafts)).toBe('record');
    expect(axisForPage(ROUTES.conceptDetail)).toBe('search');
  });

  it('only uses named navigation targets that still exist', () => {
    paths.forEach((url) => {
      const page = readFileSync(resolve(process.cwd(), 'src' + url + '.vue'), 'utf8');
      for (const match of page.matchAll(/\b(?:ROUTES|routes)\.(\w+)/g)) {
        expect(ROUTES, url + ' refers to ' + match[0]).toHaveProperty(match[1]);
      }
    });
  });

  it('keeps preload references inside the configured package tree', () => {
    const roots = catalog.subPackages.map(({ root }) => root);
    Object.entries(catalog.preloadRule).forEach(([page, rule]) => {
      expect(paths).toContain('/' + page);
      rule.packages.forEach((root) => expect(roots).toContain(root));
    });
  });
});
