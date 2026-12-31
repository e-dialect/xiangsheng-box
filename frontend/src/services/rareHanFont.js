import { BASE_URL } from '@/const/urls';

const FAMILY = 'Box Rare Han';
const configuredPath = import.meta.env.VITE_RARE_HAN_FONT_PATH;

let registered = false;

export default function installRareHanFont(apiBase = BASE_URL, path = configuredPath) {
  if (registered || typeof path !== 'string' || !/^\/(?!\/)[a-z0-9/_-]+\.woff$/iu.test(path)) return;
  // Static files use the API origin, even if the API is mounted below /api.
  const origin = /^https?:\/\/[^/?#]+/.exec(apiBase)?.[0] || '';
  const source = `url("${origin}${path}")`;

  // #ifdef H5
  if (typeof document !== 'undefined' && typeof FontFace === 'function' && document.fonts) {
    document.fonts.add(new FontFace(FAMILY, `${source} format("woff")`, {
      unicodeRange: 'U+3400-4DBF,U+20000-2A6DF,U+2A700-2EE5F,U+30000-3347F',
      display: 'swap',
    }));
    registered = true;
    return;
  }
  // #endif

  // #ifdef MP-WEIXIN || MP-XHS
  if (typeof document !== 'undefined' || !origin.startsWith('https://')
      || typeof uni === 'undefined' || typeof uni.loadFontFace !== 'function') return;
  registered = true;
  uni.loadFontFace({
    family: FAMILY,
    source,
    global: true,
    fail: () => { registered = false; },
  });
  // #endif
}
