import { contentFeedbackParams } from '@/services/contentFeedback';
import {
  HISTORY_TABS, readTrail, rememberReturn, returnToTask, unavailableReturn,
} from '@/services/authOrigin';
import { notify } from '@/services/feedback';
import { toLoginPage } from '@/routers/login';
import {
  clearInterceptIntent,
  clearResumedTask,
  keepCancelledEditor,
  peekInterceptIntent,
  saveInterceptIntent,
} from '@/services/authGuard';
import {
  goBack,
  openPage,
  routeDestination,
  ROUTES,
} from '@/services/navigation';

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
  ROUTES.collectionDetail,
  ROUTES.localTools,
  ROUTES.heritage,
  ROUTES.heritageArticle,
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
      return routeDestination(ROUTES.heritageArticle, { id: context.articleId, mode: 'comments' });
    }
    const trail = readTrail(intent);
    const page = trail[trail.length - 1];
    if (context.section === 'heritageMine') {
      const tab = HISTORY_TABS.includes(context.tab) ? context.tab
        : page?.path === ROUTES.heritageMine && page.params.tab;
      return routeDestination(ROUTES.heritageMine, tab ? { tab } : {});
    }
    if (context.section === 'corrections') return routeDestination(ROUTES.heritage, { section: 'corrections' });
    if (page?.path === ROUTES.heritage) {
      if (context.section === 'rewards') return routeDestination(ROUTES.rewards);
      if (['write', 'correct'].includes(context.section)) {
        return routeDestination(ROUTES.heritage, {
          section: context.section,
          entry_id: context.section === 'correct' && validGuestObjectId(context.entryId) ? context.entryId : undefined,
        });
      }
    }
    return page ? routeDestination(page.path, page.params)
      : { kind: AUTH_DESTINATION_KINDS.FALLBACK };
  }
  if (intent.voluntary || intent.action === 'open_mine') {
    return routeDestination(ROUTES.mine);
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
    return routeDestination(ROUTES.record, {
      entry_id: context.entryId || undefined,
      dialect_id: context.dialectId || undefined,
      circle_id: context.circleId || undefined,
    });
  }

  if (intent.action === 'attest_usage' && context.entryId) {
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
  toLoginPage();
}

export function canReturnToGuestPage() {
  const pages = typeof getCurrentPages === 'function' ? getCurrentPages() : [];
  const previousPage = pages[pages.length - 2];
  const route = String(previousPage?.route || '').replace(/^\//, '');
  return GUEST_RETURN_ROUTES.has(`/${route}`);
}

export function guestReturnDestination(intent) {
  if (intent?.action === 'resume_page' && intent.context?.section === 'write'
    && intent.context.submission) return routeDestination(ROUTES.heritage, { section: 'articles' });
  const trail = readTrail(intent);
  const last = trail[trail.length - 1];
  if (last?.path === ROUTES.rewards || last?.path === ROUTES.media
    || (last?.path === ROUTES.heritage && ['write', 'correct'].includes(last.params.section))) {
    return routeDestination(ROUTES.heritage);
  }
  if (last) return routeDestination(last.path, last.params);
  const context = intent?.context;
  if (intent?.action === 'content_feedback') {
    const params = contentFeedbackParams(context?.object_type, context?.object_id);
    if (!params?.object_id) return null;
    if (params.object_type === 'kinship') {
      return routeDestination(ROUTES.localTools, { tool: 'kinship', dialect: params.object_id });
    }
    const routes = {
      entry: ROUTES.entryDetail,
      recording: ROUTES.recordingDetail,
      collection: ROUTES.collectionDetail,
    };
    return routeDestination(routes[params.object_type], { id: params.object_id });
  }
  if (intent?.action === 'record_recording') {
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
  rememberReturn(destination, readTrail(intent));
  if (intent?.action === 'resume_page' && intent.context?.section === 'write' && intent.context.submission) {
    openPage(destination.url, {}, { reset: true });
    return;
  }
  if (canReturnToGuestPage()) {
    goBack(ROUTES.search);
    return;
  }
  const trail = readTrail(intent);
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
