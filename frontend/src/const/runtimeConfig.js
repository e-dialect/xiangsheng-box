function publicConfig() {
  if (typeof window === 'undefined') return undefined;
  // Fixed name exported by the Docker-entrypoint script.
  // eslint-disable-next-line no-underscore-dangle
  return window.__BOX_PUBLIC_CONFIG__;
}

export function runtimeApiOrigin() {
  const configured = publicConfig()?.apiOrigin;
  if (typeof configured !== 'string'
    || !/^https?:\/\/[a-zA-Z0-9.-]+(?::[0-9]{1,5})?$/.test(configured)
    || /[\s]/.test(configured)) return '';
  try {
    const url = new URL(configured);
    const local = url.hostname === '127.0.0.1' || url.hostname === 'localhost'
      || url.hostname.endsWith('.localhost');
    if (url.protocol !== 'https:' && !(local && url.protocol === 'http:')) return '';
    return url.origin;
  } catch {
    return '';
  }
}

// A shared H5 image receives public media settings at startup. Standalone
// station builds and mini programs keep their own build-time directory.
export function pinyinAudioBase() {
  const runtime = import.meta.env.VITE_BOX_STATION ? undefined : publicConfig()?.pinyinAudioBase;
  const configured = runtime ?? import.meta.env.VITE_PINYIN_AUDIO_BASE_URL;
  if (typeof configured !== 'string') return '';
  const base = configured.trim().replace(/\/+$/u, '');
  const match = /^https:\/\/[a-z0-9.-]+(?::([0-9]{1,5}))?(?:\/[^?#\\\s]*)?$/iu.exec(base);
  if (!match || (match[1] && (Number(match[1]) < 1 || Number(match[1]) > 65535))
    || base.split('/').some((part) => part === '..' || part === '.')) return '';
  return base;
}

export function runtimeStation() {
  const configured = publicConfig()?.station;
  return typeof configured === 'string' ? configured : '';
}
