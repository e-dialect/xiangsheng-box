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
    const maxWidth = preview?.writingHint ? 146 : 92;
    const size = Math.max(56, Math.min(maxWidth, text + 20)) + ring + badge + audio;
    return {
      x,
      y,
      points,
      preview,
      title,
      caption,
      size,
      communityHint,
      key: points.map(atlasPointId).join(','),
      priority: lead.priority,
    };
  });
}

export function intersects(a, b) {
  return a.left < b.right && a.right > b.left && a.top < b.bottom && a.bottom > b.top;
}

// Keep the anchor at its actual coordinates. Prefer the same orientation
// for adjacent labels, then try the remaining edges before combining choices.
function placeBubble(marker, width, height, placed, inset) {
  const px = marker.x * width;
  const py = marker.y * height;
  const { size } = marker;
  const h = 46;
  const xOffsets = [size / 2, size - 6, 6, size * 0.75, size * 0.25];
  const options = [py - h - 4, py + 4].flatMap((y) => xOffsets.map((dx) => [px - dx, y]));
  [h / 2, h - 6, 6].forEach((dy) => {
    options.push([px - size - 4, py - dy], [px + 4, py - dy]);
  });
  let fitted = null;
  options.some(([x, y]) => {
    const left = Math.max(0, Math.min(width - size, x));
    const top = Math.max(inset, Math.min(height - h, y));
    const box = {
      left, top, right: left + size + 4, bottom: top + h + 4,
    };
    if (placed.some((other) => intersects(box, other.box))) return false;
    fitted = {
      ...marker, box, dx: left - px, dy: top - py, packed: false,
    };
    return true;
  });
  return fitted;
}

// A screen-space fallback, independent of dialect or administrative grouping.
// Keep the existing label, coordinate and sound together. The extra count uses
// the caption line, so a newly packed group cannot widen into its neighbor.
function addNearbyChoice(placed, marker, width, height) {
  const distance = (item) => ((item.x - marker.x) * width) ** 2
    + ((item.y - marker.y) * height) ** 2;
  const closest = placed.reduce((a, b) => (distance(a) <= distance(b) ? a : b));
  closest.packed = true;
  closest.points.push(...marker.points);
  if (marker.communityHint) closest.communityHint = marker.communityHint;
}

export function atlasMarkers(projected, {
  previews, markerLabels, highlightedIds, layer, width, height, scale,
  activeId, selectedId, viewportHeight,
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
    const title = [writing, preview?.writingHint].filter(Boolean).join(' ');
    const priority = 2 * Number(id === activeId) + Number(id === selectedId);
    items.push({
      x,
      y,
      point,
      preview,
      place,
      title: title || place || '查看地点',
      area: areaOf(point, preview, layer),
      communityHint: atlasCommunityHint(point, layer, preview),
      priority,
      rank: Number(!!writing) + 2 * Number(!!preview?.recordingId) + 4 * priority,
    });
  });
  const placed = [];
  const inset = scale === 1 && viewportHeight ? Math.max(0, 52 - (viewportHeight - height) / 2) : 0;
  clusterMarkers(items, width, height, scale)
    .sort((a, b) => b.priority - a.priority)
    .forEach((marker) => {
      const fitted = placeBubble(marker, width, height, placed, inset);
      if (fitted) placed.push(fitted);
      else addNearbyChoice(placed, marker, width, height);
    });
  return placed;
}
