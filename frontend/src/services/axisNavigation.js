import { requireAuth } from '@/services/authGuard';
import { notify } from '@/services/feedback';
import { currentRoute, openPage, ROUTES } from '@/services/navigation';
import { detailForPage, layoutState, returnToMaster } from '@/services/layoutState';

// The glyph and its caption are one destination, including on a compact rail.
export const MAIN_AXES = Object.freeze([
  {
    key: 'listen', label: '听', name: '乡音', ariaLabel: '听乡音',
  },
  {
    key: 'search', label: '查', name: '词条', ariaLabel: '查词条',
  },
  {
    key: 'record', label: '录', name: '语料', ariaLabel: '录语料',
  },
  {
    key: 'me', label: '我', name: '账户', ariaLabel: '我的账户',
  },
]);

// The same destination can be active on an inner page. Pressing its tab
// there returns to the corresponding root rather than silently doing nothing.
const paths = () => ({
  listen: ROUTES.home, search: ROUTES.search, record: ROUTES.contributionHub, me: ROUTES.mine,
});
const normalize = (path = '') => `/${String(path).split(/[?#]/, 1)[0].replace(/^\/+/, '')}`;
const route = (page) => normalize(page?.route || page?.$page?.route);
const pages = () => (typeof getCurrentPages === 'function' ? getCurrentPages() : []);
const guards = new WeakMap();

export function axisForPage(path = currentRoute()) {
  const value = normalize(path);
  if (value === ROUTES.recordingDetail) return 'listen';
  if (value.startsWith('/pages/recordings/')) return 'record';
  if (/^\/pages\/(?:users|login|mails|curation|incentives|media)\//.test(value)) return 'me';
  if (value === ROUTES.search || /^\/pages\/(?:entries|collections|concepts|phonology|exams)\//.test(value)) {
    return 'search';
  }
  return 'listen';
}

export function registerAxisGuard(check) {
  const stack = pages();
  const page = stack[stack.length - 1];
  if (!page) return () => {};
  guards.set(page, check);
  return () => {
    if (guards.get(page) === check) guards.delete(page);
  };
}

function hasWork(page) {
  const value = route(page);
  return value === ROUTES.record || value === ROUTES.mailSend || value === ROUTES.exams
    || ['record', 'exams'].includes(detailForPage(page)?.key);
}

function showSearchKeyboard(page) {
  const vm = page?.$vm || page;
  if (!vm || !('focusSearch' in vm)) return;
  Reflect.set(vm, 'focusSearch', false);
  Promise.resolve().then(() => Reflect.set(vm, 'focusSearch', true));
}

export const AXIS_SHORTCUTS = Object.freeze({
  listen: [
    { label: '乡音首页', path: ROUTES.home },
    { label: '方言圈', path: ROUTES.circleList },
  ],
  search: [
    { label: '概念索引', path: ROUTES.concepts },
    { label: '集盒目录', path: ROUTES.collections },
  ],
  record: [
    { label: '语料贡献方式', path: ROUTES.contributionHub },
    { label: '自由随手录', path: ROUTES.record },
  ],
  me: [
    { label: '外观设置', path: ROUTES.appearanceSettings },
    { label: '装扮中心', path: ROUTES.themeCenter },
  ],
});

function blockedByEditor(page) {
  const message = guards.get(page)?.();
  if (message) notify({ title: message });
  return Boolean(message);
}

export function switchAxis(axis) {
  const roots = paths();
  if (!Object.prototype.hasOwnProperty.call(roots, axis)) return;
  const path = roots[axis];
  const stack = pages();
  const top = stack[stack.length - 1];
  const pane = detailForPage(top);
  const current = top ? route(top) : normalize(currentRoute());
  if (blockedByEditor(top)) return;
  const exam = pane?.key === 'exams';
  if (current === path && pane?.key !== 'record' && (!exam || layoutState.isSplitView)) {
    if (pane && !exam) returnToMaster();
    if (axis === 'search') showSearchKeyboard(top);
    return;
  }
  // Keep the current draft and exam alive across a dictionary detour. Reuse
  // the nearest root on the stack, but never pop through an unfinished task.
  const login = current.startsWith('/pages/login/');
  let saved = -1;
  let prior = -1;
  for (let i = stack.length - 1; i >= 0; i -= 1) {
    const page = stack[i];
    const editor = route(page) === ROUTES.record || detailForPage(page)?.key === 'record';
    if (i < stack.length - 1 && (route(page) === path || (axis === 'record' && editor))) {
      prior = i;
      break;
    }
    if (hasWork(page)) {
      saved = i;
      break;
    }
  }
  if (prior >= 0 && !login) {
    uni.navigateBack({ delta: stack.length - prior - 1 });
    return;
  }
  if (saved >= 0) {
    if (stack.length >= 9 && saved === stack.length - 1) {
      notify({ title: '请先保存当前内容，再返回上一页' });
      return;
    }
    openPage(path, {}, { standalone: true, replace: saved < stack.length - 1 });
    return;
  }
  openPage(path, {}, { reset: true });
}

export function jumpToShortcut(axis, path) {
  if (!AXIS_SHORTCUTS[axis]?.some((item) => item.path === path)) return;
  if (path === paths()[axis]) {
    switchAxis(axis);
    return;
  }
  const stack = pages();
  const top = stack[stack.length - 1];
  if (blockedByEditor(top)) return;
  if (path === ROUTES.record && !requireAuth('record_recording')) return;
  if (route(top) !== path) openPage(path, {}, { standalone: true });
}
