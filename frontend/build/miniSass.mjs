import { preprocessCSS } from 'vite';

// Uni's mini-program vite:css still calls sass.render. Let Vite compile
// SCSS, then keep Uni's own asset handling, PostCSS and per-page emission.
export function miniSass() {
  return {
    name: 'guantou:mini-sass',
    enforce: 'post',
    configResolved: {
      order: 'post',
      handler(config) {
        const plugin = config.plugins.find(p => p.name === 'vite:css');
        const transform = plugin?.transform;
        if (typeof transform !== 'function') throw new Error('Expected UniApp vite:css transform');
        // Use the one-shot modern API. Uni replaced Vite's buildEnd hook,
        // so Vite cannot dispose a long-lived Sass compiler here.
        const scss = config.css.preprocessorOptions.scss;
        const options = {
          ...config,
          css: {
            ...config.css,
            preprocessorOptions: { scss: { ...scss, api: 'modern' } },
            postcss: { plugins: [] },
            modules: false,
          },
        };
        plugin.transform = async function (source, id, ...rest) {
          if (!/\.scss(?:\?|$)/.test(id) || id.includes('?commonjs-proxy')) {
            return transform.call(this, source, id, ...rest);
          }
          const { code, deps, map } = await preprocessCSS(source, id, options);
          for (const file of deps) this.addWatchFile(file);
          // Only the inner call sees CSS. Rollup keeps the original module id.
          const cssId = id.replace(/\.scss(?=\?|$)/, '.css');
          const result = await transform.call(this, code, cssId, ...rest);
          if (map && result?.meta?.uni && !result.meta.uni.cssPreprocessorSourceMap) {
            result.meta.uni.cssPreprocessorSourceMap = map;
          }
          return result;
        };
      },
    },
  };
}
