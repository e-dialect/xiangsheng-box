import { expect, it, vi } from 'vitest';
import { writtenFormSense, writtenFormShare } from '@/services/contentShare';

vi.mock('@/const/urls', async (importOriginal) => ({
  ...await importOriginal(),
  BASE_URL: 'https://example.invalid',
}));

it('shares a source-only sense and cover only when its exact witness is public', () => {
  const region = { id: 1, name: '东岸', qualified_code: '示例.东岸' };
  const reading = { id: 21, status: 'reviewed', region, plan_romanization: 'aa1' };
  const first = {
    id: 1, entry_id: 11, writing: '例', pronunciations: [reading], gloss: '步行',
  };
  const second = { ...first, id: 305, gloss: '商号' };
  const original = { key: 'entry-11-reading-21', id: '11', reading: 21 };
  // The reader can provide trusted identity in sourceSenseIds alone.
  const active = {
    originals: [original],
    dialect: region,
    meanings: [{ sourceSenseIds: [305], hint: second.gloss, entries: ['11'] }],
  };
  const page = {
    writing: second.writing,
    preferred: { sense: 305 },
    rows: [first, second],
    active,
    primaryRecord: original,
  };

  const link = writtenFormShare(page);
  expect(writtenFormSense(page)).toBe(305);
  expect(new URLSearchParams(link.query).get('sense')).toBe('305');
  expect(new URL(link.imageUrl).searchParams.get('sense_id')).toBe('305');
  expect(link.title).toContain(second.gloss);
  for (const unrelated of [
    { ...second, entry_id: 12 },
    { ...second, writing: '别' },
    { ...second, pronunciations: [{ ...reading, id: 22 }] },
  ]) {
    expect(writtenFormShare({ ...page, rows: [first, unrelated] })).toBeNull();
  }

  active.meanings[0].readingUncertain = true;
  expect(writtenFormSense(page)).toBeUndefined();
  expect(writtenFormShare(page)).toBeNull();
});
