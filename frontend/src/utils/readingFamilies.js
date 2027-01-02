import { hasSourceSense } from './senseIdentity';
import { readingStratumOf } from './entryPhoneticGrouper';
import { canonicalDialectCode } from './dialectTree';
import { readingRoot, resolveRegionalReading, selectionPriority } from './regionalReadings';
import { readingMarks } from './wordRegister';
import { inheritReadingRegisters } from './readingRegisterEvidence';
import { schemeSpelling } from './pronunciationAlignment';

const code = (r) => canonicalDialectCode(r.dialect?.qualified_code);
const form = (r) => r.entry?.display_writing || r.writing;
const register = (r) => readingStratumOf(r.variant || {});
function distinctPoints(a, b) {
  if (code(a) && code(b)) return code(a) !== code(b);
  const x = a.dialect?.id;
  const y = b.dialect?.id;
  return x && y && String(x) !== String(y);
}
const usable = (r) => r.variant && r.variant.status !== 'disputed' && !r.variant.questionable
  && !r.disputed && !r.questionable && !r.stratumConflict;
const normalized = (value) => (value || '').trim().normalize('NFC').replace(/\s+/gu, ' ');
const shared = (left, right) => left?.some((id) => id && right?.includes(id));

function phoneticLink(a, b) {
  if (a.variant.status !== 'reviewed' || b.variant.status !== 'reviewed') return false;
  const left = normalized(a.variant.ipa);
  if (left && left === normalized(b.variant.ipa)
    && a.variant.ipa_context === b.variant.ipa_context) return true;
  const pa = schemeSpelling(a.variant.plan_romanization);
  const pb = schemeSpelling(b.variant.plan_romanization);
  if (pa.complete && pb.complete && pa.text === pb.text) return true;
  if (a.variant.plan_version || b.variant.plan_version) return false;
  const reading = normalized(a.reading);
  return Boolean(reading && !reading.includes('□') && reading === normalized(b.reading));
}

function compatible(a, b) {
  if (readingRoot(a.dialect) !== readingRoot(b.dialect)) return false;
  if (!usable(a) || !usable(b) || !form(a) || form(a) !== form(b) || !distinctPoints(a, b)
    || (register(a) && register(b) && register(a) !== register(b))) return false;
  const left = readingMarks(form(a), a.variant);
  const right = readingMarks(form(b), b.variant);
  return left.every((mark, i) => !mark || !right[i] || mark === right[i]);
}

export function knownRelation(a, b) {
  if (!compatible(a, b)) return false;
  if (shared(a.senseIds, b.senseIds)) return true;
  // Two places sharing an exact concept still need a phonetic link.
  return shared(a.exactConcepts, b.exactConcepts) && phoneticLink(a, b);
}

// A spelling-only register can sit beside an attested reading if it has
// exactly one compatible destination in its own subtree. It supplies no
// gloss, recording or reading type to the other records.
function sameParentReading(parent, child) {
  if (!compatible(parent, child) || !code(parent)
    || !code(child).startsWith(`${code(parent)}.`)) return false;
  const plan = schemeSpelling(parent.variant.plan_romanization);
  return parent.variant.status === 'reviewed' && child.variant.status === 'reviewed'
    && plan.complete && plan.text === schemeSpelling(child.variant.plan_romanization).text;
}

// A book's modern gloss and a reviewed historical link have different
// evidence requirements. A second competing link vetoes a whole-group claim.
function comparison(rows) {
  const refs = rows.flatMap((row) => row.correspondences || []);
  if (!refs.length || rows.some((row) => !usable(row) || row.inferred
    || row.variant.status !== 'reviewed' || row.variant.inferred)) return {};
  const groups = new Set(refs.map((ref) => ref.group).filter(Boolean));
  const readings = new Set(refs.map((ref) => ref.mandarin).filter(Boolean));
  if (groups.size > 1 || readings.size > 1) return {};
  const [group] = groups;
  const approved = group && /^[a-f0-9]{64}$/u.test(group)
    && refs.some((ref) => ref.group === group && ref.approved === true);
  return {
    mandarin: [...readings][0] || '',
    alignment: approved ? group : '',
  };
}

function card(rows, local) {
  const members = inheritReadingRegisters(rows, { knownFamily: true });
  const choices = members.filter((row) => !row.readingOnly);
  if (rows[0].meaningId) {
    choices.sort((a, b) => Number(b.variant?.status === 'reviewed')
      - Number(a.variant?.status === 'reviewed'));
  }
  const selection = resolveRegionalReading(choices.length ? choices : members, local);
  return {
    key: rows[0].key,
    members,
    lead: selection.source,
    selection,
    root: readingRoot(selection.dialect),
    ...comparison(rows),
  };
}

// Find the whole connected component before collapsing it. Changing the
// preferred point or page order cannot cause an ambiguous link to win.
function connectedGroups(rows) {
  const groups = [];
  const pending = new Set(rows);
  rows.forEach((seed) => {
    if (!pending.delete(seed)) return;
    const linked = [seed];
    for (let i = 0; i < linked.length; i += 1) {
      const current = linked[i];
      pending.forEach((other) => {
        if (knownRelation(current, other)) {
          linked.push(other);
          pending.delete(other);
        }
      });
    }
    const safe = linked.every((row, i) => linked.slice(0, i).every((a) => compatible(a, row)));
    if (safe) groups.push(linked);
    else linked.forEach((row) => groups.push([row]));
  });
  return groups;
}

// Prefer a contextual meaning over an unassigned character or an audio-only
// card at the same level. A real local reading always stays discoverable.
function contextRank({ lead }, local) {
  if (local && (code(lead) ? code(lead) === canonicalDialectCode(local.qualified_code)
    : lead.dialect?.id && lead.dialect.id === local.id)) return 0;
  return Number(Boolean(lead.readingOnly || !lead.variant));
}

function withinLanguage(sounds, local) {
  const supplements = [];
  const primary = [];
  const meanings = new Map();
  sounds.forEach((row) => {
    if (row.readingOnly && usable(row)
        && !row.meanings?.some((m) => m.text || m.examples?.length)) {
      supplements.push(row);
    } else if (row.meaningId && form(row) && usable(row)) {
      const key = JSON.stringify([form(row), row.meaningId]);
      if (!meanings.has(key)) meanings.set(key, []);
      meanings.get(key).push(row);
    } else primary.push(row);
  });
  // An exact, sense-scoped link licenses comparison even between distinct
  // readings or several sources at one point. It is not sound equivalence.
  const groups = [...meanings.values(), ...connectedGroups(primary)];
  supplements.forEach((row) => {
    const candidates = groups.filter((group) => group.every((other) => compatible(row, other))
      && group.some((other) => sameParentReading(row, other)));
    if (candidates.length === 1) candidates[0].push(row);
    else groups.push([row]);
  });
  const position = new Map(sounds.map((row, index) => [row.key, index]));
  return groups.map((group) => card(group, local)).sort((a, b) => (
    contextRank(a, local) - contextRank(b, local)
      || selectionPriority(b.selection, local) - selectionPriority(a.selection, local)
      || position.get(a.key) - position.get(b.key)
  ));
}

function byLanguage(items, getRoot) {
  const parts = new Map();
  items.forEach((item) => {
    const root = getRoot(item);
    if (!parts.has(root)) parts.set(root, []);
    parts.get(root).push(item);
  });
  return parts;
}

// Partition first so that neither evidence nor quadratic matching work grows
// across independent languages. Never pass a foreign source to local rules.
export function readingFamilies(sounds, local) {
  const home = readingRoot(local);
  const groups = byLanguage(sounds, (row) => readingRoot(row.dialect));
  const roots = [...groups.keys()].sort((a, b) => Number(b === home) - Number(a === home));
  return roots.flatMap((root) => withinLanguage(groups.get(root), root === home ? local : null));
}

// A group cursor follows the listener’s accent. A reading link explicitly
// requests the source, even when the same member also anchors a projection.
export function linkedFamily(families, reading, sense) {
  if (!reading && !sense) return null;
  const matches = !reading ? families : families.filter(({ members }) => members.some((sound) => (
    String(sound.variant?.id) === String(reading)
    || sound.originals?.some((row) => String(row.reading) === String(reading))
  )));
  return (sense && matches.find(({ members }) => members.some((row) => (
    hasSourceSense(row, sense)
  )))) || (reading ? matches[0] : null);
}

export function pinSource(families, matches) {
  return families.map((family) => {
    const lead = family.members.find(matches);
    if (!lead) return family;
    return {
      ...family,
      indexLead: family.lead,
      lead,
      // Preserve a manual way back without mounting a synthetic player.
      preview: family.selection.speech ? family.selection : null,
      selection: { source: lead, region: lead.region, dialect: lead.dialect },
    };
  });
}

// A language switch follows an approved alignment only if both endpoints
// are unique. Otherwise it opens that language's own index, without suggesting
// that its first sound corresponds to the currently selected one.
export function readingNavigator(families, local, soundKey = '') {
  const parts = byLanguage(families, (item) => item.root);
  const selected = soundKey && families.find((family) => (
    family.members.some((row) => row.key === soundKey)
  ));
  const home = readingRoot(local);
  const fallback = parts.has(home) ? home : families[0]?.root;
  const root = selected ? selected.root : fallback;
  const rows = parts.get(root) || [];
  const current = selected || rows[0];
  const matches = (items) => items.filter((family) => (
    current?.alignment && current.alignment === family.alignment
    && form(current.lead) === form(family.lead)
  ));
  const unique = matches(rows).length === 1;
  const choices = [...parts].map(([language, items]) => {
    const peers = unique ? matches(items) : [];
    const paired = language !== root && peers.length === 1;
    const other = paired ? peers[0] : items[0];
    const target = language === root ? current : other;
    return {
      root: language, paired, sound: target.lead, selection: target.selection,
    };
  });
  return {
    root, choices, families: rows, current,
  };
}
