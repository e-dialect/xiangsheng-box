import { confirm } from '@/services/feedback';
import { accentPigment, activeColors } from '@/services/theme';
import { miniPosterBase } from './recordingPoster';
import { paintPoster, posterDimensions } from './posterCanvas';

export function resolveMiniCanvasToTempFilePath() {
  if (typeof globalThis !== 'undefined') {
    if (typeof globalThis.xhs?.canvasToTempFilePath === 'function') {
      return (options) => globalThis.xhs.canvasToTempFilePath(options);
    }
    if (typeof globalThis.wx?.canvasToTempFilePath === 'function') {
      return (options) => globalThis.wx.canvasToTempFilePath(options);
    }
  }
  if (typeof uni !== 'undefined' && typeof uni.canvasToTempFilePath === 'function') {
    return (options) => uni.canvasToTempFilePath(options);
  }
  return null;
}

export function canUseMiniPosterCanvas() {
  return Boolean(miniPosterBase() && resolveMiniCanvasToTempFilePath());
}

export function currentPosterAccent() {
  return activeColors()['--accent-color'] || accentPigment() || undefined;
}

export function queryMiniCanvas(scope, selector) {
  if (typeof uni === 'undefined' || typeof uni.createSelectorQuery !== 'function') {
    return Promise.resolve(null);
  }
  return new Promise((resolve) => {
    uni.createSelectorQuery().in(scope).select(selector)
      .fields({ node: true }, (result) => resolve(result?.node || null))
      .exec();
  });
}

export function exportMiniPosterCanvas(canvas, fields, accent) {
  const { width, height } = posterDimensions(fields?.aspectRatio);
  if (accent === undefined) paintPoster(canvas, fields);
  else paintPoster(canvas, fields, accent);
  return new Promise((resolve, reject) => {
    const exporter = resolveMiniCanvasToTempFilePath();
    if (!exporter) {
      reject(new Error('当前环境不支持导出卡片'));
      return;
    }
    exporter({
      canvas,
      width,
      height,
      destWidth: width,
      destHeight: height,
      fileType: 'png',
      success(result) {
        if (result?.tempFilePath) resolve(result.tempFilePath);
        else reject(new Error('无法导出卡片'));
      },
      fail: reject,
    });
  });
}

export async function renderMiniPoster(scope, selector, fields, accent = currentPosterAccent()) {
  const canvas = await queryMiniCanvas(scope, selector);
  if (!canvas) throw new Error('无法创建卡片画布');
  return exportMiniPosterCanvas(canvas, fields, accent);
}

function readAlbumPermission() {
  return new Promise((resolve) => {
    uni.getSetting({
      success: (result) => resolve(result?.authSetting?.['scope.writePhotosAlbum']),
      fail: () => resolve(undefined),
    });
  });
}

function openAlbumSetting() {
  return new Promise((resolve) => {
    uni.openSetting({
      success: (result) => resolve(result?.authSetting?.['scope.writePhotosAlbum'] === true),
      fail: () => resolve(false),
    });
  });
}

function saveFileToAlbum(filePath) {
  return new Promise((resolve) => {
    uni.saveImageToPhotosAlbum({
      filePath,
      success: () => resolve({ saved: true, denied: false }),
      fail: (error) => {
        const denied = /auth\s*deny|authorize/iu.test(String(error?.errMsg || ''));
        resolve({ saved: false, denied });
      },
    });
  });
}

export async function saveMiniPosterToAlbum(filePath) {
  if (typeof uni === 'undefined' || typeof uni.saveImageToPhotosAlbum !== 'function') {
    return { saved: false, denied: false, openedSettings: false };
  }
  let openedSettings = false;
  if (typeof uni.getSetting === 'function') {
    const permission = await readAlbumPermission();
    if (permission === false) {
      if (typeof uni.openSetting !== 'function') {
        return { saved: false, denied: true, openedSettings: false };
      }
      const agreed = await confirm({
        title: '需要相册权限',
        content: '请在设置中允许保存到相册，再保存这张卡片。',
        confirmText: '去设置',
        cancelText: '暂不',
      });
      if (!agreed) return { saved: false, denied: true, openedSettings: false };
      openedSettings = true;
      const granted = await openAlbumSetting();
      if (!granted) return { saved: false, denied: true, openedSettings: true };
    }
  }
  const result = await saveFileToAlbum(filePath);
  return { ...result, openedSettings };
}
