import { readdirSync, readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, expect, it, vi } from 'vitest';

import catalog from '@/pages.json';
import { axisForPage, jumpToShortcut, registerAxisGuard, switchAxis } from '@/services/axisNavigation';
import { layoutState, registerPaneFrame, removePaneFrame } from '@/services/layoutState';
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
    expect(axisForPage(ROUTES.dialectAtlas)).toBe('search');
    expect(axisForPage(ROUTES.voiceLookup)).toBe('search');
    expect(axisForPage(ROUTES.exams)).toBe('search');
    expect(axisForPage(ROUTES.examReport)).toBe('search');
    expect(axisForPage(ROUTES.curationWorkbench)).toBe('me');
  });

  it('preserves a recording editor under a shortcut and respects its capture guard', () => {
    const editor = { route: ROUTES.record.slice(1) };
    vi.stubGlobal('getCurrentPages', () => [editor]);
    vi.stubGlobal('uni', { navigateTo: vi.fn(), reLaunch: vi.fn(), showToast: vi.fn() });
    const release = registerAxisGuard(() => '请先结束录音');
    try {
      jumpToShortcut('search', ROUTES.concepts);
      expect(uni.navigateTo).not.toHaveBeenCalled();
      release();
      jumpToShortcut('search', ROUTES.concepts);
      expect(uni.navigateTo).toHaveBeenCalledWith({ url: ROUTES.concepts });
      expect(uni.reLaunch).not.toHaveBeenCalled();
    } finally {
      release();
      vi.unstubAllGlobals();
    }
  });

  it('retains the hosted exam across axis switches and a narrow search detour', () => {
    const search = { route: ROUTES.search.slice(1) };
    const account = { route: ROUTES.mine.slice(1) };
    const stack = [search];
    const previousPages = global.getCurrentPages;
    const previousUni = global.uni;
    const previousLayout = { ...layoutState };
    global.getCurrentPages = () => stack;
    global.uni = { navigateTo: vi.fn(), navigateBack: vi.fn(), reLaunch: vi.fn() };
    const frame = registerPaneFrame('search');
    const target = { key: 'exams', path: ROUTES.exams, params: {} };
    frame.detailTarget = target;
    try {
      layoutState.isSplitView = true;
      switchAxis('search');
      expect(frame.detailTarget).toBe(target);
      expect(uni.navigateTo).not.toHaveBeenCalled();

      switchAxis('me');
      expect(uni.navigateTo).toHaveBeenLastCalledWith({ url: ROUTES.mine });
      stack.push(account);
      switchAxis('search');
      expect(uni.navigateBack).toHaveBeenCalledWith({ delta: 1 });
      stack.pop();

      layoutState.isSplitView = false;
      switchAxis('search');
      expect(uni.navigateTo).toHaveBeenLastCalledWith({ url: ROUTES.search });
      expect(uni.reLaunch).not.toHaveBeenCalled();
      expect(frame.detailTarget).toBe(target);
    } finally {
      removePaneFrame(frame);
      Object.assign(layoutState, previousLayout);
      global.getCurrentPages = previousPages;
      global.uni = previousUni;
    }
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
