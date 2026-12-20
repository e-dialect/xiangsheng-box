import { describe, expect, it } from 'vitest';
import pages from '@/pages.json';
import { pageUrl, ROUTES } from '@/services/navigation';

const subpackagePaths = pages.subPackages.flatMap(({ root, pages: entries }) => (
  entries.map(({ path }) => `${root}/${path}`)
));

describe('mini program page packages', () => {
  it('keeps complete workflow subtrees out of the main package', () => {
    const movedRoutes = [
      ROUTES.media,
      ROUTES.circleList,
      ROUTES.circleDetail,
      ROUTES.appearanceSettings,
      ROUTES.userInformation,
      ROUTES.userNickname,
      ROUTES.userUsername,
      ROUTES.userEmail,
      ROUTES.userPhone,
      ROUTES.userPassword,
      ROUTES.concepts,
      ROUTES.articles,
      ROUTES.characterReadings,
      ROUTES.accents,
      ROUTES.voiceLookup,
      ROUTES.articleDetail,
      ROUTES.records,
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

    expect(pages.subPackages).toHaveLength(12);
    expect(pages.subPackages.map(({ root }) => root))
      .toEqual(expect.arrayContaining(['pages/media', 'pages/circles']));
    expect(subpackagePaths).toEqual(expect.arrayContaining(movedRoutes));
    expect([...mainRoutes, ...subpackagePaths].some((path) => /pkg-|pages\/(?:tools|heritage)\//.test(path))).toBe(false);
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
      'pages/phonology/filter',
      'pages/phonology/synthesizer',
      'pages/exams/index',
      'pages/exams/report',
      'pages/exams/certificate',
    ]));
  });
});
