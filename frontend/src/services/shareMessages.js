import { SHARE_TAGLINE } from '@/const/branding';
import { currentProductName } from '@/services/productProfile';
import { paneShareMessage } from '@/services/layoutState';
import { ROUTES } from '@/services/navigation';
import { currentPageShareMessage } from '@/services/contentShare';
import { WECHAT_SHARE_IMAGE } from '@/services/pageShare';

export function message(successMessage, failMessage) {
  return {
    success() {
      uni.showToast({
        title: successMessage,
        icon: 'success',
      });
    },
    fail() {
      uni.showToast({
        title: failMessage,
        icon: 'error',
      });
    },
  };
}

export function defaultMessage() {
  return message('分享成功', '分享失败');
}
export default {
  onShareAppMessage() {
    const share = paneShareMessage() || currentPageShareMessage();
    return {
      title: share.title || currentProductName(),
      path: share.path || ROUTES.home,
      imageUrl: share.imageUrl || WECHAT_SHARE_IMAGE,
      ...defaultMessage(),
    };
  },
  onShareTimeline() {
    const share = paneShareMessage() || currentPageShareMessage();
    return {
      title: share.query ? share.title : `${currentProductName()}：${SHARE_TAGLINE}`,
      path: share.path || ROUTES.home,
      query: share.query || '',
      imageUrl: share.imageUrl || WECHAT_SHARE_IMAGE,
      ...defaultMessage(),
    };
  },
};
