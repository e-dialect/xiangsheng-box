import { reactive } from 'vue';
import {
  APP_NAME, compiledStation, registeredStation, stationTitle,
} from '@/const/branding';
import { BASE_URL } from '@/const/urls';
import { appRoutePath, ROUTES } from '@/services/navigation';

const endpoint = '/site-settings/product-profile';
const compiledName = import.meta.env.VITE_PRODUCT_NAME || '';
const compiledCredit = import.meta.env.VITE_PRODUCT_CREDIT;
const pinnedDialect = compiledStation
  ? import.meta.env.VITE_PRODUCT_DIALECT ?? registeredStation(compiledStation)?.dialect
  : undefined;
const homeSectionKeys = ['tools', 'featured', 'entries', 'recordings', 'collections'];
const defaultHomeSections = ['tools', 'featured'];

export const LOCAL_TOOL_OPTIONS = Object.freeze([
  { id: 'pinyin', label: '拼音方案' },
  { id: 'quiz', label: '口音挑战' },
  { id: 'kinship', label: '亲戚计算器' },
]);

const toolIds = LOCAL_TOOL_OPTIONS.map(({ id }) => id);

function orderedKeys(value, fallback, known) {
  if (!Array.isArray(value)) return [...fallback];
  return [...new Set(value.filter((key) => known.includes(key)))];
}
const profileKey = /^[a-z][a-z0-9-]{0,39}$/;

function configuredClientKey() {
  const key = import.meta.env.VITE_BOX_PRODUCT_PROFILE || '';
  return compiledStation || (profileKey.test(key) ? key : '');
}

function dialectCode(value) {
  return typeof value === 'string' && value.trim() !== 'all' ? value.trim() : '';
}

// A published profile may narrow a compiled station's defaults, never its boundary.
function stationDialect(value, fallback) {
  const root = dialectCode(pinnedDialect);
  const code = dialectCode(value);
  if (!code) return fallback;
  if (!root || code === root || code.startsWith(`${root}.`)) return code;
  return fallback;
}

export function fallbackProductProfile(hostname = '', clientKey = '') {
  const key = compiledStation || (profileKey.test(clientKey) ? clientKey : '');
  const station = registeredStation(key, hostname);
  const dialect = dialectCode(pinnedDialect ?? station?.dialect);
  return {
    key: station?.key || compiledStation || 'general',
    name: (compiledStation && stationTitle(compiledName, station)) || station?.name || APP_NAME,
    credit: (compiledStation ? compiledCredit : undefined) ?? station?.credit ?? '',
    default_dialect: dialect,
    local_tools_dialect: dialect,
    home_sections: [...defaultHomeSections],
    enabled_tools: [...toolIds],
    featured: [],
    version: null,
    switchTargets: [],
  };
}

export const productProfile = reactive(fallbackProductProfile(
  typeof window === 'undefined' ? '' : window.location.hostname,
  configuredClientKey(),
));

export function hasStationDialect() {
  return Boolean(dialectCode(productProfile.default_dialect));
}

export function enabledLocalTools(capabilities = {}, packs = {}) {
  const available = {
    pinyin: capabilities.hasReadingScheme || packs.pinyin,
    quiz: capabilities.hasQuiz || packs.quiz,
    kinship: capabilities.hasKinship || packs.kinship,
  };
  return productProfile.enabled_tools.filter((id) => available[id])
    .map((id) => LOCAL_TOOL_OPTIONS.find((item) => item.id === id))
    .filter(Boolean);
}

export function currentProductName() {
  return productProfile.name;
}

export function productShareTitle(title) {
  return productProfile.key === 'general' ? title : `${title} · ${currentProductName()}`;
}

export function syncProductTitle() {
  // #ifdef H5
  if (typeof document !== 'undefined') document.title = currentProductName();
  // #endif
}

function validTarget(target) {
  if (typeof target?.key !== 'string' || !profileKey.test(target.key)
    || typeof target.origin !== 'string' || typeof target.name !== 'string' || !target.name) return false;
  try {
    const url = new URL(target.origin);
    const local = url.hostname === '127.0.0.1'
      || url.hostname === 'localhost'
      || url.hostname.endsWith('.localhost');
    return url.origin === target.origin && (url.protocol === 'https:' || (local && url.protocol === 'http:'));
  } catch {
    return false;
  }
}

let requestInFlight;
let loaded = false;

export async function loadProductProfile() {
  if (loaded) return productProfile;
  if (requestInFlight) return requestInFlight;
  const h5 = typeof window !== 'undefined';
  const configuredKey = configuredClientKey();
  const fixedStation = Boolean(compiledStation);
  if (!h5 && !configuredKey) return productProfile;

  requestInFlight = (async () => {
    try {
      const response = await uni.request({
        method: 'GET',
        url: `${BASE_URL}${endpoint}${configuredKey ? `/${configuredKey}` : ''}`,
        dataType: 'json',
        timeout: 3500,
      });
      const profile = response?.data?.profile;
      if (response?.statusCode === 200 && typeof profile?.key === 'string'
        && profileKey.test(profile.key) && typeof profile.name === 'string' && profile.name.trim()
        && (!fixedStation || profile.key === compiledStation)) {
        const targets = response.data.switch_targets;
        const registration = registeredStation(profile.key);
        const published = Number.isSafeInteger(profile.version) && profile.version > 0;
        const preferBuild = fixedStation && !published;
        const fallback = dialectCode(pinnedDialect ?? registration?.dialect);
        const dialect = fixedStation
          ? stationDialect(preferBuild ? null : profile.default_dialect, fallback)
          : dialectCode(profile.default_dialect ?? registration?.dialect);
        Object.assign(productProfile, {
          key: profile.key,
          name: stationTitle((preferBuild && compiledName) || profile.name, registration),
          credit: (preferBuild ? compiledCredit : undefined) ?? profile.credit
            ?? (fixedStation ? compiledCredit : undefined) ?? '',
          default_dialect: dialect,
          local_tools_dialect: fixedStation
            ? stationDialect(preferBuild ? null : profile.local_tools_dialect, dialect)
            : dialectCode(profile.local_tools_dialect ?? dialect),
          home_sections: orderedKeys(profile.home_sections, defaultHomeSections, homeSectionKeys),
          enabled_tools: orderedKeys(profile.enabled_tools, toolIds, toolIds),
          featured: Array.isArray(profile.featured) ? profile.featured : [],
          version: profile.version,
          switchTargets: !fixedStation && h5 && Array.isArray(targets)
            ? targets.filter(validTarget).map(({ key, name, origin }) => ({
              key, origin, name: stationTitle(name, registeredStation(key)),
            })) : [],
        });
        loaded = true;
        syncProductTitle();
      }
    } catch {
      // Registered station hosts keep their built-in identities if the API is down.
    }
    return productProfile;
  })();
  try {
    return await requestInFlight;
  } finally {
    requestInFlight = null;
  }
}

function publicQueryKeys(path) {
  const keys = {
    [ROUTES.search]: [
      'keywords', 'key', 'q', 'dialect', 'dialect_id', 'usage_dialect_id', 'dialect_scope', 'scope',
      'recorded', 'has_recording', 'has_evidence', 'status', 'sort', 'mode', 'sound_scope',
      'writing_type', 'source_type', 'ipa', 'romanization', 'source', 'concept',
    ],
    [ROUTES.entryDetail]: ['id', 'sense', 'reading', 'basis'],
    [ROUTES.writtenForm]: ['writing', 'entry', 'reading', 'concept', 'point'],
    [ROUTES.concepts]: ['q', 'source_id', 'topic_id', 'mode', 'view', 'concept', 'dialect'],
    [ROUTES.conceptDetail]: ['id', 'code', 'view', 'mode', 'place', 'layer', 'compare'],
    [ROUTES.dialectAtlas]: ['place', 'layer'],
    [ROUTES.accents]: ['tab', 'left', 'right'],
    [ROUTES.synthesizer]: ['accent'],
    [ROUTES.recordingDetail]: ['id'],
    [ROUTES.collectionDetail]: ['id', 'topic_id', 'preset', 'mode', 'dialect', 'concept'],
    [ROUTES.record]: ['entry_id', 'sense_id', 'pron_id', 'tab', 'quick'],
    [ROUTES.collections]: ['search', 'shelf'],
    [ROUTES.articleDetail]: ['id'],
    [ROUTES.circleDetail]: ['id'],
    [ROUTES.userDetail]: ['id'],
    [ROUTES.phonologyFilter]: ['dialect', 'tool', 'quiz'],
  };
  return keys[path] || [];
}

export function productSwitchUrl(target, location, base = '/', params = null) {
  if (!validTarget(target)) return null;
  const path = appRoutePath(location.pathname, base);
  if (path !== '/' && !Object.values(ROUTES).includes(path)) {
    return new URL(base, target.origin).href;
  }
  const safePath = path === ROUTES.notFound || path.startsWith('/pages/login/') ? '/' : path;
  const url = new URL(`${base.replace(/\/$/, '')}${safePath}`, target.origin);
  const query = params
    ? new URLSearchParams(Object.entries(params).filter(([, value]) => (
      value !== undefined && value !== null && value !== ''
    )))
    : new URLSearchParams(location.search);
  publicQueryKeys(safePath).forEach((key) => {
    query.getAll(key).forEach((value) => url.searchParams.append(key, value));
  });
  return url.href;
}

export function switchProductProfile(targetKey, params = null) {
  if (typeof window === 'undefined') return;
  const target = productProfile.switchTargets.find(({ key }) => key === targetKey);
  if (!target) return;
  const url = productSwitchUrl(target, window.location, import.meta.env.BASE_URL, params);
  if (url) window.location.assign(url);
}
