import { isHan, isVariationSelector, readingText } from './pronunciationAlignment';

// This is a display projection only. Do not use it to identify a spoken variant
// or to grant speech playback for a phrase containing punctuation.
function writingUnits(writing) {
  const units = [];
  let index = 0;
  [...readingText(writing)].forEach((char) => {
    const last = units[units.length - 1];
    if (last && isVariationSelector(char)) {
      last.char += char;
    } else if (isHan(char) || char === '□') {
      units.push({ char, index, isPunct: false });
      index += 1;
    } else if (/[\p{P}\p{S}]/u.test(char)) {
      units.push({ char, index: -1, isPunct: true });
    } else if (last?.index === -1 && !last.isPunct) {
      // Keep a Latin word or a number together on the writing baseline.
      last.char += char;
    } else {
      units.push({ char, index: -1, isPunct: false });
    }
  });
  return units;
}

export function rubyCharacters(writing) {
  return writingUnits(writing).filter((unit) => unit.index >= 0).map((unit) => unit.char);
}

export function alignRuby(writing, spelling, marks = [], unaligned = false) {
  const units = writingUnits(writing);
  const count = units.filter((unit) => unit.index >= 0).length;
  const syllables = readingText(spelling).split(/[\s-]+/u).filter(Boolean);
  const aligned = !unaligned && count > 0 && count === syllables.length;
  const validMarks = Array.isArray(marks) && marks.length === count;
  return {
    aligned,
    units: units.map((unit) => ({
      ...unit,
      syllable: aligned && unit.index >= 0 ? syllables[unit.index] : '',
      stratumMark: validMarks && unit.index >= 0 ? marks[unit.index] || '' : '',
    })),
  };
}
