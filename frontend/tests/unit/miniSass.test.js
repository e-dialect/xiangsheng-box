// @vitest-environment node
import { mkdtempSync, mkdirSync, realpathSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { resolveConfig } from 'vite';
import { describe, expect, it, vi } from 'vitest';
import { miniSass } from '../../build/miniSass.mjs';

async function setup(root, scss = {}) {
  const config = await resolveConfig({
    configFile: false,
    root: process.cwd(),
    resolve: { alias: { '@': root } },
    css: { devSourcemap: true, preprocessorOptions: { scss } },
  }, 'build');
  const transform = vi.fn((code, id) => ({ code, id, meta: { uni: {} } }));
  const plugin = { name: 'vite:css', transform };
  miniSass().configResolved.handler({ ...config, plugins: [plugin] });
  const context = { addWatchFile: vi.fn() };
  return { compile: plugin.transform.bind(context), transform, context };
}

describe('mini-program SCSS', () => {
  it('compiles Vue styles with Uni variables and watches aliased partials before Uni handles assets', async () => {
    const root = mkdtempSync(join(realpathSync(tmpdir()), 'mini-sass-'));
    try {
      mkdirSync(join(root, 'styles'));
      const partial = join(root, 'styles/_tokens.scss');
      writeFileSync(partial, '$gap: 8px; .icon { background: url(./icon.png); }');
      const { compile, context, transform } = await setup(root, { additionalData: '$scale: 2;\n' });
      const id = join(root, 'Page.vue?vue&type=style&index=0&scoped=abc&lang.scss');
      const result = await compile('@use "@/styles/tokens"; .card { padding: tokens.$gap * $scale; }', id);
      expect(result.code).toContain('padding: 16px');
      expect(result.code).toContain('styles/icon.png');
      expect(result.meta.uni.cssPreprocessorSourceMap.sources.join()).toContain('_tokens.scss');
      expect(result.id).toBe(id.replace('lang.scss', 'lang.css'));
      expect(transform).toHaveBeenCalledTimes(1);
      expect(context.addWatchFile).toHaveBeenCalledWith(partial);
    } finally {
      rmSync(root, { recursive: true, force: true });
    }
  });

  it('preserves warnings and propagates Sass errors without retrying on the legacy API', async () => {
    const warn = vi.fn();
    const { compile, transform } = await setup(process.cwd(), { logger: { warn } });
    const id = join(process.cwd(), 'src/styles/probe.scss');
    await compile('@warn "probe"; .a { margin: 0; }', id);
    expect(warn.mock.calls[0][0]).toBe('probe');
    await expect(compile('@error "invalid";', id)).rejects.toThrow('invalid');
    expect(transform).toHaveBeenCalledTimes(1);
  });

  it('passes CSS and non-style modules through untouched and detects a changed plugin contract', async () => {
    const { compile, transform } = await setup(process.cwd());
    for (const id of ['Page.vue', 'style.css', 'style.scss?commonjs-proxy']) {
      await compile('original', id);
      expect(transform).toHaveBeenCalledWith('original', id);
    }
    expect(() => miniSass().configResolved.handler({ plugins: [] })).toThrow('vite:css');
  });
});
