import { mount } from '@vue/test-utils';
import CompactReadings from '@/components/lexicon/CompactReadings.vue';
import WordPage from '@/pages/concepts/word.vue';
import { describe, expect, it } from 'vitest';
import { chooseSound, wordReadings } from '@/components/lexicon/wordPresentation';
import { linkedFamily, readingFamilies, pinSource } from '@/utils/readingFamilies';
import {
  PANEL_PATHS, presentDetail, registerPaneFrame, removePaneFrame, resizeLayout,
} from '@/services/layoutState';
import NativeReadingPane from '@/components/layout/NativeReadingPane.vue';
import { writtenFormShare } from '@/services/contentShare';
import { meaningTab } from '@/components/lexicon/readingTab';

const place = (id, name, root = '示例') => ({ id, name, qualified_code: `${root}.${name}` });
const east = place(1, '东岸');
const west = place(2, '西岸');
const exact = (id) => ({ id, relation_type: 'exact' });
const row = (id, gloss, region, plan, concept) => ({
  id,
  entry_id: id + 10,
  writing: '例',
  region,
  gloss,
  concepts: concept ? [exact(concept)] : [],
  pronunciations: [{
    id: id + 20, region, status: 'reviewed', plan_romanization: plan, plan_version: 'test',
  }],
});
function project(rows, local = east) {
  return wordReadings(rows, {}, local, { bySense: true });
}

describe('compare regional readings inside a meaning', () => {
  it('keeps a second source at the same place, another reading and the alternate name', () => {
    const primary = row(1, '端菜。又称捧盘。', east, 'aa1', 101);
    const second = row(2, '上菜。', east, 'aa1', 101);
    const third = row(3, '端菜。', west, 'bb2', 101);
    const fourth = row(4, '上菜。', east, 'cc3', 101);
    const sounds = project([primary, second, third, fourth], west);
    const groups = readingFamilies(sounds, west);
    expect(groups).toHaveLength(1);
    const [group] = groups;
    expect(group.lead.variant.id).toBe(23);
    expect(group.members).toHaveLength(3);
    expect(group.members.flatMap((m) => m.originals.map((r) => r.id)).sort())
      .toEqual(['11', '12', '13', '14']);
    expect(group.members.flatMap((m) => m.meanings.map((s) => s.text))).toContain(primary.gloss);
    expect(linkedFamily(groups, 22)).toBe(group);
    expect(pinSource(groups, (sound) => sound.variant.id === 24)[0].lead.variant.id).toBe(24);
    expect(meaningTab(group, west).region).toBe('端菜');
  });

  it('does not infer identity from a spelling, an indirect relation, an ambiguous link or a foreign root', () => {
    const base = row(1, '步行', east, 'aa1', 101);
    const rows = [
      base, row(2, '商号', east, 'aa1', 102), row(3, '次序', east, 'aa1'),
      { ...row(4, '仅近义', west, 'aa1'), concepts: [{ id: 101, relation_type: 'related' }] },
      { ...row(5, '未定', west, 'aa1'), concepts: [exact(101), exact(102)] },
      row(6, '异语', place(3, '南岸', '另一语言'), 'aa1', 101),
      { ...row(7, '异形', west, 'aa1', 101), writing: '另' },
    ];
    expect(readingFamilies(project(rows), east)).toHaveLength(rows.length);
    const sameVariant = project([base, {
      ...base, id: 8, concepts: [exact(102)], gloss: '商号',
    }]);
    expect(sameVariant).toHaveLength(2);
    expect(chooseSound(sameVariant, { sense: 8, reading: 21 }).meanings[0].text).toBe('商号');
  });
});

it('shares the selected source sense even when two meanings use the same entry and sound', () => {
  const first = row(1, '步行', east, 'aa1', 101);
  const rows = [first, {
    ...first, id: 2, gloss: '商号', concepts: [exact(102)],
  }];
  const sounds = project(rows);
  const active = chooseSound(sounds, { sense: 2, reading: 21 });
  const page = {
    writing: first.writing,
    rows,
    preferred: { sense: 1 },
    active,
    primaryRecord: active.originals[0],
  };
  const link = writtenFormShare(page);
  const query = new URLSearchParams(link.query);
  expect(query.get('sense')).toBe('2');
  expect(query.get('reading')).toBe('21');
  expect(link.path).toContain('sense=2');
  expect(link.title).toContain('商号');
  expect(chooseSound(sounds, { sense: Number(query.get('sense')), reading: 21 })).toBe(active);
  const missing = writtenFormShare({ ...page, rows: [first] });
  expect(missing?.path || '').not.toContain('sense=');
});

it('updates the sense in a folded pane and rebuilds a share for the same meaning', () => {
  const first = row(1, '步行', east, 'aa1', 101);
  const forms = [first, {
    ...first, id: 2, gloss: '商号', concepts: [exact(102)],
  }];
  const sounds = project(forms);
  resizeLayout(712);
  const frame = registerPaneFrame('search');
  frame.currentUrl = '';
  try {
    presentDetail(PANEL_PATHS.word, {
      writing: '例', entry: 11, reading: 21, sense: 1,
    });
    const pane = { target: frame.detailTarget, forms, sounds };
    NativeReadingPane.methods.chooseReading.call(pane, sounds[1], false);
    expect(pane.target.params.sense).toBe('2');
    expect(NativeReadingPane.methods.publicCard.call(pane).path).toContain('sense=2');
    NativeReadingPane.methods.chooseReading.call(pane, sounds[0], true);
    expect(pane.target.params.sense).toBe('1');
    expect(pane.target.params.family_reading).toBe('21');
    expect(pane.target.params.reading).toBeUndefined();
  } finally {
    removePaneFrame(frame);
    resizeLayout(390);
  }
});

it('retains a source-only sense from another reader payload despite a local lead', () => {
  const [local] = project([row(1, '步行', east, 'aa1', 101)]);
  const selected = {
    ...local,
    key: 'selected',
    senseIds: undefined,
    meanings: [{ sourceSenseIds: [305] }],
  };
  const context = {
    preferred: { entry: 11, sense: 305 },
    sounds: [local, selected],
    readingAccent: east,
    families: readingFamilies([local], east),
  };
  expect(WordPage.computed.active.call(context)).toBe(selected);
  selected.meanings[0].readingUncertain = true;
  expect(WordPage.computed.active.call(context)).toBe(local);
});

it('keeps a sense-only selection in the folded pane after the route updates', async () => {
  const first = { ...row(1, '步行', east, '', 101), pronunciations: [] };
  const sounds = project([first, {
    ...first, id: 2, gloss: '商号', concepts: [exact(102)],
  }]);
  const wrapper = mount(CompactReadings, {
    props: { sounds, tabbed: true, sense: '2' },
    global: { stubs: { EntryPhoneticGroup: true } },
  });
  expect(wrapper.vm.activeGroup.lead.senseIds).toEqual([2]);
  await wrapper.setProps({ sense: '1' });
  expect(wrapper.vm.activeGroup.lead.senseIds).toEqual([1]);
  await wrapper.findAll('[role=tab]')[1].trigger('click');
  await wrapper.setProps({ sense: '2' });
  expect(wrapper.vm.activeGroup.lead.senseIds).toEqual([2]);
  wrapper.unmount();
});
