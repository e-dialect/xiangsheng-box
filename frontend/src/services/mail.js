import request from '@/utils/request';

const PAGE_LOAD_OPTIONS = Object.freeze({ loading: false });

export function postMail(notification, silent = false) {
  return request.post('/notifications', notification, silent, { redirectOnUnauthorized: true });
}

/* 获取用户所有的通知
*/
export async function getAllMails(page) {
  return request.get('/notifications', { page }, false, PAGE_LOAD_OPTIONS);
}

export function listNotifications(params = {}, options = {}) {
  return request.get('/notifications', params, true, {
    ...PAGE_LOAD_OPTIONS, ...options, redirectOnUnauthorized: true,
  });
}

export function markNotificationsRead(notificationIds = null, options = {}) {
  const payload = Array.isArray(notificationIds)
    ? { notifications: notificationIds }
    : {};
  return request.put('/notifications/unread', payload, false, { ...PAGE_LOAD_OPTIONS, ...options });
}

/* 获取某个通知的详情
*/
export async function getMailDetails(id) {
  return request.get(`/notifications/${id}`, null, true, {
    ...PAGE_LOAD_OPTIONS,
    redirectOnUnauthorized: false,
  });
}
