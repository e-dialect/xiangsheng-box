/* global __PUBLIC_STATIONS__ */
import { runtimeStation } from './runtimeConfig';

const { stations, roots } = __PUBLIC_STATIONS__;
const stationKey = /^[a-z][a-z0-9-]{0,39}$/;
const text = (value) => (typeof value === 'string' ? value.trim() : '');

const buildStation = import.meta.env.VITE_BOX_STATION || '';
const deploymentStation = runtimeStation();
// Regional exports were already validated by the build tool. Only the
// shared container accepts a runtime key, and it must be in the compiled catalogue.
const registeredDeployment = stations.some(({ key }) => key === deploymentStation);
export const compiledStation = (stationKey.test(buildStation) && buildStation)
  || (registeredDeployment && deploymentStation) || '';

export function registeredStation(key, hostname = '') {
  const host = hostname.toLowerCase();
  return stations.find((item) => (key ? item.key === key : item.hosts.includes(host)));
}

// Legacy labels can include release numbers. Preserve a distinct configured
// title, but keep a registered name free of its obsolete release suffix.
export function stationTitle(value, registration) {
  const name = text(value);
  const base = name.replace(/\s+v?\d+(?:\.\d+)+(?:\s+(?:内测|公测|测试)版)?$/iu, '');
  return (base === registration?.name ? base : name) || registration?.name || '';
}

export function circleRootForDialect(dialect) {
  const code = text(dialect?.qualified_code);
  return roots.filter((root) => code === root || code.startsWith(`${root}.`))
    .sort((a, b) => a.length - b.length)[0] || '';
}

export const APP_NAME = stationTitle(
  import.meta.env.VITE_PRODUCT_NAME,
  registeredStation(compiledStation),
) || '乡声集盒';

export const SHARE_TAGLINE = text(import.meta.env.VITE_SHARE_TAGLINE) || '听见乡音，找到词条';
