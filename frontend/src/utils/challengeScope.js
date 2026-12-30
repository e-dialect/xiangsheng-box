import materials from 'station-materials.json';
import { publicAccentCode } from './accentCode';

export const challengeRoot = materials.accentRoot ?? '闽.莆仙';
const under = (code, root) => code === root || code.startsWith(`${root}.`);

// Only failed discovery permits this fallback. An explicit server denial wins.
// Do not infer a station from a previous visitor's saved catalogue or notebook.
export function localChallengeAvailable(caps, code, station) {
  return caps.failed === true && !caps.ready && publicAccentCode(station)
    && publicAccentCode(code) && publicAccentCode(challengeRoot)
    && under(station, challengeRoot) && under(code, station);
}
