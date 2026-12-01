/* eslint-env browser */
import { isH5Runtime } from '@/services/platform';
import { goLogin, openPage, ROUTES } from '@/services/navigation';

let recoveredUsername = '';

function pageStack() {
  return typeof getCurrentPages === 'function' ? getCurrentPages() : [];
}

export function previousForm(route) {
  const pages = pageStack();
  const previous = pages[pages.length - 2];
  if (previous?.route !== route.slice(1)) return null;
  return previous.$vm || previous;
}

// A real second page lets native gestures and browser Back return to the first
// step. Passwords and verification codes stay with the live form in memory.
export function openSecondStep(route) {
  openPage(route, { step: 2 });
}

// The caller has no public page directly below the login. Give browser Back
// the same public destination as Cancel without routing through a protected form.
export function prepareGuestBack(destination, cancel) {
  if (!isH5Runtime()) return null;
  const { history, location } = window;
  if (!location.pathname.endsWith(ROUTES.login)) return null;
  const { state } = history;
  if (!state || !Number.isInteger(state.position)) return null;
  const id = state.authLoginBack || String(Date.now());
  if (!state.authLoginBack) {
    const base = location.pathname.slice(0, -ROUTES.login.length);
    const current = state.current || ROUTES.login;
    const loginUrl = location.href;
    history.replaceState({
      ...state, current: destination, forward: current, authGuestBack: id,
    }, '', base + destination);
    history.pushState({
      ...state, back: destination, current, position: state.position + 1, authLoginBack: id,
    }, '', loginUrl);
  }
  const handleBack = (event) => {
    const pages = pageStack();
    if (pages[pages.length - 1]?.route !== ROUTES.login.slice(1)
      || event.state?.authGuestBack !== id) return;
    event.stopImmediatePropagation();
    cancel();
  };
  window.addEventListener('popstate', handleBack, true);
  return () => window.removeEventListener('popstate', handleBack, true);
}

export function takeRecoveredUsername() {
  const username = recoveredUsername;
  recoveredUsername = '';
  return username;
}

export function returnAfterPasswordReset(username) {
  recoveredUsername = username;
  const pages = pageStack();
  for (let index = pages.length - 2; index >= 0; index -= 1) {
    const { route } = pages[index];
    if (route === ROUTES.login.slice(1)) {
      uni.navigateBack({ delta: pages.length - index - 1 });
      return;
    }
    if (route !== ROUTES.loginForget.slice(1)) break;
  }
  goLogin({}, { reset: true });
}
