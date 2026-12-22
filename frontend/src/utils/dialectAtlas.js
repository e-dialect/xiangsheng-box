import { readingLocation } from '@/utils/dialectTree';

const MARKER_RADIUS = 24;
const MARKER_CLEARANCE = 2 * MARKER_RADIUS;
const LABEL_HEIGHT = 26;
const LABEL_GAP = MARKER_RADIUS + 4;

function coordinates(point) {
  if (point.longitude === null || point.latitude === null
    || point.longitude === '' || point.latitude === '') return null;
  const longitude = Number(point.longitude);
  const latitude = Number(point.latitude);
  if (!Number.isFinite(longitude) || !Number.isFinite(latitude)
    || Math.abs(longitude) > 180 || Math.abs(latitude) > 90) return null;
  return { point, longitude, latitude };
}

export function validAtlasBounds(bounds) {
  if (!bounds) return null;
  const {
    west, south, east, north,
  } = bounds;
  if (![west, south, east, north].every(Number.isFinite)
    || west >= east || south >= north) return null;
  return bounds;
}

function pointBounds(points) {
  const longitudes = points.map(({ longitude }) => longitude);
  const latitudes = points.map(({ latitude }) => latitude);
  const west = Math.min(...longitudes);
  const east = Math.max(...longitudes);
  const south = Math.min(...latitudes);
  const north = Math.max(...latitudes);
  const horizontal = Math.max((east - west) * 0.10, 0.025);
  const vertical = Math.max((north - south) * 0.10, 0.025);
  return {
    west: west - horizontal,
    east: east + horizontal,
    south: south - vertical,
    north: north + vertical,
  };
}

export function projectAtlasPoints(points, bounds) {
  const located = points.map(coordinates).filter(Boolean);
  if (!located.length) return [];
  const extent = validAtlasBounds(bounds) || pointBounds(located);
  return located.map(({ point, longitude, latitude }) => ({
    point,
    x: (longitude - extent.west) / (extent.east - extent.west),
    y: (extent.north - latitude) / (extent.north - extent.south),
  })).filter(({ x, y }) => x >= 0 && x <= 1 && y >= 0 && y <= 1);
}

export function clusterAtlasPoints(projected, width, height) {
  if (width <= 0 || height <= 0) return [];
  const inset = (value, length) => {
    const margin = Math.min(MARKER_RADIUS / length, 0.5);
    return Math.max(margin, Math.min(1 - margin, value));
  };
  const clusters = [];
  projected.forEach(({ point, x, y }) => {
    const marker = { x: inset(x, width), y: inset(y, height), points: [point] };
    const overlaps = (cluster) => {
      const dx = Math.abs(cluster.x - marker.x) * width;
      const dy = Math.abs(cluster.y - marker.y) * height;
      return dx < MARKER_CLEARANCE && dy < MARKER_CLEARANCE;
    };
    let overlapIndex = clusters.findIndex(overlaps);
    while (overlapIndex >= 0) {
      const [previous] = clusters.splice(overlapIndex, 1);
      const oldCount = previous.points.length;
      const newCount = marker.points.length;
      marker.x = (previous.x * oldCount + marker.x * newCount) / (oldCount + newCount);
      marker.y = (previous.y * oldCount + marker.y * newCount) / (oldCount + newCount);
      marker.points = [...previous.points, ...marker.points];
      overlapIndex = clusters.findIndex(overlaps);
    }
    clusters.push(marker);
  });
  return clusters;
}

export function atlasPointId(point) {
  return String(point?.code ?? point?.id ?? '');
}

export function atlasAccentNames(point) {
  const names = (point?.dialects || []).map((dialect) => readingLocation(dialect, true));
  return [...new Set(names.filter(Boolean))];
}

// A township can represent both a parent and a more specific accent. Only
// use the accents of the matching public readings when those have loaded.
export function withReadingLabels(points, expressions) {
  const byEntry = new Map();
  expressions.forEach((row) => {
    const entryId = row.entry_id ?? row.entry?.id;
    if (!entryId) return;
    const key = String(entryId);
    const used = byEntry.get(key) || new Set();
    const readings = row.pronunciations || [];
    if (readings.length) {
      readings.forEach(({ region }) => { if (region?.id) used.add(String(region.id)); });
    } else if (row.region?.id) used.add(String(row.region.id));
    byEntry.set(key, used);
  });
  return points.map((point) => {
    const ids = Array.isArray(point.entry_ids) ? point.entry_ids.map(String) : null;
    const rows = ids ? ids.map((id) => byEntry.get(id)).filter(Boolean) : [...byEntry.values()];
    const dialects = (point.dialects || []).filter(({ id }) => (
      rows.some((used) => used.has(String(id)))
    ));
    const active = dialects.length ? { dialects } : point;
    return { ...point, accentLabels: atlasAccentNames(active) };
  });
}

export function atlasPointTitle(point, layer, compact = false) {
  const place = point?.name || '';
  if (layer === 'recording') return place;
  const names = point?.accentLabels || atlasAccentNames(point);
  if (compact && names.length > 1) {
    const branches = new Set(names.map((name) => name.split(' · ')[0]));
    return branches.size === 1 ? [...branches][0] : `${names[0]}等`;
  }
  return names.join('、') || place;
}

export function atlasPlaceLabel(point, layer, full = false) {
  const place = (full && point?.full_name) || point?.name;
  if (layer === 'recording') return place ? `采录行政区：${place}` : '采录行政区待补';
  const names = point?.accentLabels || atlasAccentNames(point);
  const label = names.join('、') || '待补';
  return `口音：${label}${place ? ` · 代表地点：${place}` : ''}`;
}

// Only the public atlas can establish this status. Never derive it from a
// contributor's address, an empty recording list, or another entry at the pin.
export function atlasCommunityHint(point, layer, preview) {
  if (layer !== 'dialect' || (point?.kind && point.kind !== 'dialect')
    || !Array.isArray(point?.community_entry_ids) || !Array.isArray(point.entry_ids)
    || preview?.recordingId || preview?.checking || preview?.disputed) return '';
  const hasAudio = (row) => row.recording_id || row.recording_ids?.length;
  const eligible = point.community_entry_ids.some((id) => {
    if (!Number.isSafeInteger(id) || id < 1 || !point.entry_ids.includes(id)) return false;
    if (preview && String(preview.entryId) !== String(id)) return false;
    return !Array.isArray(point.expressions) || !point.expressions.some((row) => (
      String(row?.entry_id) === String(id) && hasAudio(row)
    ));
  });
  return eligible ? '乡亲同读，待补录' : '';
}

export function atlasChoiceLabel(point, layer, full, preview) {
  return [atlasPlaceLabel(point, layer, full), atlasCommunityHint(point, layer, preview)]
    .filter(Boolean).join(' · ');
}

const intersects = (first, second) => first.left < second.left + second.width
  && first.left + first.width > second.left
  && first.top < second.top + second.height
  && first.top + first.height > second.top;

export function layoutAtlasLabels(
  markers,
  width,
  height,
  selectedId = '',
  labelForPoint = (point) => point.name,
) {
  const occupied = markers.map(({ x, y }) => ({
    left: x * width - MARKER_RADIUS,
    top: y * height - MARKER_RADIUS,
    width: MARKER_CLEARANCE,
    height: MARKER_CLEARANCE,
  }));
  const labels = new Map();
  const singles = markers.filter(({ points }) => points.length === 1);
  const isSelected = ({ points }) => atlasPointId(points[0]) === selectedId;
  singles.sort((first, second) => Number(isSelected(second)) - Number(isSelected(first)));
  const limit = width >= 440 ? 8 : 5;

  singles.forEach((marker) => {
    if (labels.size === limit) return;
    const [point] = marker.points;
    const text = String(labelForPoint(point) || atlasAccentNames(point)[0] || '').trim();
    if (!text) return;
    const x = marker.x * width;
    const y = marker.y * height;
    const labelWidth = Math.max(32, Math.min(116, Array.from(text).length * 13 + 14));
    const center = x - labelWidth / 2;
    const middle = y - LABEL_HEIGHT / 2;
    const right = x + LABEL_GAP;
    const left = x - LABEL_GAP - labelWidth;
    const above = y - LABEL_GAP - LABEL_HEIGHT;
    const below = y + LABEL_GAP;
    const options = [[right, middle], [left, middle], [center, above], [center, below],
      [right, above], [left, above], [right, below], [left, below]];
    const boxes = options.map(([horizontal, vertical]) => ({
      left: horizontal, top: vertical, width: labelWidth, height: LABEL_HEIGHT,
    }));
    const box = boxes.find((candidate) => candidate.left >= 4 && candidate.top >= 4
      && candidate.left + candidate.width <= width - 4
      && candidate.top + candidate.height <= height - 4
      && !occupied.some((other) => intersects(candidate, other)));
    if (box) {
      occupied.push(box);
      labels.set(atlasPointId(point), {
        text, left: box.left - x, top: box.top - y, width: labelWidth,
      });
    }
  });
  return labels;
}

export function safeAtlasAttribution(value) {
  if (typeof value !== 'string' || /[\s\\]/u.test(value)) return '';
  const parsed = value.match(/^(https?):\/\/([^/?#]+)/iu);
  if (!parsed || parsed[2].includes('@')) return '';
  const isLocal = /^(?:localhost|127\.0\.0\.1|\[::1\])(?::\d+)?$/iu.test(parsed[2]);
  return parsed[1].toLowerCase() === 'https' || isLocal ? value : '';
}

export function needsAtlasExpressions(selectionIds, expressions) {
  if (!selectionIds.length) return false;
  const matched = new Set(expressions.map(({ entry_id: id }) => String(id)));
  const lastId = String(expressions[expressions.length - 1]?.entry_id);
  return selectionIds.some((id) => !matched.has(String(id)) || String(id) === lastId);
}

// Concentric rings of 6, 12, 18... slots. Ordering keeps sibling accents
// together without ever assigning artificial longitude or latitude.
export function radialAtlasPoints(points) {
  const ordered = [...points].sort((a, b) => {
    const key = (p) => p.dialects?.[0]?.qualified_code || p.accentLabels?.[0] || atlasPointId(p);
    return key(a).localeCompare(key(b));
  });
  const count = Math.ceil((Math.sqrt(1 + (4 * points.length) / 3) - 1) / 2);
  const result = [];
  for (let i = 1; i <= count; i += 1) {
    const ring = (i / count) * 0.38;
    const rows = ordered.splice(0, i * 6);
    rows.forEach((point, index) => {
      const angle = ((index + (i % 2 ? 0 : 0.5)) * 2 * Math.PI) / rows.length;
      const radius = points.length === 1 ? 0 : ring;
      result.push({
        point, ring, x: 0.5 + radius * Math.sin(angle), y: 0.5 - radius * Math.cos(angle),
      });
    });
  }
  return result;
}
