import { comparisonRows } from '@/components/lexicon/conceptExpressionGroups';
import { groupEntryPhonetics, sameRecordingDialect } from '@/utils/entryPhoneticGrouper';
import { readingLocation } from '@/utils/dialectTree';

const valid = (value) => /^[1-9]\d*$/u.test(value) && Number.isSafeInteger(Number(value));

// The public relation and expression pages are the only edge sources. No
// dictionary-wide character matching or offline experiment records here.
export function starNodes(expressions, concepts) {
  const items = new Map();
  const expressionsById = new Map();
  expressions.forEach((row) => {
    if (!valid(row?.entry_id) || !row.writing || (row.status && row.status !== 'reviewed')
      || row.questionable || row.revision?.questionable) return;
    if (!expressionsById.has(row.entry_id)) expressionsById.set(row.entry_id, []);
    expressionsById.get(row.entry_id).push(row);
  });
  expressionsById.forEach((group, id) => {
    const rows = comparisonRows([], group, 'star-');
    rows.forEach((row) => {
      if (row.variantId && (row.variant.status !== 'reviewed' || row.disputed
        || row.variant.inferred || row.variant.questionable
        || /推导|推测|拟音|待核|未核/u.test(row.variant.plan_note || ''))) return;
      const key = `entry-${id}-${row.variantId || 'word'}`;
      items.set(key, {
        key,
        id,
        kind: 'entry',
        label: row.writing,
        detail: [readingLocation(row.variant.dialect, true), row.pinyin].filter(Boolean).join(' · '),
        variantId: row.variantId,
        dialectId: row.dialectId,
        dialect: row.variant.dialect,
        ids: row.recordingIds,
      });
    });
  });
  concepts.forEach(({ concept, label }) => {
    if (!valid(concept?.id) || !concept.label) return;
    const key = `concept-${concept.id}`;
    if (!items.has(key)) {
      items.set(key, {
        key,
        id: concept.id,
        kind: 'concept',
        label: concept.label,
        detail: label || '相关概念',
        ids: [],
      });
    }
  });
  return [...items.values()];
}

// Settle a small star synchronously. A radial spring anchors each neighbour,
// and short-range repulsion keeps touch targets separated. No idle animation.
export function starLayout(nodes) {
  const size = Math.max(320, 116 * Math.ceil(Math.sqrt(nodes.length + 1)));
  const placed = nodes.map((node, i) => {
    const inner = nodes.length > 10 && i < 7;
    const count = nodes.length > 10 ? nodes.length - 7 : nodes.length;
    const angle = (2 * Math.PI * (inner ? i : (i - 7))) / (inner ? 7 : count);
    const radius = inner ? 0.2 : 0.39;
    const x = 0.5 + radius * Math.cos(angle);
    const y = 0.5 + radius * Math.sin(angle);
    return {
      ...node, x, y, originX: x, originY: y,
    };
  });
  for (let step = 0; step < 64; step += 1) {
    let delta = 0;
    placed.forEach((node, index) => {
      let dx = (node.originX - node.x) * 0.08;
      let dy = (node.originY - node.y) * 0.08;
      placed.forEach((other) => {
        if (node === other) return;
        const distance = Math.hypot(node.x - other.x, node.y - other.y);
        const repel = Math.max(0, (90 / size) - distance) / Math.max(distance, 0.001);
        dx += (node.x - other.x) * repel * 0.32;
        dy += (node.y - other.y) * repel * 0.32;
      });
      placed[index].x = Math.min(0.89, Math.max(0.11, node.x + dx));
      placed[index].y = Math.min(0.89, Math.max(0.11, node.y + dy));
      delta = Math.max(delta, Math.abs(dx), Math.abs(dy));
    });
    if (delta < 0.0005) break;
  }
  return { nodes: placed, size };
}

// Sense edges carry no audio metadata. Match the precise public entry and
// variant again before using any on-demand summary recording.
export function starEntryClips(node, entry) {
  if (!node.variantId || String(node.id) !== String(entry?.id)
    || entry.status !== 'reviewed' || entry.visibility !== true || entry.revision?.questionable
    || entry.display_writing !== node.label) return [];
  const groups = groupEntryPhonetics(entry, { recordings: entry.public_recordings || [] });
  const group = groups.find(({ variant, dialect }) => (
    String(variant?.id) === String(node.variantId) && variant?.status === 'reviewed'
    && sameRecordingDialect(node.dialect, dialect)
  ));
  return (group?.recordings || []).map(({ id }) => id);
}
