import { readFileSync } from 'node:fs';
import { JSDOM } from 'jsdom';
import { describe, expect, it } from 'vitest';

describe.each(['index.html', 'src/index.html'])('%s', (entry) => {
  it.each([false, true])('allows zoom with safe-area support = %s', (supported) => {
    const dom = new JSDOM(readFileSync(entry, 'utf8'), {
      runScripts: 'dangerously',
      beforeParse(window) {
        Object.defineProperty(window, 'CSS', { value: { supports: () => supported } });
      },
    });
    try {
      const { document } = dom.window;
      expect(document.documentElement.lang).toBe('zh-CN');
      const tags = document.querySelectorAll('meta[name="viewport"]');
      expect(tags).toHaveLength(1);
      const settings = tags[0].content.split(',').map((value) => value.trim());
      expect(settings).toContain('width=device-width');
      expect(tags[0].content).not.toMatch(/(user-scalable|maximum-scale|minimum-scale)\s*=/i);
      expect(settings.includes('viewport-fit=cover')).toBe(supported);
    } finally {
      dom.window.close();
    }
  });
});
