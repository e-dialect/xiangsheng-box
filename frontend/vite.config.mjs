import { publicStationPlugin } from './build/publicStations.mjs';
import { defineConfig } from 'vite';
import uniModule from '@dcloudio/vite-plugin-uni';
import alias from '@rollup/plugin-alias';
import { resolve } from 'path';
import { fileURLToPath } from 'url';
import { miniChallenge } from './build/miniChallenge.mjs';
import { miniIconStyles } from './build/miniIconStyles.mjs';
import { h5NotFoundRoutePlugin } from './build/h5NotFoundRoutePlugin.mjs';

const projectRootDir = fileURLToPath(new URL('.', import.meta.url));
const uni = uniModule.default;
// The full Uni H5 runtime includes its optional face API. The compiler sees
// that definition as a call site and injects a remote SDK into every route,
// including password forms. No station uses face verification.
const localH5Login = {
  name: 'guantou:h5-no-cloud-auth',
  apply: 'build',
  enforce: 'post',
  transformIndexHtml: {
    order: 'post',
    handler(html) {
      const sdk = 'https://cn-shanghai-aliyun-cloudauth.oss-cn-shanghai.aliyuncs.com/web_sdk_js/jsvm_all.js';
      return html.replaceAll(`<script src="${sdk}"></script>`, '');
    },
  },
};
const localH5Styles = {
  name: 'guantou:h5-local-styles',
  enforce: 'pre',
  transform(source, id) {
    const file = id.split('?')[0];
    // Custom page headers never use Uni's native title shadow. Its separate
    // offscreen animation would still download a CDN image on every page.
    if (file.endsWith('/@dcloudio/uni-h5/style/framework/shadow.css')) {
      return { code: '', map: null };
    }
    if (!file.endsWith('/@tdesign/uniapp/dist/icon/icon.css')) return;

    // Keep the glyphs paired with TDesign's pinned 0.4.6 icon stylesheet.
    // Vite emits the local font under the configured H5 asset base.
    return source.replace(
      /src:\s*url\(['"]https:\/\/tdesign\.gtimg\.com\/icon\/0\.4\.6\/fonts\/t\.eot['"]\)[^;]*;/,
      "src: url('/src/assets/fonts/tdesign-icons-0.4.6.woff') format('woff');",
    );
  },
};
const h5DevServerPort = process.env.H5_DEV_SERVER_PORT
  ? Number(process.env.H5_DEV_SERVER_PORT)
  : null;

if (h5DevServerPort !== null && (
  !Number.isInteger(h5DevServerPort)
  || h5DevServerPort < 1
  || h5DevServerPort > 65535
)) {
  throw new Error(`H5_DEV_SERVER_PORT is invalid: ${process.env.H5_DEV_SERVER_PORT}`);
}

const isolatedH5Server = h5DevServerPort === null ? null : {
  name: 'guantou:h5-dev-server-port',
  enforce: 'post',
  config() {
    return {
      server: {
        port: h5DevServerPort,
        strictPort: true,
      },
    };
  },
};
// https://vitejs.dev/config/
export default defineConfig({
  css: {
    preprocessorOptions: {
      scss: {
        api: 'modern-compiler',
        // UniApp 5.24 and the aligned 5.26 batch still enter Sass through
        // legacy Vue SFC adapters on H5 and mp-weixin. Keep this upstream-only
        // deprecation scoped until a stable compiler release removes those
        // calls; dropping it makes both checked builds fail again.
        silenceDeprecations: ['legacy-js-api'],
      },
    },
  },
  plugins: [
    publicStationPlugin(projectRootDir),
    ...(['mp-weixin', 'mp-xhs'].includes(process.env.UNI_PLATFORM) ? [miniIconStyles(projectRootDir)] : []),
    ...(process.env.UNI_PLATFORM === 'mp-weixin' ? [miniChallenge()] : []),
    uni(),
    ...(process.env.UNI_PLATFORM === 'h5' ? [localH5Styles, localH5Login] : []),
    alias(),
    ...(isolatedH5Server ? [isolatedH5Server] : []),
    h5NotFoundRoutePlugin(),
  ],
  resolve: {
    alias: {
      ...(process.env.VITE_PRODUCT_DIALECT && !/^闽\.莆仙(?:\.|$)/u.test(process.env.VITE_PRODUCT_DIALECT)
        ? { './puxianChallengeSeed': resolve(projectRootDir, 'profiles/empty-materials.json') } : {}),
      '@': resolve(projectRootDir, 'src'),
      'station-materials.json': resolve(projectRootDir, process.env.STATION_MATERIALS_FILE || 'profiles/empty-materials.json'),
    },
  },
});
