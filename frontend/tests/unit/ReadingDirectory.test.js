import { mount } from '@vue/test-utils';
import ReadingTabs from '@/components/lexicon/ReadingTabs.vue';
import { expect, it } from 'vitest';
import readingDirectory from '@/utils/readingDirectory';
import { pinSource } from '@/utils/readingFamilies';

function book(key, text, point = '甲.东.城', options = {}) {
  const lead = {
    key,
    dialect: { qualified_code: point },
    writing: '例',
    meanings: [{ text, sourceSenseIds: [key] }],
    readingOnly: !text,
    variant: {
      id: key,
      plan_romanization: 'li2',
      ipa: 'li13',
      ipa_context: 'citation',
      reading_type: 'colloquial',
      status: 'reviewed',
      ...options,
    },
  };
  return {
    key, root: '甲', lead, members: [lead], selection: { source: lead },
  };
}

it('indexes the pronunciation once while preserving separate meanings, audio and source links', () => {
  const older = book(1, '向前。', undefined, { status: 'draft' });
  const first = book(2, '向前');
  const other = book(3, '次序');
  other.lead.recordings = [{ id: 9 }];
  const reading = book(4, '', '甲.东');
  const groups = readingDirectory([older, first, other, reading]);
  expect(groups).toHaveLength(1);
  const [group] = groups;
  expect(group.primary).toBe(first);
  expect(group.meanings.map((m) => m.label)).toEqual(['向前', '次序']);
  expect(group.meanings[0].alternatives).toEqual([older]);
  expect(group.references).toEqual([reading]);
  expect(first.members).toEqual([first.lead]);
  expect(first.lead.recordings).toBeUndefined();
  expect(older.lead.variant.status).toBe('draft');
  expect(group.keys).toEqual(new Set([1, 2, 3, 4]));
});

it('keeps competing senses and ambiguous parent readings independently reachable', () => {
  const groups = readingDirectory([
    book(1, '同行'), book(2, '同行'), book(3, '同行', undefined, { status: 'draft' }),
    book(4, '', '甲.东'), book(5, '从事', '甲.东.港'),
  ]);
  expect(groups).toHaveLength(3);
  expect(groups[0].meanings).toHaveLength(3);
  expect(groups[0].references).toEqual([]);
});

it('does not infer equivalence across language, register, context, uncertainty or tone', () => {
  const groups = readingDirectory([
    book(1, '例'), book(2, '例', '甲.西'), book(3, '例', undefined, { ipa: 'li44' }),
    book(4, '例', undefined, { reading_type: 'literary' }),
    book(5, '例', undefined, { ipa_context: 'connected' }),
    book(6, '例', undefined, { status: 'disputed' }),
    book(7, '例', undefined, { plan_note: '待核' }),
    { ...book(8, '例'), root: '乙' }, book(9, '例', undefined, { ipa: '' }),
  ]);
  expect(groups).toHaveLength(9);
});

it('keeps a pinned regional source in its original directory without widening its atlas', () => {
  const first = book(1, '先');
  const second = book(2, '后');
  const local = book(3, '后', '甲.西').lead;
  second.members.push(local);
  const [group] = readingDirectory(pinSource([first, second], (row) => row === local));
  expect(group.keys.has(local.key)).toBe(true);
  expect(group.meanings[1].family.lead).toBe(local);
  expect(group.primary.members).toHaveLength(1);
});

it('selects an inactive reading even when its inferred badge is tapped', async () => {
  const rows = ['a', 'b'].map((key) => ({
    key, label: key, value: key, units: [{ text: key, inferred: true }],
  }));
  const tabs = mount(ReadingTabs, {
    props: {
      rows, activeKey: 'a', label: '选择', idPrefix: 'check',
    },
  });
  const badges = tabs.findAll('.reading-stratum--inferred');
  expect(badges[0].attributes('role')).toBe('button');
  expect(badges[1].attributes('role')).toBeUndefined();
  await badges[1].trigger('click');
  expect(tabs.emitted('choose')).toEqual([['b']]);
  await tabs.setProps({ activeKey: 'b' });
  const [before, after] = tabs.findAll('.reading-stratum--inferred');
  expect(before.attributes('role')).toBeUndefined();
  expect(after.attributes('role')).toBe('button');
  await before.trigger('click');
  expect(tabs.emitted('choose')).toEqual([['b'], ['a']]);
});

it('does not use a related meaning alone to label a member as a homophone', () => {
  const primary = book(1, '向前');
  const parent = book(2, '', '甲.东');
  const west = book(3, '向前', '甲.西').lead;
  primary.members.push(parent.lead, west);
  const directory = (source) => readingDirectory(pinSource([primary], (r) => r === source))[0];
  expect(directory(primary.lead).references.map((ref) => ref.lead)).toEqual([parent.lead]);
  expect(directory(west).references).toEqual([]);
  expect(directory(west).meanings[0].family.lead).toBe(west);

  [
    { ipa: 'li44' }, { ipa: '' }, { ipa_context: 'connected' },
    { reading_type: 'literary' }, { plan_note: '待核' }, { status: 'draft' },
  ].forEach((patch) => {
    const witness = book(4, '', '甲.东', patch).lead;
    const family = { ...primary, members: [primary.lead, witness] };
    expect(readingDirectory([family])[0].references).toEqual([]);
    const [pinned] = readingDirectory(pinSource([family], (r) => r === witness));
    expect(pinned.meanings).toEqual([]);
  });
});
