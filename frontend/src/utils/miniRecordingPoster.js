/* global wx */
import { miniPosterBase, miniPosterFields } from './recordingPoster';
import { paintPoster, POSTER_WIDTH, POSTER_HEIGHT } from './posterCanvas';

export function canMakeMiniPoster() {
  return Boolean(miniPosterBase() && typeof wx !== 'undefined'
    && typeof wx.canvasToTempFilePath === 'function');
}

export async function buildMiniPoster(row, scope) {
  const fields = miniPosterFields(row);
  if (!fields) throw new Error('录音未公开或未配置有声卡分享地址');
  const canvas = await new Promise((resolve) => {
    uni.createSelectorQuery().in(scope).select('#recording-poster-canvas')
      .fields({ node: true }, (result) => resolve(result?.node))
      .exec();
  });
  if (!canvas) throw new Error('无法创建有声卡片画布');
  paintPoster(canvas, fields);
  return new Promise((resolve, reject) => {
    wx.canvasToTempFilePath({
      canvas,
      width: POSTER_WIDTH,
      height: POSTER_HEIGHT,
      destWidth: POSTER_WIDTH,
      destHeight: POSTER_HEIGHT,
      fileType: 'png',
      success(result) {
        if (result?.tempFilePath) resolve(result.tempFilePath);
        else reject(new Error('无法导出有声卡片'));
      },
      fail: reject,
    });
  });
}

export function saveMiniPoster(filePath) {
  return new Promise((resolve) => {
    if (typeof uni.saveImageToPhotosAlbum !== 'function') {
      resolve(false);
      return;
    }
    uni.saveImageToPhotosAlbum({
      filePath,
      success: () => resolve(true),
      fail: () => resolve(false),
    });
  });
}
