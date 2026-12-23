import { isHan, readingText, schemeSpelling } from '@/utils/pronunciationAlignment';
import { isPublicWordRecording } from '@/utils/entryPhoneticGrouper';
import { validRecordingId } from '@/services/sharedRecording';
import { observedSurvey, pairMeasurements } from './observedPronunciations';

const atPoint = (row, point) => point.id && row?.dialect?.id === point.id
  && row.dialect.qualified_code === point.code;

function citation(rows, point) {
  const items = rows.filter((row) => atPoint(row, point));
  if (items.length !== 1) return null;
  const [reading] = items;
  if (reading.ipa_context !== 'citation' || reading.inferred || reading.questionable
      || (reading.status && reading.status !== 'reviewed')) return null;
  const plan = schemeSpelling(reading.plan_romanization);
  if (!plan.complete || !/^[a-z]+ⁿ?[1-7]$/iu.test(plan.text)) return null;
  return { plan: plan.text, tone: plan.text.slice(-1), register: reading.reading_type || '' };
}

// Character IDs and entry pronunciation IDs belong to different tables.
// Require an exact reviewed single-writing entry with one matching reading
// on each side. A clip illustrates that entry, never the survey recording.
function clipsFor(row, points, readings) {
  const candidates = [];
  (row.entries || []).forEach((entry) => {
    if (entry.status !== 'reviewed' || entry.writings?.length !== 1
        || entry.writings[0] !== row.character) return;
    const ids = points.map((point, index) => {
      const checked = (entry.readings || []).filter((item) => atPoint(item, point));
      if (checked.length !== 1 || checked[0].status !== 'reviewed') return null;
      const documented = citation(checked, point);
      if (!documented || documented.plan !== readings[index].plan
          || documented.register !== readings[index].register) return null;
      const clip = (entry.recordings || []).find((recording) => (
        atPoint(recording, point) && !recording.is_test && validRecordingId(recording.id)
          && recording.recording_type === 'word' && recording.link_role === 'primary'
          && isPublicWordRecording(recording)
          && (recording.reading_type || '') === documented.register
      ));
      return clip?.id;
    });
    if (ids.every(Boolean) && String(ids[0]) !== String(ids[1])) candidates.push(ids);
  });
  return candidates.length === 1 ? candidates[0] : [];
}

export function toneFlows(rows, left, right) {
  if (!left?.id || !right?.id || left.id === right.id || left.code === right.code) return [];
  const groups = new Map();
  const seen = new Set();
  rows.forEach((row) => {
    const char = readingText(row?.character);
    if ([...char].length !== 1 || !isHan(char) || seen.has(char)) return;
    const points = [left, right];
    const readings = points.map((point) => citation(row.character_readings || [], point));
    const [a, b] = readings;
    if (!a || !b || a.register !== b.register) return;
    seen.add(char);
    const key = `${a.tone}-${b.tone}`;
    if (!groups.has(key)) {
      groups.set(key, {
        key, left: a.tone, right: b.tone, label: `${a.tone} → ${b.tone}`, examples: [],
      });
    }
    groups.get(key).examples.push({
      char, a: a.plan, b: b.plan, recordings: clipsFor(row, points, readings),
    });
  });
  return [...groups.values()].sort((a, b) => a.key.localeCompare(b.key));
}

export function surveyMetrics(catalog, left, right) {
  const survey = observedSurvey(catalog);
  const segmental = pairMeasurements(survey, left, right, 'segmental');
  return pairMeasurements(survey, left, right, 'identical').map((row, i) => ({
    key: row.key,
    label: `${row.anchor.sample} · ${row.other.sample}`,
    common: row.common,
    source: survey.source,
    metrics: [
      { label: '声韵相同', count: segmental[i].count, percent: segmental[i].percent },
      { label: '声韵与调类都相同', count: row.count, percent: row.percent },
    ],
  }));
}
