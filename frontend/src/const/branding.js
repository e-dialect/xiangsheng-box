export const HINGHWA_NAME = '兴化语记';
export const HINGHWA_CREDIT = '由乡声集盒提供技术支持';

const isHinghwaBuild = import.meta.env.VITE_BOX_STATION === 'pxm';

export const APP_NAME = isHinghwaBuild ? HINGHWA_NAME : import.meta.env.VITE_PRODUCT_NAME || '乡声集盒';

export const SHARE_TAGLINE = (!isHinghwaBuild && import.meta.env.VITE_PRODUCT_CREDIT) || '听见乡音，找到词条';
