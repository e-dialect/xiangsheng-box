// This is a navigation index. Its members are still separate meaning families.
// Never feed its union into an atlas, a recorder, speech selection or sharing.
import { canonicalDialectCode } from './dialectTree';
import { readingMarks } from './wordRegister';
import { schemeSpelling } from './pronunciationAlignment';

function identity(family, row = family.indexLead || family.lead) {
  const { variant: v, dialect } = row;
  const writing = row.entry?.display_writing || row.writing;
  const point = dialect?.qualified_code;
  if (!writing || !point || !family.root || !v || row.disputed || row.questionable
      || row.stratumConflict || row.inferred || v.inferred || v.questionable
      || !['draft', 'reviewed'].includes(v.status)
      || /待核|未核|跨书异注|推测|推导|拟音/u.test(v.plan_note || '')) return null;
  const plan = schemeSpelling(v.plan_romanization);
  const ipa = v.ipa?.normalize('NFC').trim();
  if (!ipa || !plan.complete || !v.ipa_context) return null;
  const signature = JSON.stringify([family.root, writing, plan.text, ipa, v.ipa_context,
    readingMarks(writing, v)]);
  return {
    point, signature, reviewed: v.status === 'reviewed', only: row.readingOnly,
  };
}

// A unique parent witness may already be a member of a meaning family.
// It still needs its own source link. Family membership alone does not
// attest a homophone (e.g. two regional readings of the same concept).
function directoryItem(family) {
  const { lead, indexLead } = family;
  const id = identity(family);
  if (!id?.reviewed || id.only || !family.members.some((row) => row.readingOnly)) {
    return { family, id };
  }
  const source = indexLead && !lead.readingOnly ? identity(family, lead) : id;
  if (!source?.reviewed || source.signature !== id.signature) return { family, id };
  const attached = [];
  family.members.forEach((member) => {
    if (!member.readingOnly) return;
    const ref = identity(family, member);
    if (ref?.reviewed && ref.signature === id.signature
      && canonicalDialectCode(source.point).startsWith(`${canonicalDialectCode(ref.point)}.`)) {
      attached.push({ key: member.key, lead: member });
    }
  });
  if (!lead.readingOnly) return { family, id, attached };
  if (!attached.some((ref) => ref.lead === lead)) return { family, id: null };
  // Pinning changes the displayed source. Keep the directory's way back
  // to the lexical row without changing the pinned atlas, audio or share.
  return {
    family: {
      ...family,
      lead: indexLead,
      selection: family.preview || {
        source: indexLead, dialect: indexLead.dialect, region: indexLead.region,
      },
    },
    id,
    attached: attached.filter((ref) => ref.lead !== lead),
  };
}

function glosses({ lead }) {
  return (lead.meanings || []).filter((m) => !m.readingUncertain && !m.readingOnly)
    .map((m) => m.text?.trim().replace(/。$/u, '')).filter(Boolean);
}

function describe(group) {
  const meanings = [];
  const references = [];
  const anchors = new Map();
  const keys = new Set();
  const representative = group.find(({ id }) => id?.reviewed && !id.only) || group[0];
  // Only collapse literal duplicate summaries. All witnesses stay selectable,
  // even when the user arrived through a link to the secondary book.
  const matches = new Map();
  group.forEach(({ family, id, attached = [] }) => {
    references.push(...attached);
    family.members.forEach((member) => keys.add(member.key));
    if (family.lead.readingOnly) references.push(family);
    else if (id?.reviewed) {
      const labels = glosses(family);
      const row = { family, label: labels[0], alternatives: [] };
      anchors.set(family, row);
      labels.forEach((label) => {
        if (!matches.has(label)) matches.set(label, new Set());
        matches.get(label).add(row);
      });
    }
  });
  group.forEach(({ family }) => {
    if (family.lead.readingOnly) return;
    const labels = glosses(family);
    const hit = labels.length === 1 && matches.get(labels[0]);
    const row = anchors.get(family) || (hit?.size === 1 && [...hit][0]);
    if (row && row.family !== family) row.alternatives.push(family);
    const item = row || { family, label: labels[0], alternatives: [] };
    if (!meanings.includes(item)) meanings.push(item);
  });
  return {
    primary: representative.family, meanings, references, keys,
  };
}

export default function readingDirectory(families) {
  const items = families.map(directoryItem);
  const buckets = new Map();
  const indexed = new Map();
  items.forEach(({ id }) => {
    if (!id?.reviewed || id.only) return;
    if (!indexed.has(id.signature)) indexed.set(id.signature, new Set());
    indexed.get(id.signature).add(id.point);
  });
  items.forEach((item) => {
    const { id, family } = item;
    const points = id && indexed.get(id.signature);
    let bucket = family;
    if (points?.has(id.point)) bucket = JSON.stringify([id.signature, id.point]);
    else if (id?.only && id.reviewed) {
      // A book may describe an area while a dictionary names its town.
      // Link only a unique ancestor/descendant. No lateral sound borrowing.
      const nearby = [...(points || [])].filter((point) => (
        point.startsWith(`${id.point}.`) || id.point.startsWith(`${point}.`)
      ));
      if (nearby.length === 1) bucket = JSON.stringify([id.signature, nearby[0]]);
    }
    if (!buckets.has(bucket)) buckets.set(bucket, []);
    buckets.get(bucket).push(item);
  });
  return [...buckets.values()].map(describe);
}
