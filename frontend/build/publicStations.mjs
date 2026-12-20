import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { loadEnv } from 'vite';

const text = (value) => (typeof value === 'string' ? value.trim() : '');

function publicHosts(h5) {
  const hosts = Object.values(h5 || {}).flatMap((address) => {
    try {
      const url = new URL(address);
      return url.protocol === 'https:' && !url.username && !url.password ? [url.hostname] : [];
    } catch {
      return [];
    }
  });
  return [...new Set(hosts)];
}

// The build catalog also contains app IDs and service endpoints. Never import
// that JSON into the client or copy arbitrary fields into the public index.
export function publicStations(catalog, fixedKey = '') {
  const profiles = Object.entries(catalog)
    .filter(([key, row]) => /^[a-z][a-z0-9-]{0,39}$/.test(key) && text(row?.name));
  const pinned = profiles.find(([key]) => key === fixedKey)?.[1];
  const stations = profiles
    .filter(([key]) => !fixedKey || key === fixedKey)
    .map(([key, row]) => ({
      key,
      name: text(row.name),
      credit: text(row.credit),
      dialect: text(row.dialect),
      hosts: fixedKey ? [] : publicHosts(row.h5),
    }));
  // Only a shared client needs the broad language codes for speaker circles.
  const shared = !fixedKey || (pinned && !text(pinned.dialect));
  const roots = shared ? [...new Set(profiles.map(([, row]) => text(row.dialect))
    .filter((code) => code && code !== 'all'))] : [];
  return { stations, roots };
}

export function publicStationPlugin(root) {
  return {
    name: 'guantou:public-stations',
    config(_config, { mode }) {
      const env = loadEnv(mode, root, 'VITE_BOX_STATION');
      const path = resolve(root, 'profiles/stations.json');
      const catalog = JSON.parse(readFileSync(path, 'utf8'));
      const index = publicStations(catalog, env.VITE_BOX_STATION || '');
      return { define: { __PUBLIC_STATIONS__: JSON.stringify(index) } };
    },
  };
}
