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

// A reset auth flow has no public page beneath it. Direct browser Back to
// the same destination as the visible return control, including after reload.
export function prepareGuestBack(destination, back, { route = ROUTES.login, stayOnPage } = {}) {
  if (!isH5Runtime()) return null;
  const { history, location } = window;
  if (!location.pathname.endsWith(route)) return null;
  const { state } = history;
  if (!state || !Number.isInteger(state.position)) return null;
  const guestBack = destination && state.authLoginBack;
  const id = guestBack || String(Date.now());
  const current = state.current || route;
  const formUrl = location.href;
  // A multi-step form may handle Back in place. Keep the router on that same
  // URL until the active form explicitly navigates to its public origin.
  const previous = destination || current;
  const formState = {
    ...state,
    back: previous,
    current,
    position: state.position + 1,
    ...(destination ? { authLoginBack: id } : {}),
  };
  if (!guestBack) {
    // A multi-step form needs an entry in this document after reload so its
    // popstate handler can finish the active step before returning to guests.
    const base = location.pathname.slice(0, -route.length);
    history.replaceState({
      ...state, current: previous, forward: current, authGuestBack: id,
    }, '', destination ? base + destination : formUrl);
    history.pushState(formState, '', formUrl);
  }
  const handleBack = (event) => {
    const pages = pageStack();
    if (pages[pages.length - 1]?.route !== route.slice(1)
      || event.state?.authGuestBack !== id) return;
    event.stopImmediatePropagation();
    // The form owns both steps. Restore its history entry while stepping back
    // inside it so the next browser Back can still cancel the whole flow.
    if (stayOnPage?.()) history.pushState(formState, '', formUrl);
    back();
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
