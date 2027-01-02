import { reactive, shallowReactive } from 'vue';
import { PANEL_PATHS, ROUTES } from '@/routers/pages';
import { notify } from '@/services/feedback';

export { PANEL_PATHS };

// The open pane is scoped to a real page instance. Hidden pages on the Uni
// stack keep their own scroll, selection and return history.
const sharedKeys = {
  characters: ['text', 'dialect'],
  sounds: ['tool', 'dialect'],
  accents: ['left', 'right', 'tab'],
  conceptsIndex: ['q', 'mode', 'source_id'],
  voiceLookup: ['mode', 'accent'],
  synthesizer: ['accent'],
  exams: [],
  collections: ['shelf', 'dialect', 'search'],
  entry: ['id', 'sense', 'reading', 'basis', 'comment', 'root'],
  concept: ['id', 'code', 'place', 'layer', 'compare', 'view', 'point', 'writing'],
  word: ['writing', 'entry', 'reading', 'concept', 'from_concept', 'point', 'dialect', 'basis'],
  collection: ['id', 'topic_id', 'preset', 'mode', 'dialect', 'concept', 'section'],
  recording: ['id', 'comment', 'root', 'share_kind'],
  article: ['id', 'mode'],
  record: ['entry_id', 'pron_id', 'sense_id', 'dialect_id', 'circle_id', 'tab', 'quick'],
};

const workingTools = new Set([
  'characters', 'sounds', 'accents', 'conceptsIndex', 'voiceLookup', 'synthesizer', 'exams', 'collections',
]);

// Tools own editable inputs and loaded results. Public content readers, account
// pages and the recording editor have their own visibility and refresh rules.
export function keepsToolState(target) {
  return !target?.local && workingTools.has(target?.key);
}

// Account views are opened by a real menu action only. A URL can restore
// a public shelf, but cannot enter the private shelf or carry a draft ID.
const accountViews = ['contributions', 'bookmarks', 'drafts'];
export const AUTO_SPLIT_MIN_WIDTH = 640;
export const FORCED_SPLIT_MIN_WIDTH = 600;

const LAYOUT_KEY = 'ui_reading_layout';
export const LAYOUT_CHOICES = Object.freeze([
  { key: 'auto', label: '自动' },
  { key: 'single', label: '单栏' },
  { key: 'split', label: '双栏' },
]);

export const layoutState = reactive({
  mode: 'auto',
  width: 0,
  isSplitView: false,
  activeAxis: 'listen',
  masterState: {},
  detailTarget: null,
});
const frames = new Set();
let installed = false;
let sequence = 0;
let regularDetail = null;
let modifiedClick = null;
const currentPage = () => {
  const pages = typeof getCurrentPages === 'function' ? getCurrentPages() : [];
  return pages[pages.length - 1];
};
const pathOf = (page) => `/${String(page?.route || '').replace(/^\//, '')}`;
const latest = () => [...frames].reverse()
  .find((frame) => !frame.page || frame.page === currentPage());
export const paneKeyFor = (path) => Object.keys(PANEL_PATHS)
  .find((key) => PANEL_PATHS[key] === path);

// Only the mounted pane can supply a public share card. Do not share
// unverified deep-link parameters, a stale selection or a private draft.
export function bindPaneShare(target, create) {
  const frame = latest();
  if (!frame) return () => {};
  const binding = { token: target.token, create };
  frame.share = binding;
  return () => {
    if (frame.share === binding) frame.share = null;
  };
}

export function paneShareMessage() {
  const frame = latest();
  if (!frame?.share || frame.share.token !== frame.detailTarget?.token) return null;
  const message = frame.share.create();
  if (!message?.path) return null;
  const key = paneKeyFor(message.path.split('?')[0]);
  if (!key) return null;
  // Moments opens the parent page, while a chat opens the standalone route.
  const query = String(message.query || '').split('&').filter(Boolean)
    .map((pair) => `detail_${pair}`);
  return { ...message, query: [`detail=${key}`, ...query].join('&') };
}

// Reader-only state travels with a pane or a direct route, not on a generated share card.
const readerFields = ['sheet', 'proof_id'];
const entryCursor = ['reading', 'sense', ...readerFields];
sharedKeys.entry.push(...readerFields);

function publicParams(key, source) {
  return Object.fromEntries((sharedKeys[key] || []).flatMap((name) => {
    const value = source?.[name];
    if (!['string', 'number'].includes(typeof value) || !String(value) || String(value).length > 160) return [];
    if (/^(?:id|\w+_id|sense|reading|entry|root|comment|section|from_concept)$/.test(name) && !/^[1-9]\d{0,18}$/.test(value)) return [];
    if (name === 'sheet' && !['regions', 'family'].includes(value)) return [];
    if (name === 'share_kind' && value !== 'recording') return [];
    if (name === 'tab' && key === 'record' && !['record', 'correct', 'write'].includes(value)) return [];
    if (name === 'quick' && (key !== 'record' || String(value) !== '1')) return [];
    return [[name, String(value)]];
  }));
}

function nativeSupported(key) {
  // #ifdef H5
  if (typeof window !== 'undefined') return true;
  // #endif
  return ['entry', 'concept', 'word', 'collection', 'recording', 'article'].includes(key);
}

function targetFor(key, params, { fromMenu = false } = {}) {
  if (!Object.prototype.hasOwnProperty.call(PANEL_PATHS, key) || !nativeSupported(key)) return null;
  const mine = key === 'collections' && [true, 'true'].includes(params.mine);
  const local = accountViews.includes(key) || mine;
  if (local && !fromMenu) return null;
  const safe = mine ? { mine: 'true' } : publicParams(key, params);
  const required = {
    characters: true,
    sounds: ['sounds', 'pinyin'].includes(safe.tool),
    conceptsIndex: true,
    voiceLookup: true,
    synthesizer: true,
    exams: true,
    contributions: true,
    bookmarks: true,
    drafts: true,
    collections: !params.mode,
    accents: true,
    entry: safe.id,
    recording: safe.id,
    article: safe.id,
    word: safe.writing,
    concept: safe.id || safe.code,
    collection: safe.id || safe.topic_id || ['kinship', 'daily-expressions'].includes(safe.preset),
    record: safe.entry_id || safe.tab,
  };
  if (!required[key]) return null;
  sequence += 1;
  return {
    key, path: PANEL_PATHS[key], params: safe, token: sequence, local,
  };
}

function stateForUrl(options = {}) {
  const key = options.detail;
  if (!Object.prototype.hasOwnProperty.call(sharedKeys, key)) return null;
  const params = Object.fromEntries(sharedKeys[key].map((name) => [name, options[`detail_${name}`]]));
  return targetFor(key, params);
}

export function detailQuery(target) {
  if (!target || target.inlineRecord || target.local) return {};
  return {
    detail: target.key,
    ...Object.fromEntries(Object.entries(target.params).map(([key, value]) => [`detail_${key}`, value])),
  };
}

function syncUrl(frame, push = false) {
  // #ifdef H5
  if (typeof window === 'undefined' || !window.history?.replaceState || !frame.currentUrl) return;
  const url = new URL(window.location.href);
  if (url.pathname !== frame.currentUrl) return;
  [...url.searchParams.keys()].filter((key) => key === 'detail' || key.startsWith('detail_'))
    .forEach((key) => url.searchParams.delete(key));
  if (frame.axis === 'search' && frame.masterState.query) {
    ['keywords', 'key', 'filters', 'mode', 'sound_scope', 'dialect', 'dialect_id',
      'dialect_scope', 'sharedKeyword', 'sound_lookup', 'has_recording'].forEach((name) => url.searchParams.delete(name));
    Object.entries(frame.masterState.query).forEach(([k, v]) => url.searchParams.set(k, v));
  }
  const detail = frame.detailTarget;
  Object.entries(detailQuery(detail)).forEach(([key, value]) => url.searchParams.set(key, value));
  const state = { ...(window.history.state || {}), boxFrame: frame.id, boxLevel: frame.level };
  // Vue Router reuses state.current to save the previous URL on navigateTo.
  // Keep its base-relative path, and only update the committed master search.
  if (frame.axis === 'search' && frame.masterState.query && !detail
    && typeof state.current === 'string') {
    const route = state.current.split(/[?#]/u)[0];
    if (route === ROUTES.search && url.pathname.endsWith(route)) {
      state.current = route + url.search + url.hash;
    }
  }
  if (push) window.history.pushState(state, '', url.href);
  else window.history.replaceState(state, '', url.href);
  // #endif
}

// Store only the same public query parameters used by search sharing.
// Never forward draft text, upload handles or the current user's IDs.
export function rememberSearchQuery(params = {}) {
  const frame = latest();
  if (!frame || frame.axis !== 'search') return;
  const keys = ['key', 'filters', 'mode', 'sound_scope', 'dialect'];
  frame.masterState.query = Object.fromEntries(keys.flatMap((name) => (
    typeof params[name] === 'string' && params[name] ? [[name, params[name]]] : []
  )));
  syncUrl(frame);
}

function syncFrame(frame) {
  layoutState.activeAxis = frame.axis;
  layoutState.detailTarget = frame.detailTarget;
  layoutState.masterState = frame.masterState;
}

function display(activeFrame, target, { push = true } = {}) {
  const frame = activeFrame;
  if (push) {
    frame.previous.push(frame.detailTarget);
    frame.level += 1;
  }
  frame.detailTarget = target;
  syncFrame(frame);
  syncUrl(frame, push);
}

export function detailForPage(page = currentPage()) {
  if (!page) return null;
  const frame = [...frames].reverse().find((item) => item.page === page);
  return frame?.detailTarget || (page === currentPage() ? latest()?.detailTarget : null);
}

export function returnToMaster() {
  const frame = latest();
  if (!frame?.detailTarget) return;
  // #ifdef H5
  if (typeof window !== 'undefined' && frame.level > 0
    && window.history?.state?.boxFrame === frame.id) {
    frame.previous[0] = null;
    window.history.go(-frame.level);
    return;
  }
  // #endif
  frame.previous.length = 0;
  frame.level = 0;
  display(frame, null, { push: false });
}

function finishPaneClose(activeFrame) {
  const frame = activeFrame;
  // #ifdef H5
  if (typeof window !== 'undefined' && frame.level > 0 && window.history?.state?.boxFrame === frame.id) {
    const target = frame.detailTarget;
    if (target.inlineRecord && target.paneHistoryClosing) return true;
    if (target.inlineRecord) target.paneHistoryClosing = true;
    window.history.back();
    return true;
  }
  // #endif
  frame.level = Math.max(0, frame.level - 1);
  display(frame, frame.previous.pop() || null, { push: false });
  return true;
}

export function closeDetailPane(frame = latest()) {
  const target = frame?.detailTarget;
  if (!target) return false;
  if (!target.inlineRecord || target.dismissApproved || !target.beforeDismiss) {
    if (target.inlineRecord) target.dismissApproved = true;
    return finishPaneClose(frame);
  }
  if (target.dismissPending) return true;
  target.dismissPending = true;
  Promise.resolve().then(() => target.beforeDismiss()).then((ready) => {
    if (!ready || frame.detailTarget !== target || !frames.has(frame)) return;
    target.dismissApproved = true;
    finishPaneClose(frame);
  }).catch(() => {
    if (frame.detailTarget === target) notify({ title: '草稿暂未保存，请保留本页重试' });
  })
    .finally(() => { target.dismissPending = false; });
  return true;
}

function handlePop(event) {
  const frame = latest();
  if (!frame || !frame.currentUrl || window.location.pathname !== frame.currentUrl
    || event.state?.boxFrame !== frame.id) return;
  const level = event.state.boxLevel;
  if (!Number.isInteger(level) || level < 0) return;
  const target = frame.detailTarget;
  if (frame.level === level) {
    if (target?.restoringInlineRecord) {
      event.stopImmediatePropagation();
      target.restoringInlineRecord = false;
      closeDetailPane(frame);
    }
    return;
  }
  event.stopImmediatePropagation();
  if (level < frame.level && target?.inlineRecord && !target.dismissApproved) {
    // Keep the live editor mounted until it says that recording has stopped
    // and its changes are recoverable. This also handles the browser Back key.
    target.restoringInlineRecord = true;
    window.history.go(frame.level - level);
    return;
  }
  if (level < frame.level) {
    frame.detailTarget = frame.previous[level] || null;
    frame.previous.splice(level);
  } else {
    frame.previous.push(frame.detailTarget);
    frame.detailTarget = stateForUrl(
      Object.fromEntries(new URL(window.location.href).searchParams),
    );
  }
  frame.level = level;
  syncFrame(frame);
  syncUrl(frame);
}

export function registerPaneFrame(axis, params = {}) {
  const page = currentPage();
  const options = page?.options || page?.$page?.options || params;
  let currentUrl = '';
  let initial = stateForUrl(options);
  // #ifdef H5
  if (typeof window !== 'undefined' && window.location?.href) {
    currentUrl = window.location.pathname;
    initial = stateForUrl(
      Object.fromEntries(new URL(window.location.href).searchParams),
    ) || initial;
  }
  // #endif
  sequence += 1;
  const frame = shallowReactive({
    id: sequence,
    axis,
    page,
    currentUrl,
    masterState: reactive({ scrollTop: 0 }),
    active: true,
    detailTarget: initial,
    previous: [],
    level: 0,
  });
  frames.add(frame);
  syncFrame(frame);
  syncUrl(frame);
  return frame;
}

export function setPanePageActive(page, active) {
  frames.forEach((frame) => {
    if (frame.page === page || frame.page?.$vm === page) Object.assign(frame, { active });
  });
}

export function removePaneFrame(frame) {
  frames.delete(frame);
  if (regularDetail?.frame === frame) regularDetail = null;
  const top = latest();
  if (top) syncFrame(top);
  else if (!frames.size) layoutState.detailTarget = null;
}

export function presentDetail(path, params = {}, options = {}) {
  const frame = latest();
  if (options.reset || options.standalone) return false;
  const key = paneKeyFor(path);
  if (key === 'recording' && options.replace && frame?.detailTarget?.inlineRecord) {
    // The existing editor requests this replacement after a successful submission.
    frame.detailTarget.dismissApproved = true;
    return closeDetailPane(frame);
  }
  const inlineRecord = options.inlineRecord === true && frame?.axis === 'listen'
    && key === 'record' && !frame.detailTarget && typeof window !== 'undefined';
  // Local editors and assignments carry context omitted from public URLs.
  // Their own route owns the draft and determines who may resume it.
  if (key === 'record' && (params.draft_id || params.prompt)) return false;
  const sibling = options.replace && options.sibling === true && key !== 'record';
  if (!key || (options.replace && !sibling)) return false;
  const target = targetFor(key, params, { fromMenu: true });
  if (!target) return false;
  // #ifdef H5
  // Only open public, allow-listed parameters during the actual click dispatch.
  if (modifiedClick?.eventPhase && !options.replace && !target.local && key !== 'record') {
    const mount = (import.meta.env.BASE_URL || '/').replace(/\/$/u, '');
    const url = new URL(mount + target.path, window.location.origin);
    Object.entries(target.params).forEach(([name, value]) => url.searchParams.set(name, value));
    window.open(url.href, '_blank', 'noopener,noreferrer');
    return true;
  }
  // #endif
  if (!frame) {
    // A phone may unfold after redirectTo has replaced a standalone detail.
    if (sibling && regularDetail?.target.key === key && pathOf(currentPage()) === path) {
      regularDetail.target = target;
    }
    return false;
  }
  if (sibling && frame.detailTarget?.key !== key) return false;
  if (!layoutState.isSplitView && !frame.detailTarget && !inlineRecord) {
    regularDetail = target.local ? null : { frame, target };
    return false;
  }
  if (inlineRecord) {
    target.inlineRecord = true;
    target.focusOrigin = window.document.activeElement;
  }
  // A second click on the still-visible master must never replace a live
  // editor. New targets may use the normal page stack above it.
  if (frame.detailTarget?.key === 'record') {
    return key === 'record' && JSON.stringify(frame.detailTarget.params) === JSON.stringify(target.params);
  }
  if (frame.detailTarget?.key === key
    && JSON.stringify(frame.detailTarget.params) === JSON.stringify(target.params)) return true;
  // Repeated choices in the visible list share a single history entry.
  const neighbour = options.fromList && key === frame.detailTarget?.key && key !== 'record';
  display(frame, target, { push: !(sibling || neighbour) });
  return true;
}

// Remember the selected directory row across a nested detail and Back.
// Keep only the public numeric cursor, never recording URLs or draft content.
export function rememberCollectionSection(id, section) {
  const frame = latest();
  const target = frame?.detailTarget || regularDetail?.target;
  if (target?.key !== 'collection' || !id || target.params.id !== String(id)) return;
  target.params = publicParams('collection', { ...target.params, section });
  if (frame) syncUrl(frame);
}

export function rememberTopicSelection(id, mode, concept) {
  const frame = latest();
  const target = frame?.detailTarget;
  if (target?.key !== 'collection' || !id || target.params.topic_id !== String(id)) return;
  target.params = publicParams('collection', { ...target.params, mode, concept });
  syncUrl(frame);
}

// A change inside the current reader must survive a new detail, Back and
// folding. Keep the host token to avoid reloading the page or losing drafts.
export function updateReadingSelection(path, changes, writing = '') {
  const key = paneKeyFor(path);
  if (key !== 'entry' && key !== 'word') return false;
  const frame = latest();
  const target = frame ? layoutState.detailTarget : regularDetail?.target;
  if (!target || target.key !== key
    || (frame && target.token !== frame.detailTarget?.token)) return false;
  if (!frame && pathOf(currentPage()) !== path) return false;
  const fields = key === 'word' ? ['entry', 'reading', 'point', 'dialect', 'basis'] : entryCursor;
  const allowed = Object.fromEntries(fields.filter((name) => name in changes)
    .map((name) => [name, changes[name]]));
  if (key === 'word' && writing && writing.length <= 160) allowed.writing = writing;
  target.params = publicParams(key, { ...target.params, ...allowed });
  if (frame) syncUrl(frame);
  return Boolean(frame);
}

function liftDetail() {
  const page = currentPage();
  const path = pathOf(page);
  const key = paneKeyFor(path);
  // Stateful tools may have started from another tab or changed tabs since
  // onLoad. Recreating them from route params would lose the in-memory session.
  if (!key || key === 'record' || keepsToolState({ key }) || accountViews.includes(key)) return;
  const pages = getCurrentPages();
  const previous = pages[pages.length - 2];
  let options = page?.options || page?.$page?.options || {};
  // #ifdef H5
  if (typeof window !== 'undefined' && window.location?.href) {
    const url = new URL(window.location.href);
    const query = Object.fromEntries(url.searchParams);
    options = { ...query, ...options };
    // A direct entry can have changed its reading since Uni created the page.
    // Only carry the current public cursor for that exact route and entry.
    if (key === 'entry' && url.pathname.endsWith(path) && query.id === String(options.id)) {
      entryCursor.forEach((field) => { options[field] = query[field]; });
    }
  }
  // #endif
  if (key === 'collection' && (options.preset === 'kinship' || options.mode === 'calculator')) return;
  const origin = regularDetail?.frame;
  if (origin && origin.page === previous && regularDetail.target.path === path) {
    const { target } = regularDetail;
    regularDetail = null;
    uni.navigateBack({
      delta: 1,
      success: () => {
        // Uni reports success before H5 history has actually returned to the list.
        // Wait for the route event before writing the detail into that history.
        const resume = (attempt = 0) => {
          if (!frames.has(origin)) return;
          // #ifdef H5
          if (typeof window !== 'undefined' && window.location.pathname !== origin.currentUrl && attempt < 30) {
            setTimeout(() => resume(attempt + 1), 20);
            return;
          }
          // #endif
          if (origin === latest()) display(origin, target);
        };
        resume();
      },
    });
    return;
  }
  if (pages.length !== 1) return;
  const target = targetFor(key, options);
  if (!target) return;
  const query = Object.entries(detailQuery(target)).map(([k, v]) => `${k}=${encodeURIComponent(v)}`).join('&');
  const master = ['article', 'recording'].includes(key) ? ROUTES.home : ROUTES.search;
  uni.redirectTo({ url: `${master}?${query}` });
}

// Work in usable CSS pixels. A high-density unfolded screen can be much
// narrower than a tablet. Don't change modes on pinch zoom or soft keyboard.
export function shouldSplit(width, mode = 'auto') {
  if (mode === 'single') return false;
  return width >= (mode === 'split' ? FORCED_SPLIT_MIN_WIDTH : AUTO_SPLIT_MIN_WIDTH);
}

export function resizeLayout(width) {
  const value = Number(width);
  if (!Number.isFinite(value) || value <= 0) return;
  const wasSplit = layoutState.isSplitView;
  layoutState.width = value;
  layoutState.isSplitView = shouldSplit(value, layoutState.mode);
  if (!wasSplit && layoutState.isSplitView) liftDetail();
}

export function setLayoutMode(mode) {
  if (!LAYOUT_CHOICES.some((choice) => choice.key === mode)) return;
  layoutState.mode = mode;
  resizeLayout(layoutState.width);
  try { uni.setStorageSync(LAYOUT_KEY, mode); } catch { /* use for this session */ }
}

export function installLayout() {
  if (installed || typeof uni === 'undefined') return;
  installed = true;
  try {
    const mode = uni.getStorageSync?.(LAYOUT_KEY);
    if (LAYOUT_CHOICES.some((option) => option.key === mode)) layoutState.mode = mode;
  } catch { /* device storage is optional */ }
  const update = (event) => {
    let width = event?.size?.windowWidth || event?.windowWidth;
    // #ifdef H5
    if (typeof window !== 'undefined') {
      width = window.document?.documentElement?.clientWidth || window.innerWidth || width;
    }
    // #endif
    if (!width) width = uni.getWindowInfo?.().windowWidth || uni.getSystemInfoSync?.().windowWidth;
    resizeLayout(width);
  };
  update();
  uni.onWindowResize?.(update);
  // #ifdef H5
  if (typeof window !== 'undefined') {
    window.addEventListener('click', (event) => {
      if (!event.ctrlKey && !event.metaKey) return;
      modifiedClick = event;
      setTimeout(() => { modifiedClick = null; }, 0);
    }, true);
    window.addEventListener('resize', update);
    window.addEventListener('pageshow', update);
    window.addEventListener('orientationchange', update);
    window.visualViewport?.addEventListener?.('resize', update);
    // Some foldables reflow the layout viewport without a window resize.
    const root = window.document?.documentElement;
    if (root && window.ResizeObserver) new window.ResizeObserver(update).observe(root);
    window.addEventListener('popstate', handlePop, true);
  }
  // #endif
}

// A direct detail link can be the first mounted page after app launch.
export function dockStandaloneDetail() {
  if (layoutState.isSplitView && !latest()) liftDetail();
}
