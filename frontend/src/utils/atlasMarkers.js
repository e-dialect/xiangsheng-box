import { atlasCommunityHint, atlasPointId, atlasPointTitle } from './dialectAtlas';
import { taxonomyFor } from './puxianTaxonomy';
import { DETAIL_SCALE } from './atlasCamera';

function areaOf(point, preview, layer) {
  if (layer === 'dialect') {
    const dialect = preview?.variant?.dialect;
    const zones = (dialect ? [dialect] : point.dialects || []).map(taxonomyFor);
    const zone = zones[0];
    if (zone && zones.every((other) => other?.macro_code === zone.macro_code)) {
      return { key: zone.macro_code, name: `${zone.macro_2char}大片` };
    }
  }
  // Use only published administrative names. In particular, a recording
  // location must never acquire an accent's taxonomy or an inferred address.
  const parent = point.name && point.full_name?.endsWith(point.name)
    ? point.full_name.slice(0, -point.name.length).trim() : '';
  const name = parent.split(/[省市\s·›/]+/u).filter(Boolean).pop();
  return { key: parent, name: name || '' };
}

function clusterMarkers(items, width, height, scale) {
  const clusters = [];
  items.forEach((item) => {
    const group = scale < DETAIL_SCALE && clusters.find(({ seed }) => (
      seed.area.key === item.area.key
      && Math.hypot((item.x - seed.x) * width, (item.y - seed.y) * height) < 72
    ));
    if (!group) {
      clusters.push({
        seed: item, lead: item, points: [item.point], communityHint: item.communityHint,
      });
      return;
    }
    group.points.push(item.point);
    if (item.communityHint) group.communityHint = item.communityHint;
    // Keep a real location, writing and playable recording as a single unit.
    // Never attach a nearby place's audio to the first label in a cluster.
    if (item.rank > group.lead.rank) group.lead = item;
  });
  return clusters.map(({ lead, points, communityHint }) => {
    const {
      x, y, preview, title, place, area,
    } = lead;
    const label = points.length > 1 ? (area.name || '附近地点') : place;
    const caption = label === title ? '' : label;
    const count = points.length - 1;
    const badge = count ? Array.from(String(count)).length * 8 + 24 : 0;
    const text = Math.max(Array.from(title).length * 15, Array.from(caption).length * 12);
    const ring = communityHint && !count ? 6 : 0;
    const audio = preview?.recordingId ? 36 : 0;
    const size = Math.max(56, Math.min(92, text + 20)) + ring + badge + audio;
    return {
      x, y, points, preview, title, caption, size, communityHint, key: points.map(atlasPointId).join(','),
    };
  });
}

export function intersects(a, b) {
  return a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;
}

// Try above and below, then anchor the left or right edge. The point itself
// never moves, even when several towns share a map location.
function placeBubble(marker, width, height, occupied, inset) {
  const px = marker.x * width;
  const py = marker.y * height;
  const { size } = marker;
  const h = 46;
  const positions = [px - size / 2, px - size + 6, px - 6];
  const options = [py - h - 3, py + 3].flatMap((y) => positions.map((x) => [x, y]));
  options.push([px - size - 4, py - h / 2], [px + 4, py - h / 2]);
  let best;
  options.some(([x, y]) => {
    const left = Math.max(0, Math.min(width - size, x));
    const top = Math.max(inset, Math.min(height - h, y));
    const box = {
      left, top, right: left + size + 2, bottom: top + h + 2,
    };
    const covered = occupied.filter((other) => intersects(box, other));
    if (!best || covered.length < best.covered.length) best = { box, covered };
    return !covered.length;
  });
  const { box, covered } = best;
  const result = {
    ...marker, box, dx: box.left - px, dy: box.top - py, neighbors: [],
  };
  // Physically co-located entries can remain inseparable even at maximum
  // zoom. Keep each directly reachable through a choice of real place names.
  covered.forEach((other) => {
    result.neighbors.push(...other.points);
    other.neighbors.push(...marker.points);
  });
  occupied.push({ ...box, points: marker.points, neighbors: result.neighbors });
  return result;
}

export function atlasMarkers(projected, {
  previews, markerLabels, highlightedIds, layer, width, height, scale, activeId, viewportHeight,
}) {
  const seen = new Set();
  const items = [];
  projected.forEach(({ point, x, y }) => {
    const id = atlasPointId(point);
    const preview = previews?.[id];
    if (!id || seen.has(id) || (previews && highlightedIds.length && !preview)) return;
    seen.add(id);
    const place = point.name || preview?.location || atlasPointTitle(point, layer, true);
    const writing = preview?.writing || markerLabels[id];
    items.push({
      x,
      y,
      point,
      preview,
      place,
      title: writing || place || '查看地点',
      area: areaOf(point, preview, layer),
      communityHint: atlasCommunityHint(point, layer, preview),
      rank: Number(!!writing) + 2 * Number(!!preview?.recordingId) + 4 * Number(id === activeId),
    });
  });
  const occupied = [];
  const inset = scale === 1 && viewportHeight ? Math.max(0, 52 - (viewportHeight - height) / 2) : 0;
  return clusterMarkers(items, width, height, scale)
    .map((marker) => placeBubble(marker, width, height, occupied, inset));
}
