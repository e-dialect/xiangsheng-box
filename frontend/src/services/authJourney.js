import sanitizeInitialGloss from '@/utils/initialGloss';
import { contentFeedbackParams } from '@/services/contentFeedback';
import {
  HISTORY_TABS, readTrail, rememberReturn, returnToTask, unavailableReturn,
} from '@/services/authOrigin';
import { notify } from '@/services/feedback';
import {
  goBack, goLogin, openPage, routeDestination, ROUTES,
} from '@/services/navigation';
import {
  clearInterceptIntent,
  clearResumedTask,
  keepCancelledEditor,
  peekInterceptIntent,
  saveInterceptIntent,
} from '@/services/authGuard';

export const AUTH_DESTINATION_KINDS = {
  DEFAULT: 'default',
  FALLBACK: 'fallback',
  URL: 'url',
};

const GUEST_RETURN_ROUTES = new Set([
  ROUTES.home,
  ROUTES.search,
  ROUTES.entryDetail,
  ROUTES.recordingDetail,
  ROUTES.contributionHub,
  ROUTES.collectionDetail,
  ROUTES.phonologyFilter,
  ROUTES.articles,
  ROUTES.articleDetail,
  ROUTES.circleList,
  ROUTES.circleDetail,
  ROUTES.userDetail,
  ROUTES.mine,
]);

function validGuestObjectId(id) {
  if (typeof id === 'number') return Number.isSafeInteger(id) && id > 0;
  return typeof id === 'string' && /^[1-9]\d{0,18}$/.test(id);
}

export function resolveAuthDestination(intent) {
  if (!intent) return { kind: AUTH_DESTINATION_KINDS.DEFAULT };

  const context = intent.context || {};
  if (intent.action === 'wechat_bind') {
    return routeDestination(ROUTES.wechatConfirm, { bind: 1, request_id: context.requestId });
  }
  if (intent.action === 'resume_page') {
    if (context.section === 'register') {
      const { writing, entryId, reading } = context;
      if (typeof writing !== 'string' || !/^[〇\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\u{20000}-\u{323af}]{1,160}$/u.test(writing)
        || !validGuestObjectId(entryId) || !validGuestObjectId(reading)) {
        return { kind: AUTH_DESTINATION_KINDS.FALLBACK };
      }
      return routeDestination(ROUTES.writtenForm, { writing, entry: entryId, reading });
    }
    // Private messages stay out of the shareable page trail. Restore only
    // the mailbox or the requested id after the user signs in.
    if (context.section === 'mails') {
      return routeDestination(ROUTES.mails, context.box === 'sent' ? { box: 'sent' } : {});
    }
    if (context.section === 'mailDetail') {
      return validGuestObjectId(context.mailId)
        ? routeDestination(ROUTES.mailDetail, { id: context.mailId })
        : routeDestination(ROUTES.mails);
    }
    if (context.section === 'comments' && validGuestObjectId(context.articleId)) {
      return routeDestination(ROUTES.articleDetail, { id: context.articleId, mode: 'comments' });
    }
    const trail = readTrail(intent);
    const page = trail[trail.length - 1];
    if (context.section === 'heritageMine') {
      const tab = HISTORY_TABS.includes(context.tab) ? context.tab
        : page?.path === ROUTES.records && page.params.tab;
      return routeDestination(ROUTES.records, tab ? { tab } : {});
    }
    if (context.section === 'corrections') return routeDestination(ROUTES.records, { tab: 'corrections' });
    if (context.section === 'rewards') {
      return routeDestination(ROUTES.rewards, page?.path === ROUTES.rewards && page.params.mode === 'history'
        ? { mode: 'history' } : {});
    }
    if (['write', 'correct'].includes(context.section)) {
      return routeDestination(ROUTES.record, {
        tab: context.section,
        sense_id: context.section === 'correct' && validGuestObjectId(context.entryId)
          && validGuestObjectId(context.senseId) ? context.senseId : undefined,
        entry_id: context.section === 'correct' && validGuestObjectId(context.entryId) ? context.entryId : undefined,
      });
    }
    return page ? routeDestination(page.path, page.params)
      : { kind: AUTH_DESTINATION_KINDS.FALLBACK };
  }
  if (intent.voluntary || intent.action === 'open_mine') {
    return routeDestination(ROUTES.mine);
  }

  if (intent.action === 'suggest_entry') {
    return validGuestObjectId(context.entryId)
      ? routeDestination(ROUTES.entryDetail, { id: context.entryId })
      : { kind: AUTH_DESTINATION_KINDS.FALLBACK };
  }
  if (['interact_entry', 'bookmark_entry'].includes(intent.action) && context.entryId) {
    return routeDestination(ROUTES.entryDetail, { id: context.entryId });
  }
  if (intent.action === 'interact_recording' && context.recordingId) {
    return routeDestination(ROUTES.recordingDetail, { id: context.recordingId });
  }
  if (intent.action === 'manage_collection') {
    if (context.recordingId) {
      return routeDestination(ROUTES.recordingDetail, { id: context.recordingId });
    }
    if (context.entryId) return routeDestination(ROUTES.entryDetail, { id: context.entryId });
    return routeDestination(ROUTES.collections, { mine: true });
  }
  if (intent.action === 'record_recording') {
    if (context.page === 'main_navigation') return routeDestination(ROUTES.contributionHub);
    const quick = validGuestObjectId(context.entryId)
      && (context.quick === '1' || context.quick === 1 || context.quick === true)
      ? '1' : undefined;
    const initialGloss = !context.entryId && !context.draftId
      ? sanitizeInitialGloss(context.initialGloss) || undefined : undefined;
    return routeDestination(ROUTES.record, {
      entry_id: context.entryId || undefined,
      pron_id: validGuestObjectId(context.pronId) ? context.pronId : undefined,
      dialect_id: context.dialectId || undefined,
      circle_id: context.circleId || undefined,
      quick,
      initial_gloss: initialGloss,
    });
  }

  if (intent.action === 'attest_usage' && validGuestObjectId(context.entryId)) {
    if (validGuestObjectId(context.recordingId)) {
      return routeDestination(ROUTES.recordingDetail, { id: context.recordingId });
    }
    return routeDestination(ROUTES.entryDetail, { id: context.entryId });
  }

  if (intent.action === 'content_feedback') {
    const params = contentFeedbackParams(context.object_type, context.object_id);
    if (params) return routeDestination(ROUTES.mailSend, params);
    return { kind: AUTH_DESTINATION_KINDS.FALLBACK };
  }

  if (intent.action === 'dm') {
    if (!context.userId && context.page !== 'mail_send') return { kind: AUTH_DESTINATION_KINDS.FALLBACK };
    return routeDestination(ROUTES.mailSend, { id: context.userId });
  }

  if (intent.action === 'follow') {
    if (!context.userId) return { kind: AUTH_DESTINATION_KINDS.FALLBACK };
    return routeDestination(ROUTES.userDetail, { id: context.userId });
  }

  if (intent.action === 'circle_join' && context.circleId) {
    return routeDestination(ROUTES.circleDetail, { id: context.circleId });
  }

  return { kind: AUTH_DESTINATION_KINDS.FALLBACK };
}

export function openLoginFromMine() {
  saveInterceptIntent({
    action: 'open_mine',
    context: { page: 'mine' },
    voluntary: true,
  });
  goLogin();
}

export function canReturnToGuestPage() {
  const pages = typeof getCurrentPages === 'function' ? getCurrentPages() : [];
  const previousPage = pages[pages.length - 2];
  const route = String(previousPage?.route || '').replace(/^\//, '');
  return GUEST_RETURN_ROUTES.has(`/${route}`);
}

function guestTrail(intent) {
  return readTrail(intent).filter(({ path }) => GUEST_RETURN_ROUTES.has(path));
}

export function guestReturnDestination(intent) {
  if (intent?.action === 'resume_page' && intent.context?.section === 'write'
    && intent.context.submission) return routeDestination(ROUTES.articles);
  const trail = guestTrail(intent);
  const last = trail[trail.length - 1];
  if (last) return routeDestination(last.path, last.params);
  if (intent?.action === 'resume_page') {
    if (intent.context?.section === 'write') return routeDestination(ROUTES.articles);
    if (['rewards', 'heritageMine', 'corrections', 'media'].includes(intent.context?.section)) {
      return routeDestination(ROUTES.mine);
    }
  }
  const context = intent?.context;
  if (intent?.action === 'content_feedback') {
    const params = contentFeedbackParams(context?.object_type, context?.object_id);
    if (!params?.object_id) return null;
    if (params.object_type === 'kinship') {
      return routeDestination(ROUTES.collectionDetail, { preset: 'kinship', dialect: params.object_id });
    }
    const routes = {
      entry: ROUTES.entryDetail,
      recording: ROUTES.recordingDetail,
      collection: ROUTES.collectionDetail,
    };
    return routeDestination(routes[params.object_type], { id: params.object_id });
  }
  if (intent?.action === 'record_recording') {
    if (context?.page === 'main_navigation') return routeDestination(ROUTES.contributionHub);
    if (validGuestObjectId(context?.circleId)) {
      return routeDestination(ROUTES.circleDetail, { id: context.circleId });
    }
    return validGuestObjectId(context?.entryId)
      ? routeDestination(ROUTES.entryDetail, { id: context.entryId }) : null;
  }
  const destination = resolveAuthDestination(intent);
  const route = `/${destination.route}`;
  const objectIds = {
    [ROUTES.entryDetail]: context?.entryId,
    [ROUTES.recordingDetail]: context?.recordingId,
    [ROUTES.userDetail]: context?.userId,
    [ROUTES.circleDetail]: context?.circleId,
  };
  if (Object.prototype.hasOwnProperty.call(objectIds, route)
    && !validGuestObjectId(objectIds[route])) return null;
  return GUEST_RETURN_ROUTES.has(route) ? destination : null;
}

export function cancelLogin(intent = peekInterceptIntent()) {
  const destination = guestReturnDestination(intent);
  if (intent?.ownerId) keepCancelledEditor(intent);
  clearInterceptIntent();
  const trail = guestTrail(intent);
  rememberReturn(destination, trail);
  if (intent?.action === 'resume_page' && intent.context?.section === 'write' && intent.context.submission) {
    openPage(destination.url, {}, { reset: true });
    return;
  }
  if (canReturnToGuestPage()) {
    goBack(ROUTES.search);
    return;
  }
  if (destination && trail.length > 1) returnToTask(destination, trail);
  else openPage(destination?.url || ROUTES.search, {}, { reset: true });
}

// Called only when a restored object's API confirms it was removed or is inaccessible.
export function returnFromUnavailable(status) {
  if (![403, 404, 410].includes(status)) return false;
  const fallback = unavailableReturn();
  if (!fallback) return false;
  clearResumedTask();
  notify({ title: '原内容已移除或无法访问，已返回浏览页' });
  returnToTask(fallback.target, fallback.parents);
  return true;
}

export default {
  AUTH_DESTINATION_KINDS,
  cancelLogin,
  canReturnToGuestPage,
  openLoginFromMine,
  resolveAuthDestination,
};
