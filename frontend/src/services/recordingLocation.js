import rawRequest from '@/utils/rawRequest';

export function recordingPlaceId(value) {
  if (!['number', 'string'].includes(typeof value) || !/^[1-9]\d*$/.test(String(value))) return null;
  const id = Number(value);
  return Number.isSafeInteger(id) ? id : null;
}

export const recordingPlaceLabel = (place) => String(place?.full_name || place?.name || '').trim();

export async function listRecordingPlaces() {
  const response = await rawRequest.get('/lexicon/places/', {}, { auth: false, loading: false });
  const places = Array.isArray(response?.results) ? response.results : [];
  return places.filter((place) => recordingPlaceId(place?.id) && recordingPlaceLabel(place));
}

export async function listLocalPlaces(townId, parentId) {
  const town = recordingPlaceId(townId);
  const parent = recordingPlaceId(parentId);
  if (!town || (parentId != null && !parent)) throw new Error('地名编号无效');
  const data = await rawRequest.get('/recordings/local-places/', {
    town_id: town,
    ...(parent ? { parent_id: parent } : {}),
  }, { visitor: false, loading: false });
  const enabled = data?.private_storage_enabled === true;
  const levels = parent ? ['natural_village'] : ['village', 'community'];
  const rows = enabled && Array.isArray(data.results) ? data.results.filter((row) => (
    levels.includes(row?.level) && recordingPlaceId(row.id) && row.name
    && (row.town_id == null || recordingPlaceId(row.town_id) === town)
    && (row.parent_id == null || recordingPlaceId(row.parent_id) === parent)
  )) : [];
  return { enabled, rows };
}

function decimal(value) {
  if (typeof value === 'string' && /^-?(?:\d+\.?\d*|\.\d+)$/.test(value)) return Number(value);
  return value;
}

export function recordingCoordinates(location) {
  if (!location) return null;
  const latitude = decimal(location.latitude);
  const longitude = decimal(location.longitude);
  const accuracyM = decimal(location.accuracy_m);
  if (!Number.isFinite(latitude) || Math.abs(latitude) > 90
    || !Number.isFinite(longitude) || Math.abs(longitude) > 180) return null;
  return {
    latitude,
    longitude,
    ...(Number.isFinite(accuracyM) && accuracyM >= 0 ? { accuracy_m: accuracyM } : {}),
    crs: 'WGS84',
  };
}

function browserGeolocation() {
  let api = null;
  // #ifdef H5
  if (typeof navigator !== 'undefined' && globalThis.isSecureContext !== false) {
    api = navigator.geolocation;
  }
  // #endif
  return api;
}

export const canReadRecordingLocation = () => typeof browserGeolocation()?.getCurrentPosition === 'function';

export function requestRecordingLocation() {
  return new Promise((resolve, reject) => {
    const api = browserGeolocation();
    if (!api) {
      reject(new Error('当前浏览器无法获取位置'));
      return;
    }
    api.getCurrentPosition(({ coords } = {}) => {
      const location = recordingCoordinates({
        latitude: coords?.latitude,
        longitude: coords?.longitude,
        accuracy_m: coords?.accuracy,
      });
      if (location) resolve(location);
      else reject(new Error('设备未返回有效位置'));
    }, (error) => {
      reject(new Error(error.code === 1 ? '未授权定位，可继续投稿' : '暂时无法获取位置，可继续投稿'));
    }, { timeout: 12000, maximumAge: 0 });
  });
}

function privateLocationPath(id) {
  const recordingId = recordingPlaceId(id);
  if (!recordingId) throw new Error('录音编号无效');
  return `/recordings/${recordingId}/private-location/`;
}
export function getRecordingPrivateLocation(id) {
  return rawRequest.get(privateLocationPath(id), {}, { loading: false, visitor: false });
}
export const deleteRecordingPrivateLocation = (id) => rawRequest.del(privateLocationPath(id), {}, {
  expectedStatus: 204,
  loading: false,
  visitor: false,
});
