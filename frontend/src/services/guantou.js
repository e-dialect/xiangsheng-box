import request from '@/utils/request';
import { registerDialectCatalog } from '@/utils/dialectTree';

const PAGE_LOAD_OPTIONS = Object.freeze({ loading: false });

export function listDialects(params = {}, { silent = false } = {}) {
  return request.get('/dialects/', params, false, silent
    ? { ...PAGE_LOAD_OPTIONS, silent: true } : PAGE_LOAD_OPTIONS);
}

function orderedDialects(items) {
  return [...items].sort((left, right) => (
    (left.sort_order || 0) - (right.sort_order || 0) || left.id - right.id
  ));
}

export async function listAllDialects(isCurrent = () => true, options = {}) {
  const rows = [];
  let page = 1;
  while (isCurrent()) {
    // eslint-disable-next-line no-await-in-loop
    const response = await listDialects({ flat: true, page, page_size: 100 }, options);
    if (!isCurrent()) break;
    rows.push(...(response.results || response || []));
    if (!response.next) return registerDialectCatalog(orderedDialects(rows));
    page += 1;
  }
  return [];
}

export function resolveDialect(qualifiedCode) {
  return request.get(
    '/dialects/resolve/',
    { qualified_code: qualifiedCode },
    false,
    PAGE_LOAD_OPTIONS,
  );
}

export function listCircles(params = {}, silent = false) {
  return request.get('/circles/', params, silent, PAGE_LOAD_OPTIONS);
}

export function getCircle(id) {
  return request.get(`/circles/${id}/`, null, false, PAGE_LOAD_OPTIONS);
}

export function joinCircle(id) {
  return request.post(`/circles/${id}/membership/`, {});
}

export function leaveCircle(id) {
  return request.del(`/circles/${id}/membership/`);
}

export function listCircleRecordings(id, params = {}) {
  return request.get(
    `/circles/${id}/recordings/`,
    params,
    true,
    PAGE_LOAD_OPTIONS,
  );
}
