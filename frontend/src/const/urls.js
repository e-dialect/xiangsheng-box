import { runtimeApiOrigin } from './runtimeConfig';

export const COS_URL = import.meta.env.VITE_MEDIA_BASE || '';

export const BASE_URL = runtimeApiOrigin() || import.meta.env.VITE_BACKEND_URL
  || (import.meta.env.MODE === 'production'
    ? ''
    : 'http://localhost:8000');

export const DefaultAnnouncementCover = import.meta.env.VITE_PRODUCT_ICON
  || '/static/share-cover.png';
