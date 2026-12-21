const LETTERS = '[a-zA-ZÀ-ÖØ-öø-ʯᴀ-ᶿḀ-ỿβθχφ]';
const MODIFIERS = '[ʰ-ˤˮ-˿ⁿ]';
const COMBINING = '[\\u0300-\\u036f\\u1dc0-\\u1dff]';
const PHONETIC_BODY = `[ˈˌ]?${LETTERS}(?:${LETTERS}|${MODIFIERS}|${COMBINING})*`;
const TONE = '(?:[0-9０-９]{1,3}|[⁰¹²³⁴⁵⁶⁷⁸⁹]{1,3}|[˥˦˧˨˩]{1,3})';
const TONE_MARKED = new RegExp(PHONETIC_BODY + TONE, 'gu');
const UNMARKED = new RegExp(`^${PHONETIC_BODY}$`, 'u');
const NUCLEUS = /[aeiouyAEIOUYəɑɐɒæɚɛɜɘɞɤɨɪɯɵɔœøɶʉʊʌʏɿʅ]|\u0329|\u030d/u;
const PLAN_SYLLABLE = /^(?:[abcdeghiklmnoprstuwyz]+ⁿ?[1-7]?|□)$/iu;
const PLAN_TONED = /[abcdeghiklmnoprstuwyz]+ⁿ?[1-7]/giu;

export const readingText = (value) => (typeof value === 'string' ? value.trim() : '');

// Presentation only. Copy, comparison, playback and evidence use the source value.
export function formatIpa(value) {
  const symbols = readingText(value).replace(/^\[([\s\S]*)\]$/u, '$1')
    .replace(/^\/+|\/+$/gu, '').trim();
  return symbols ? `/${symbols}/` : '';
}

export function legacyIpaKey(ipa) {
  if (typeof ipa !== 'string') return '';
  const digits = (tone) => String('⁰¹²³⁴⁵'.indexOf(tone));
  // Match the legacy stop-aspiration notation handled by accent_formants.normalize.
  // A real standalone /h/ and the actual vowel and contour must be preserved.
  return ipa.trim().normalize('NFD').replace(/[⁰¹²³⁴⁵]/gu, digits)
    .replace(/ʦ/gu, 'ts')
    .replace(/^(ts|[ptk])h/u, '$1ʰ');
}

export function isHan(character) {
  const point = character.codePointAt(0);
  return point === 0x3007 || (point >= 0x3400 && point <= 0x4dbf)
    || (point >= 0x4e00 && point <= 0x9fff) || (point >= 0xf900 && point <= 0xfaff)
    || (point >= 0x20000 && point <= 0x2ee5f) || (point >= 0x2f800 && point <= 0x2fa1f)
    || (point >= 0x30000 && point <= 0x323af);
}

export function isVariationSelector(character) {
  const point = character.codePointAt(0);
  return (point >= 0xfe00 && point <= 0xfe0f) || (point >= 0xe0100 && point <= 0xe01ef);
}

export function hanCharacters(writing) {
  const characters = [];
  const points = [...readingText(writing)];
  for (let index = 0; index < points.length; index += 1) {
    const character = points[index];
    if (isHan(character)) {
      characters.push(character);
    } else if (isVariationSelector(character) && characters.length) {
      characters[characters.length - 1] += character;
    } else {
      return [];
    }
  }
  return characters;
}

export function observedSyllables(value, count) {
  const text = readingText(value);
  if (!count || !text) return [];
  const groups = text.split(/\s+/u);
  const syllables = groups.flatMap((group) => {
    const marked = group.match(TONE_MARKED) || [];
    if (marked.join('') === group) return marked;
    if (groups.length > 1 && UNMARKED.test(group) && NUCLEUS.test(group.normalize('NFD'))) {
      return [group];
    }
    return [null];
  });
  return syllables.length === count && syllables.every(Boolean) ? syllables : [];
}

export function alignedSyllables(writing, value) {
  return observedSyllables(value, hanCharacters(writing).length);
}

function changeParts(base, surface) {
  const before = [...base.normalize('NFC')];
  const after = [...surface.normalize('NFC')];
  if (before.join('') === after.join('')) return [{ text: surface }];

  let start = 0;
  let end = after.length;
  let beforeEnd = before.length;
  while (start < end && before[start] === after[start]) start += 1;
  while (end > start && beforeEnd > start && before[beforeEnd - 1] === after[end - 1]) {
    end -= 1;
    beforeEnd -= 1;
  }
  if (start === end) return [{ text: surface }];
  return [
    { text: after.slice(0, start).join('') },
    { text: after.slice(start, end).join(''), changed: true },
    { text: after.slice(end).join('') },
  ].filter(({ text }) => text);
}

function unconvertedRomanization(base, surface, original, ipaContext) {
  const same = base && surface && base.normalize('NFC') === surface.normalize('NFC');
  const baseLabel = ipaContext === 'connected' && !surface ? '逐字本调' : '本调（单读）';
  const rows = [];

  if (same) {
    rows.push({
      id: 'shared', label: '本调与连读相同', shortLabel: '本调与连读', text: base,
    });
  } else {
    if (base) {
      rows.push({
        id: 'base', label: baseLabel, shortLabel: '逐字本调', text: base,
      });
    }
    if (base && surface) {
      rows.push({
        id: 'surface', label: '连读（已标注）', shortLabel: '连读', text: surface,
      });
    }
  }
  if (!base && (surface || original)) {
    rows.push({
      id: 'original', label: '拼音（原记录）', shortLabel: '原记拼音', text: surface || original,
    });
  }
  return rows;
}

export function schemeSpelling(value) {
  if (typeof value !== 'string' || !value.trim()) return { text: '', complete: false };
  const words = value.normalize('NFC').split(/\s+/u);
  if (words.every((word) => PLAN_SYLLABLE.test(word))) {
    return { text: words.join(' '), complete: words.every((word) => /[1-7]$/.test(word)) };
  }
  const compact = words.join('');
  const syllables = compact.match(PLAN_TONED) || [];
  if (syllables.join('') === compact) return { text: syllables.join(' '), complete: true };
  return { text: '', complete: false };
}

// Only the display line accepts hyphens. Speech checks and source matching
// must continue to use the original, strictly parsed plan.
export function displaySchemeSpelling(value) {
  return schemeSpelling(readingText(value).replace(/-+/gu, ' ').trim());
}

function sourceNotation(base, surface, original, paired) {
  return [
    {
      id: 'source-base',
      label: paired && schemeSpelling(base).complete ? '原书拼音（逐字本调）' : '原书拼音',
      text: base,
    },
    { id: 'source-notation', label: '原书标音', text: surface === base ? '' : surface },
    { id: 'source-alias', label: '原书标音', text: [base, surface].includes(original) ? '' : original },
  ].filter((row) => row.text);
}

function citationNotation(writing, variant) {
  const plan = readingText(variant.plan_romanization);
  if (plan) {
    if (variant.plan_format === 'phrase' && readingText(variant.plan_version)) {
      // A phrase can contain alternatives, white/literary forms and ellipses.
      // Never align a multi-part phrase to a single line of characters.
      const simple = displaySchemeSpelling(plan);
      if (!simple.text || simple.text.split(' ').length !== hanCharacters(writing).length) {
        const clean = plan.replace(/（[白文]）/gu, '').replace(/\(h\)/giu, 'h')
          .replace(/[()/?.…]/gu, ' ').trim();
        const parts = clean.split(/\s+/u);
        if (parts.every((part) => PLAN_SYLLABLE.test(part))) {
          return {
            label: '默认拼音',
            shortLabel: '默认拼音',
            text: plan,
            sentence: true,
            complete: parts.every((part) => /[1-7]$/.test(part)),
          };
        }
        return { text: '', complete: false };
      }
    }
    const scheme = displaySchemeSpelling(plan);
    const characterCount = hanCharacters(writing).length;
    if (characterCount && scheme.text.split(' ').length !== characterCount) {
      return { text: '', complete: false };
    }
    return {
      ...scheme,
      label: scheme.complete ? '逐字本调（方案拼音）' : '方案拼法',
      shortLabel: scheme.complete ? '本调拼音' : '方案拼法',
    };
  }
  // A number in the range 1–7 in a user transcription may be an IPA
  // contour. Present the original on request until it has an explicit plan.
  return { text: '', complete: false };
}

function pronunciationRows(writing, variant, preferCitation) {
  const base = readingText(variant.base_romanization);
  const surface = readingText(variant.surface_romanization);
  const plan = readingText(variant.plan_romanization);
  const raw = readingText(variant.romanization) || readingText(variant.pinyin);
  const original = raw === plan ? '' : raw;
  const ipa = readingText(variant.ipa);
  const filedPlan = plan || readingText(variant.plan_version);
  const strict = preferCitation || Boolean(filedPlan);
  const citation = strict ? citationNotation(writing, variant) : null;
  const rows = strict ? [] : unconvertedRomanization(base, surface, original, variant.ipa_context);
  if (citation?.text) rows.push({ id: 'citation', ...citation });
  if (ipa) {
    const labels = { citation: '本调（IPA）', connected: '实际连读（IPA）' };
    const label = ['citation', 'connected'].includes(variant.ipa_context) ? labels[variant.ipa_context] : '';
    rows.push({
      id: 'ipa', label: label || 'IPA（原记录）', shortLabel: label || '原记 IPA', text: ipa,
    });
  }
  const sources = strict ? sourceNotation(base, surface, original, Boolean(plan)) : [];
  const hasReading = Boolean(filedPlan || base || surface || original || ipa);
  const pending = strict && !citation.complete && hasReading;
  return {
    rows, sources, pending, citationPresentation: strict,
  };
}

export function pronunciationSummary(writing, variant, preferCitation = false) {
  if (!variant) return '';
  const {
    rows, pending, citationPresentation,
  } = pronunciationRows(writing, variant, preferCitation);
  if (!citationPresentation) {
    return variant.surface_romanization || variant.base_romanization || variant.ipa || '';
  }
  const row = rows[0];
  const value = row?.id === 'ipa' ? `${row.shortLabel} ${row.text}` : row?.text;
  return [value, pending ? '本调待核' : ''].filter(Boolean).join(' · ');
}

export function pronunciationLayout(writing, variant, preferCitation = false) {
  const characters = hanCharacters(writing);
  const {
    rows, sources, pending, citationPresentation,
  } = pronunciationRows(writing, variant, preferCitation);
  const forms = rows.map((row) => {
    const syllables = row.id === 'citation'
      ? row.text.split(' ') : observedSyllables(row.text, characters.length);
    if (row.sentence) return { ...row, syllables: [] };
    return { ...row, syllables: syllables.length === characters.length ? syllables : [] };
  });
  const comparisons = {
    base: forms.find(({ id, syllables }) => id === 'surface' && syllables.length),
    surface: forms.find(({ id, syllables }) => id === 'base' && syllables.length),
  };
  const blocks = [];
  forms.forEach((form) => {
    if (!form.syllables.length) {
      blocks.push({ id: form.id, form });
      return;
    }
    const comparison = comparisons[form.id];
    const row = {
      ...form,
      parts: form.syllables.map((text, index) => (
        comparison ? changeParts(comparison.syllables[index], text) : [{ text }]
      )),
    };
    const previous = blocks[blocks.length - 1];
    if (previous?.rows) previous.rows.push(row);
    else blocks.push({ id: form.id, rows: [row] });
  });
  return {
    characters, blocks, sources, pending, citationPresentation,
  };
}
