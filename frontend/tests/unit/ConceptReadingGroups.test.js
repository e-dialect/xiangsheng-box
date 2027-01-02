import { mount } from '@vue/test-utils';
import CompactReadings from '@/components/lexicon/CompactReadings.vue';
import WordPage from '@/pages/concepts/word.vue';
import {
  describe, expect, it, vi,
} from 'vitest';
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

it('opens a single attached character witness and returns to the gloss and its own link', async () => {
  const parent = place(3, '东岸');
  const child = place(4, '城', parent.qualified_code);
  const lexical = row(1, '告状', child, 'go4');
  const witness = { ...row(2, '', parent, 'go4'), reading_only: true };
  const literary = { ...row(3, '', parent, 'gor4'), reading_only: true };
  const rows = [lexical, witness, literary];
  rows.forEach((r, i) => {
    Object.assign(r, { writing: '告' });
    Object.assign(r.pronunciations[0], {
      ipa: i === 2 ? 'koɹ42' : 'ko42',
      ipa_context: 'citation',
      reading_type: ['general', 'colloquial', 'literary'][i],
    });
  });
  const page = mount(WordPage, {
    shallow: true,
    global: {
      stubs: {
        PageShell: { template: '<main><slot /></main>' },
        ReadingSeries: { template: '<div />', methods: { stopPlayback: vi.fn() } },
        BaseButton: {
          props: ['text'],
          template: '<span>{{ text }}<slot /></span>',
        },
      },
    },
  });
  try {
    await page.setData({
      rows, writing: '告', preferred: { entry: 11, reading: 21, sense: 1 },
    });
    expect(page.vm.activeFamily.members).toHaveLength(2);
    expect(page.vm.readingTabs).toHaveLength(2);
    const reference = page.get('.word-references span');
    expect(reference.text()).toContain('同音字证');
    await reference.trigger('click');
    expect(page.vm.active.readingOnly).toBe(true);
    expect(page.vm.primaryRecord.reading).toBe(22);
    expect(writtenFormShare(page.vm).path).toContain('reading=22');
    expect(page.vm.activeFamily.members).toHaveLength(2);
    expect(page.find('.word-references').exists()).toBe(false);
    const back = page.get('.word-directory__sense');
    expect(back.text()).toContain('告状');
    expect(page.vm.selectedMeanings).toHaveLength(0);
    await back.trigger('click');
    expect(page.vm.active.readingOnly).toBe(false);
    expect(page.vm.active.meanings[0].text).toBe('告状');
    expect(writtenFormShare(page.vm).path).toContain('reading=21');
    expect(page.findAll('.word-references span')).toHaveLength(1);
    page.vm.preferred = { entry: 12, reading: 22, sense: 2 };
    await page.vm.$nextTick();
    expect(page.get('.word-directory__sense').text()).toContain('告状');
    await page.get('.word-directory__sense').trigger('click');
    expect(page.vm.primaryRecord.reading).toBe(21);
  } finally {
    page.unmount();
  }
});

it('opens the tapped entry before ranking other meanings by accent', () => {
  const sounds = project([
    row(1, '垂直', east, 'da2', 301),
    row(2, '刚才', west, 'da2', 302),
  ]);
  const context = {
    preferred: { entry: 12 },
    sounds,
    families: readingFamilies(sounds, east),
    readingAccent: east,
  };
  expect(WordPage.computed.active.call(context).originals[0].id).toBe('12');
  context.preferred.entry = 99;
  expect(WordPage.computed.active.call(context).originals[0].id).toBe('11');
});
