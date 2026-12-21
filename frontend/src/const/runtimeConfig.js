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

export function runtimeStation() {
  const configured = publicConfig()?.station;
  return typeof configured === 'string' ? configured : '';
}
