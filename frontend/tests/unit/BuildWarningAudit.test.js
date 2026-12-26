import { describe, expect, it } from 'vitest';

/* eslint-disable import/extensions */
import {
  auditBuildOutput,
  auditWechatMarkup,
  auditXhsMarkup,
} from '../../scripts/build-with-warning-audit.mjs';
/* eslint-enable import/extensions */

describe('frontend build warning audit', () => {
  it('rejects static and dynamic imports that cannot split into chunks', () => {
    const output = [
      '[plugin:vite:reporter]',
      '(!) /repo/src/services/themeApi.js is dynamically imported by /repo/src/services/themeFault.js but also statically imported by /repo/src/App.vue, dynamic import will not move module into another chunk.',
    ].join('\n');

    expect(auditBuildOutput(output, 'h5')).toEqual({
      allowed: [],
      violations: [output.split('\n')[1]],
    });
  });

  it('rejects toolchain updates, project Sass, and stale browser-data warnings', () => {
    const output = [
      'uni-app 有新版本发布，请按兼容矩阵升级',
      'DEPRECATION WARNING [import]: Sass @import rules are deprecated',
      'Browserslist: browsers data (caniuse-lite) is 9 months old',
    ].join('\n');

    expect(auditBuildOutput(output, 'h5').violations).toHaveLength(3);
  });

  it('does not deduplicate repeated chunk warnings', () => {
    const known = '(!) /repo/src/services/themeCenter.js is dynamically imported by a.js but also statically imported by b.js, dynamic import will not move module into another chunk.';
    const unknown = '(!) /repo/src/services/newFeature.js is dynamically imported by a.js but also statically imported by b.js, dynamic import will not move module into another chunk.';
    const audit = auditBuildOutput([known, known, unknown].join('\n'), 'h5');

    expect(audit.allowed).toEqual([]);
    expect(audit.violations).toEqual([known, known, unknown]);
  });

  it('does not allow H5-only chunk warnings in mini-program builds', () => {
    const output = '(!) /repo/src/services/themeSchema.js is dynamically imported by a.js but also statically imported by b.js, dynamic import will not move module into another chunk.';

    expect(auditBuildOutput(output, 'mp-weixin').violations).toEqual([output]);
    expect(auditBuildOutput(output, 'mp-xhs').violations).toEqual([output]);
  });
});

describe('compiled WeChat article media boundary', () => {
  it('checks nested WXML and XHSML and fails closed when the output is absent', async () => {
    const {
      mkdtempSync, mkdirSync, writeFileSync, rmSync,
    } = await import('node:fs');
    const { tmpdir } = await import('node:os');
    const { join } = await import('node:path');
    const root = mkdtempSync(join(tmpdir(), 'article-wxml-'));
    try {
      expect(() => auditWechatMarkup(root)).toThrow('No compiled WXML');
      expect(() => auditXhsMarkup(root)).toThrow('No compiled XHSML');
      mkdirSync(join(root, 'pages'));
      const file = join(root, 'pages', 'article.wxml');
      const xhsFile = join(root, 'pages', 'article.xhsml');
      writeFileSync(file, '<view><!-- <video/> --><video-guidance /></view>');
      writeFileSync(xhsFile, '<view><!-- <web-view/> --><video-guidance /></view>');
      expect(auditWechatMarkup(root)).toBe(1);
      expect(auditXhsMarkup(root)).toBe(1);
      ['<video/>', '<WEB-VIEW src="x" />'].forEach((tag) => {
        writeFileSync(file, tag);
        expect(() => auditWechatMarkup(root)).toThrow('article.wxml');
        writeFileSync(xhsFile, tag);
        expect(() => auditXhsMarkup(root)).toThrow('article.xhsml');
      });
    } finally {
      rmSync(root, { recursive: true, force: true });
    }
  });
});
