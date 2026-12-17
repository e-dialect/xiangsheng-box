import { reactive } from 'vue';
import { APP_NAME, HINGHWA_CREDIT, HINGHWA_NAME } from '@/const/branding';
import { BASE_URL } from '@/const/urls';
import { appRoutePath, ROUTES } from '@/services/navigation';

const endpoint = '/site-settings/product-profile';
const localDialect = '闽.莆仙';
const compiledName = import.meta.env.VITE_PRODUCT_NAME || '';
const compiledCredit = import.meta.env.VITE_PRODUCT_CREDIT || '';
const homeSectionKeys = ['tools', 'featured', 'entries', 'recordings', 'collections'];
const defaultHomeSections = ['tools', 'featured'];

export const LOCAL_TOOL_OPTIONS = Object.freeze([
  { id: 'pinyin', label: '拼音方案' },
  { id: 'quiz', label: '聪明花开' },
  { id: 'kinship', label: '亲戚计算器' },
]);

const toolIds = LOCAL_TOOL_OPTIONS.map(({ id }) => id);

function orderedKeys(value, fallback, known) {
  if (!Array.isArray(value)) return [...fallback];
  return [...new Set(value.filter((key) => known.includes(key)))];
}
const profileKey = /^[a-z][a-z0-9-]{0,39}$/;
const compiledStation = profileKey.test(import.meta.env.VITE_BOX_STATION || '')
  ? import.meta.env.VITE_BOX_STATION : '';

const stationDialect = import.meta.env.VITE_PRODUCT_DIALECT || (compiledStation === 'pxm' ? localDialect : '');

const fallbackHosts = new Map([
  ['box.test.example.invalid', 'box'],
  ['pxm.test.example.invalid', 'pxm'],
  ['pxm.example.invalid', 'pxm'],
]);

const stationFallbacks = {
  box: { name: '乡声集盒内测版', local_tools_dialect: localDialect },
  pxm: {
    name: HINGHWA_NAME,
    credit: HINGHWA_CREDIT,
    default_dialect: localDialect,
    local_tools_dialect: localDialect,
  },
};

export function fallbackProductProfile(hostname = '', compiledKey = '') {
  const key = compiledStation || fallbackHosts.get(hostname.toLowerCase()) || compiledKey;
  const fallback = Object.prototype.hasOwnProperty.call(stationFallbacks, key)
    ? stationFallbacks[key] : null;
  return {
    key: fallback ? key : 'general',
    name: compiledName || APP_NAME,
    credit: '',
    default_dialect: '',
    local_tools_dialect: '',
    home_sections: [...defaultHomeSections],
    enabled_tools: [...toolIds],
    featured: [],
    version: null,
    switchTargets: [],
    ...fallback,
    ...(compiledStation ? {
      key: compiledStation,
      name: compiledStation === 'pxm' ? HINGHWA_NAME : compiledName || fallback?.name || APP_NAME,
      credit: compiledStation === 'pxm' ? HINGHWA_CREDIT : compiledCredit || '',
      default_dialect: stationDialect,
      local_tools_dialect: stationDialect || fallback?.local_tools_dialect || '',
    } : {}),
  };
}

function configuredClientKey() {
  const key = import.meta.env.VITE_BOX_PRODUCT_PROFILE || compiledStation;
  return profileKey.test(key) ? key : '';
}

export const productProfile = reactive(fallbackProductProfile(
  typeof window === 'undefined' ? '' : window.location.hostname,
  configuredClientKey(),
));

export function enabledLocalTools() {
  return productProfile.enabled_tools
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
        && profileKey.test(profile.key) && typeof profile.name === 'string' && profile.name
        && (!fixedStation || profile.key === compiledStation)) {
        const targets = response.data.switch_targets;
        Object.assign(productProfile, {
          key: fixedStation ? compiledStation : profile.key,
          name: profile.key === 'pxm' ? HINGHWA_NAME : (fixedStation && compiledName) || profile.name,
          credit: profile.key === 'pxm' ? HINGHWA_CREDIT : (fixedStation && compiledCredit) || profile.credit || '',
          default_dialect: fixedStation ? stationDialect : (profile.default_dialect || ''),
          local_tools_dialect: (fixedStation && stationDialect) || profile.local_tools_dialect || '',
          home_sections: orderedKeys(profile.home_sections, defaultHomeSections, homeSectionKeys),
          enabled_tools: orderedKeys(profile.enabled_tools, toolIds, toolIds),
          featured: Array.isArray(profile.featured) ? profile.featured : [],
          version: profile.version,
          switchTargets: !fixedStation && h5 && Array.isArray(targets)
            ? targets.filter(validTarget).map((target) => (
              target.key === 'pxm' ? { ...target, name: HINGHWA_NAME } : target
            )) : [],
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
    [ROUTES.record]: ['entry_id', 'sense_id', 'pron_id', 'tab'],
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
