import { ROUTES, routeDestination } from '@/services/navigation';
import { publicSearchShareParams, readPublicSearchFilters } from '@/services/publicSearchFilters';

export const HISTORY_TABS = Object.freeze(['liked', 'articles', 'recordings', 'words', 'comments', 'private', 'corrections']);

function paramKeys(path) {
  return new Map([
    [ROUTES.home, []], [ROUTES.search, ['key', 'filters', 'mode', 'sound_scope']],
    [ROUTES.entryDetail, ['id', 'comment', 'root', 'sense', 'reading']],
    [ROUTES.recordingDetail, ['id', 'comment', 'root']],
    [ROUTES.contributionHub, []],
    [ROUTES.articles, []], [ROUTES.articleDetail, ['id', 'mode']],
    [ROUTES.media, []], [ROUTES.rewards, ['mode']], [ROUTES.records, ['tab']],
    [ROUTES.collectionDetail, ['id']], [ROUTES.phonologyFilter, ['tool', 'dialect']],
    [ROUTES.circleList, []], [ROUTES.circleDetail, ['id']],
    [ROUTES.userDetail, ['id']], [ROUTES.mine, []],
  ]).get(path);
}

const searchViews = new WeakMap();
let pendingSearch;
let recentReturn;

export function livePages() {
  return typeof getCurrentPages === 'function' ? getCurrentPages() : [];
}

function pathOf(page) {
  return `/${String(page?.route || '').replace(/^\//, '')}`;
}

export function rememberSearchView(params, scrollTop, pageCount) {
  const pages = livePages();
  const page = pages[pages.length - 1];
  if (page) searchViews.set(page, { params, scrollTop, pageCount });
}

export function takeSearchViewport() {
  const view = pendingSearch;
  pendingSearch = null;
  return view;
}

function publicPage(path, source = {}, view = {}) {
  const keys = paramKeys(path);
  if (!keys) return null;
  const params = {};
  keys.forEach((key) => {
    const value = source[key];
    if (value != null && value !== '' && ['string', 'number'].includes(typeof value)) {
      params[key] = String(value);
    }
  });
  if (keys.includes('id') && !/^[1-9]\d*$/.test(params.id)) return null;
  if (path === ROUTES.articleDetail && params.mode !== 'comments') delete params.mode;
  if (path === ROUTES.records && !HISTORY_TABS.includes(params.tab)) delete params.tab;
  if (path === ROUTES.rewards && params.mode !== 'history') delete params.mode;
  ['reading', 'sense'].forEach((key) => {
    if (!/^[1-9]\d*$/.test(params[key])) delete params[key];
  });
  if (path === ROUTES.search) {
    const safe = publicSearchShareParams(params.key, readPublicSearchFilters(params.filters));
    if (['literal', 'concept', 'sound', 'example'].includes(params.mode)) safe.mode = params.mode;
    if (safe.mode === 'sound' && params.sound_scope === 'cross_accent') {
      safe.sound_scope = 'cross_accent';
    }
    return {
      path,
      params: safe,
      scrollTop: Math.max(0, Number(view.scrollTop) || 0),
      pageCount: Math.max(1, Number(view.pageCount) || 1),
    };
  }
  return { path, params };
}

export function publicTrail() {
  return livePages().map((page) => {
    const options = page.options || page.$page?.options || {};
    const view = searchViews.get(page);
    return publicPage(pathOf(page), view?.params || options, view || {});
  }).filter(Boolean).slice(-3);
}

export function readTrail(intent) {
  if (!Array.isArray(intent?.trail)) return [];
  return intent.trail.slice(-3).map((item) => publicPage(item?.path, item?.params, item))
    .filter(Boolean);
}

function pageMatches(page, destination) {
  if (pathOf(page) !== `/${destination.route}`) return false;
  const options = page.options || page.$page?.options || {};
  const query = destination.url.split('?')[1] || '';
  return query.split('&').filter(Boolean).every((pair) => {
    const [key, value] = pair.split('=').map(decodeURIComponent);
    const effective = searchViews.get(page)?.params || options;
    return String(effective?.[key] ?? '') === value;
  });
}

// Keep public navigation separate from private editor contents, which a form consumes on load.
export function rememberReturn(destination, trail) {
  recentReturn = destination ? { destination, trail, at: Date.now() } : null;
}

export function unavailableReturn() {
  if (!recentReturn || Date.now() - recentReturn.at > 120000) return null;
  const pages = livePages();
  if (!pageMatches(pages[pages.length - 1], recentReturn.destination)) return null;
  const { trail, destination } = recentReturn;
  recentReturn = null;
  const parents = trail.filter((item) => {
    const candidate = routeDestination(item.path, item.params);
    // Match the object even if a preserved reply anchor adds extra query fields.
    return !pageMatches({ route: candidate.route, options: item.params }, destination);
  });
  const source = parents[parents.length - 1];
  const target = source
    ? routeDestination(source.path, source.params) : routeDestination(ROUTES.search);
  return { target, parents };
}

export function returnToTask(destination, trail, { reuse = true } = {}) {
  rememberReturn(destination, trail);
  const pages = livePages();
  const previous = pages.slice(0, -1);
  const lastMatch = (target) => previous.map((page) => pageMatches(page, target)).lastIndexOf(true);
  const index = reuse ? lastMatch(destination) : -1;
  if (index >= 0) {
    uni.navigateBack({ delta: pages.length - 1 - index });
    return;
  }
  const history = trail.map((view) => ({ ...routeDestination(view.path, view.params), view }));
  const target = { ...destination };
  if (history[history.length - 1]?.url === target.url) target.view = history.pop().view;
  const parent = history[history.length - 1];
  if (!parent) {
    if (target.view?.path === ROUTES.search) pendingSearch = target.view;
    if (!reuse && lastMatch(target) >= 0) uni.reLaunch({ url: target.url });
    else uni.redirectTo({ url: target.url });
    return;
  }
  if (previous.length && pageMatches(previous[previous.length - 1], parent)) {
    uni.redirectTo({ url: target.url });
    return;
  }
  const steps = [...history, target];
  function openStep(i) {
    const step = steps[i];
    if (step.view?.path === ROUTES.search) pendingSearch = step.view;
    const next = () => { if (i + 1 < steps.length) openStep(i + 1); };
    if (i === 0) uni.reLaunch({ url: step.url, success: next });
    else uni.navigateTo({ url: step.url, success: next });
  }
  openStep(0);
}
