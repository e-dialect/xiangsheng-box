import { CAPABILITIES, isCapabilityEnabled } from '@/services/capabilities';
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

export async function checkSuggestionsAccess() {
  if (!isCapabilityEnabled(CAPABILITIES.CURATION_WORKBENCH)) return false;
  try {
    const response = await request('GET', '/curation/suggestions/', { access_only: 1 }, {
      visitor: false, loading: false, silent: true,
    });
    return response?.allowed === true;
  } catch {
    return false;
  }
}
