import { describe, expect, it } from 'vitest';
import pages from '@/pages.json';
import { pageUrl, ROUTES } from '@/services/navigation';

const subpackagePaths = pages.subPackages.flatMap(({ root, pages: entries }) => (
  entries.map(({ path }) => `${root}/${path}`)
));

describe('mini program page packages', () => {
  it('keeps complete workflow subtrees out of the main package', () => {
    const movedRoutes = [
      ROUTES.concepts,
      ROUTES.heritage,
      ROUTES.heritageArticle,
      ROUTES.heritageMine,
      ROUTES.rewards,
      ROUTES.conceptDetail,
      ROUTES.writtenForm,
      ROUTES.dialectAtlas,
      ROUTES.record,
      ROUTES.recordingDetail,
      ROUTES.recordingDrafts,
      ROUTES.mails,
      ROUTES.mailDetail,
      ROUTES.mailSend,
      ROUTES.curationWorkbench,
      ROUTES.entryReview,
      ROUTES.curationActionDetail,
      ROUTES.curatorApplication,
    ].map((route) => route.slice(1));
    const mainRoutes = pages.pages.map(({ path }) => path);

    expect(subpackagePaths).toEqual(expect.arrayContaining(movedRoutes));
    movedRoutes.forEach((route) => expect(mainRoutes).not.toContain(route));
    expect(new Set([...mainRoutes, ...subpackagePaths]).size)
      .toBe(mainRoutes.length + subpackagePaths.length);
    pages.subPackages.forEach(({ root }) => {
      expect(mainRoutes.some((route) => route === root || route.startsWith(`${root}/`)))
        .toBe(false);
    });
  });

  it('preserves stable concept and recording routes for entry points and shared links', () => {
    expect(pageUrl(ROUTES.conceptDetail, { code: 'family_relation', view: 'map' }))
      .toBe('/pages/concepts/details?code=family_relation&view=map');
    expect(pageUrl(ROUTES.recordingDetail, { id: 34 }))
      .toBe('/pages/recordings/details?id=34');
    expect(pageUrl(ROUTES.record)).toBe('/pages/recordings/create');
  });

  it('keeps the tools and exam subpackages intact', () => {
    expect(subpackagePaths).toEqual(expect.arrayContaining([
      'pages/tools/local',
      'pages/tools/speech',
      'pages/exams/index',
      'pages/exams/report',
      'pages/exams/certificate',
    ]));
  });
});
