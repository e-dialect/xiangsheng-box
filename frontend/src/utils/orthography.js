import { rubyCharacters } from './rubyAligner';

const labels = {
  missing_glyph: '缺字记音',
  orthographic: '本字',
  semantic_loan: '训读',
  loan: '同音借字',
  popular: '方言俗字',
  proposed: '拟测本字·存疑',
  romanization: '罗马字',
  phonetic: '拟音',
};

// Only the server's public entry projection authorizes a type. In particular,
// the old nested WritingForm may have an implicit, unreviewed type.
export function displayWritings(entry) {
  const primary = entry?.display_writing || entry?.writing;
  const rows = entry?.display_writings ?? entry?.writings ?? [];
  const forms = new Map();
  if (primary) forms.set(primary, null);
  rows.forEach((item) => {
    if (!item || item.is_current === false || item.status === 'rejected') return;
    const text = typeof item === 'string' ? item : item.writing?.text || item.text;
    if (typeof text !== 'string' || !text.trim() || forms.get(text)) return;
    const form = entry.display_writings ? item : {};
    const verified = form.is_verified_type === true && !text.includes('□');
    const label = verified && Object.prototype.hasOwnProperty.call(labels, form.form_type)
      ? labels[form.form_type] : '';
    const sources = (form.sample_sources || []).slice(0, 2).join('、');
    const caption = [
      sources,
      form.source_count > 0 && `共 ${form.source_count} 处来源`,
      form.recording_count > 0 && `${form.recording_count} 条实录`,
    ].filter(Boolean).join(' · ');
    forms.set(text, {
      text, label, caption, note: label ? form.type_note : '',
    });
  });
  return [...forms.values()].map((form) => form || { text: primary });
}

export function writingHint(entry, regional = false) {
  const forms = displayWritings(entry);
  const count = forms.length;
  if (count < 2) return '';
  const match = entry.matched_writing?.text;
  if (match && forms.slice(1).some((form) => form.text === match)) {
    return `（又作：${match}${count > 2 ? ` · 共 ${count} 写` : ''}）`;
  }
  if (count === 2) return `又作 ${forms[1].text}`;
  return regional ? `异写 · ${count}` : `共 ${count} 写`;
}

export function semanticLoan(entry, writing) {
  const chars = rubyCharacters(writing);
  return chars.length === 1 && chars[0] === writing
    && displayWritings(entry).some((form) => form.text === writing && form.label === '训读');
}

// A positional comparison is a projection of the supplied whole words.
// Never synthesize, link to or count a Cartesian product of slot values.
export function writingSlots(forms, spelling) {
  const sounds = spelling.trim().split(/[\s-]+/u);
  if (forms.length < 3 || sounds.length < 2
    || sounds.some((sound) => !/\p{L}/u.test(sound) || /[\p{Script=Han}□]/u.test(sound))) return [];
  const rows = forms.map(({ text }) => rubyCharacters(text));
  if (rows.some((row, i) => row.length !== sounds.length || row.join('') !== forms[i].text)) {
    return [];
  }
  return sounds.map((sound, index) => ({
    sound, choices: [...new Set(rows.map((row) => row[index]))].join(' · '),
  }));
}
