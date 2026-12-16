import { goHome, goSearch } from '@/services/navigation';

/**
 * 跳转至首页
 */
export function toIndexPage(closeAll = false) {
  return goHome(closeAll);
}

/**
 * 前往搜索页面
 */
export function toSearchPage() {
  return goSearch();
}

/**
 * 接入兔小巢
 * @returns {Promise<void>}
 */
export function toTuxiaochaoPage() {
  const site = import.meta.env.VITE_FEEDBACK_URL;
  const appId = import.meta.env.VITE_FEEDBACK_MINI_APPID;
  if (uni.getSystemInfoSync().uniPlatform === 'mp-weixin' && appId) {
    uni.navigateToMiniProgram({ appId });
  } else if (uni.getSystemInfoSync().uniPlatform === 'web' && site) {
    window.location.assign(site);
  } else {
    uni.showToast({ title: '本站暂未配置反馈入口', icon: 'none' });
  }
}
