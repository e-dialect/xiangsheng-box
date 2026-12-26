import { request } from '@/utils/httpClient';

function suggestions(method, entryId, data, canPresent) {
  return request(method, `/entries/${entryId}/suggestions/`, data, {
    visitor: false, loading: false, silent: true, canPresent,
  });
}

export function listEntrySuggestions(entryId, canPresent) {
  return suggestions('GET', entryId, {}, canPresent);
}

export function submitEntrySuggestion(entryId, data, canPresent) {
  return suggestions('POST', entryId, data, canPresent);
}
