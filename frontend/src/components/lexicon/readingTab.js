import { alternateSpelling } from '@/services/puxianSpelling';
import { groupsByReading } from '@/utils/regionalReadings';
import { readingPlace } from '@/utils/readingContext';
import readingLabels from '@/utils/readingLabels';
import { hanCharacters, schemeSpelling } from '@/utils/pronunciationAlignment';
import { readingMarks } from '@/utils/wordRegister';

export default function readingTab({
  local, detailed, dialect: point, familyTab,
  key, writing, entry, variant, region, projection, stratum, stratumConflict, recordings, value,
}) {
  const inferred = Boolean(projection?.inferred && projection.spelling);
  const dialect = projection?.dialect || point || variant?.dialect
    || variant?.region || entry?.usage_dialect;
  const place = familyTab && groupsByReading(dialect)
    ? '' : readingPlace(dialect, projection?.region || region, local, detailed);
  const supported = !/推导|推测|拟音|待核|未核/u.test(variant?.plan_note || '');
  const plan = schemeSpelling(variant?.plan_romanization);
  const planReading = entry?.planView !== false
    && (variant?.plan_version || variant?.plan_romanization);
  const alternate = supported && !variant?.questionable && alternateSpelling(writing, variant);
  let spelling = '';
  if (inferred) spelling = projection.spelling;
  else if (alternate?.text) spelling = alternate.text;
  else if (supported && planReading && variant?.status === 'reviewed' && plan.complete) spelling = plan.text;
  else if (supported && !planReading) {
    spelling = variant?.base_romanization || variant?.romanization
      || variant?.surface_romanization || variant?.ipa;
  }
  const fallback = recordings?.length ? '有录音' : '未注音';
  const text = spelling || (variant ? '读音待核' : fallback);
  const characters = hanCharacters(writing);
  const marks = readingMarks(writing, variant, stratum, stratumConflict);
  const syllables = String(spelling || '').trim().split(/\s+/u).filter(Boolean);
  const aligned = syllables.length === characters.length && characters.length > 0;
  const units = aligned ? syllables.map((syllable, index) => ({
    text: syllable, mark: marks[index], inferred,
  })) : [
    { text, inferred },
    ...marks.filter(Boolean).map((mark) => ({ mark })),
  ];
  const registers = marks.map((mark, index) => (mark ? `${characters[index]}${mark}读` : ''));
  return {
    key,
    value,
    comparisonPoint: (variant || inferred) && place ? dialect : null,
    region: place,
    units,
    label: [text, place, ...registers, inferred ? '推读' : ''].filter(Boolean).join('，'),
  };
}

export function compareTabs(rows) {
  const label = readingLabels(rows.map((row) => row.comparisonPoint));
  return rows.map((row) => {
    const region = label(row.comparisonPoint);
    if (!region || region === row.region) return row;
    return {
      ...row,
      region,
      label: row.label.replace(`，${row.region}`, `，${region}`),
    };
  });
}

// A gloss distinguishes homophones. Omit location here: it belongs to a
// particular attestation in the comparison panel, not to the definition.
export function meaningTab(family, local) {
  const { key, lead, selection } = family;
  const tab = readingTab({
    ...lead, key, projection: selection, value: lead, local, familyTab: true,
  });
  const meaning = lead.meanings.find((item) => item.text && !item.readingUncertain);
  if (!meaning || lead.readingOnly) return tab;
  const text = (meaning.hint || meaning.text).trim().split(/[。；\n]/u)[0];
  const short = Array.from(text);
  const hint = short.length > 12 ? `${short.slice(0, 12).join('')}…` : text;
  return {
    ...tab,
    comparisonPoint: null,
    region: hint,
    label: [text, tab.label].filter(Boolean).join('，'),
  };
}
