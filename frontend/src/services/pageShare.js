import { markActivity } from '@/services/guestVisit';
import { notify } from '@/services/feedback';
import { PRODUCT_EVENTS } from '@/services/productAnalytics';
import { markWebShareUrl, trackShareObservation } from '@/services/shareObservation';

export const WECHAT_SHARE_IMAGE = '/static/share-cover.png';

const appShareBase = String(import.meta.env.VITE_BOX_SHARE_WEB_URL || '').trim().replace(/\/+$/, '');

function isNativeApp() {
  let enabled = false;
  // #ifdef APP-PLUS
  enabled = true;
  // #endif
  // #ifndef APP-PLUS
  enabled = false;
  // #endif
  return enabled;
}

export function hasShareTarget() {
  return !isNativeApp() || /^https:\/\/[^\s/?#]+(?:\/[^\s?#]*)?$/.test(appShareBase);
}

export function showWechatShareMenu() {
  // #ifdef MP-WEIXIN
  if (typeof uni !== 'undefined' && typeof uni.showShareMenu === 'function') {
    uni.showShareMenu({ menus: ['shareAppMessage', 'shareTimeline'], fail() {} });
  }
  // #endif
  // #ifdef MP-XHS || MP-QQ
  if (typeof uni !== 'undefined' && typeof uni.showShareMenu === 'function') {
    uni.showShareMenu({ fail() {} });
  }
  // #endif
}

export function canUseSystemShare() {
  if (isNativeApp()) return typeof uni.shareWithSystem === 'function';
  return typeof navigator !== 'undefined' && typeof navigator.share === 'function';
}

function copyPageUrl(url, copiedTitle, kind) {
  const note = markActivity('share');
  uni.setClipboardData({
    data: url,
    showToast: false,
    success() {
      note();
      trackShareObservation(PRODUCT_EVENTS.SHARE_CLIPBOARD, kind, 'success');
      notify({ title: copiedTitle });
    },
    fail() {
      trackShareObservation(PRODUCT_EVENTS.SHARE_CLIPBOARD, kind, 'error');
      notify({ title: '复制失败，请重试' });
    },
  });
}

export async function sharePage(message, copiedTitle) {
  if (!message) return;
  if (isNativeApp()) {
    if (!hasShareTarget()) return;
    const url = `${appShareBase}${message.path}`;
    const clipboard = message.text ? `${message.text}\n${url}` : url;
    if (canUseSystemShare()) {
      uni.shareWithSystem({
        type: 'text',
        summary: message.title,
        href: url,
        fail(error) {
          if (!/cancel/i.test(error?.errMsg || '')) copyPageUrl(clipboard, copiedTitle);
        },
      });
    } else {
      copyPageUrl(clipboard, copiedTitle);
    }
    return;
  }

  if (typeof window === 'undefined') return;
  const mount = import.meta.env.BASE_URL.replace(/\/$/, '');
  const { url, kind } = markWebShareUrl(
    `${window.location.origin}${mount}${message.path}`,
    import.meta.env.BASE_URL,
  );
  const payload = { title: message.title, url, ...(message.text ? { text: message.text } : {}) };
  if (canUseSystemShare() && (!navigator.canShare || navigator.canShare(payload))) {
    try {
      trackShareObservation(PRODUCT_EVENTS.SHARE_SYSTEM, kind, 'attempt');
      const note = markActivity('share');
      await navigator.share(payload);
      note();
      trackShareObservation(PRODUCT_EVENTS.SHARE_SYSTEM, kind, 'success');
      return;
    } catch (error) {
      if (error?.name === 'AbortError') {
        trackShareObservation(PRODUCT_EVENTS.SHARE_SYSTEM, kind, 'cancelled');
        return;
      }
      trackShareObservation(PRODUCT_EVENTS.SHARE_SYSTEM, kind, 'error');
    }
  }
  copyPageUrl(message.text ? `${message.text}\n${url}` : url, copiedTitle, kind);
}
