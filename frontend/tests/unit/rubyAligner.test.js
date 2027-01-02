import { mount } from '@vue/test-utils';
import { expect, it } from 'vitest';
import { alignRuby, rubyCharacters } from '@/utils/rubyAligner';
import { schemeSpelling } from '@/utils/pronunciationAlignment';
import ReadingHeadword from '@/components/lexicon/ReadingHeadword.vue';
import ReadingStratumBadge from '@/components/lexicon/ReadingStratumBadge.vue';
import RubyWordBlock from '@/components/lexicon/RubyWordBlock.vue';
import EntryPhoneticGroup from '@/components/lexicon/EntryPhoneticGroup.vue';
import { groupEntryPhonetics } from '@/utils/entryPhoneticGrouper';

it('leaves punctuation and Latin runs on the baseline without consuming tones or register marks', () => {
  const writing = '𠮷\u{e0101}，A12□·甲！';
  expect(rubyCharacters(writing)).toEqual(['𠮷\u{e0101}', '□', '甲']);
  const { aligned, units } = alignRuby(writing, 'gūa-  niu˨˦  pah⁵', ['文', '', '白']);
  expect(aligned).toBe(true);
  expect(units.map(({ char, syllable, stratumMark }) => [char, syllable, stratumMark])).toEqual([
    ['𠮷\u{e0101}', 'gūa', '文'], ['，', '', ''], ['A12', '', ''], ['□', 'niu˨˦', ''],
    ['·', '', ''], ['甲', 'pah⁵', '白'], ['！', '', ''],
  ]);
  expect(units.filter(({ isPunct }) => isPunct).map(({ char }) => char)).toEqual(['，', '·', '！']);
});

it('shows a mismatched transcription once above the whole writing with its accessible marks', () => {
  const view = mount(RubyWordBlock, {
    props: { writing: '甲、乙', spelling: 'ka⁴', marks: ['白', '文'] },
  });
  expect(view.get('.headword__unaligned').text()).toBe('ka⁴');
  expect(view.findAll('.headword__syllable')).toHaveLength(1);
  expect(view.attributes('aria-label')).toBe('甲、乙 ka⁴ 甲白读 乙文读');
  expect(view.findAll('.reading-stratum').map((badge) => badge.text())).toEqual(['白', '文']);
  expect(view.find('[role="button"]').exists()).toBe(false);
  expect(view.find('.voice-icon').exists()).toBe(false);
  view.unmount();
});

it('uses exact register evidence for a hyphenated reading without changing the speech parser', () => {
  const variant = {
    status: 'reviewed',
    plan_romanization: 'ga2-na2',
    reading_register: {
      writing: '甲，禾',
      units: [{ character: '甲', stratum: 'literary' }, { character: '禾', stratum: 'colloquial' }],
    },
  };
  const view = mount(ReadingHeadword, {
    props: { entry: {}, writing: '甲，禾', variant },
  });
  expect(view.findAll('.headword__syllable').map((part) => part.text())).toEqual(['ga2', '', 'na2']);
  expect(view.findAll('.reading-stratum').map((badge) => badge.text())).toEqual(['文', '白']);
  expect(view.text()).not.toContain('本调待核');
  expect(schemeSpelling(variant.plan_romanization).complete).toBe(false);
  view.unmount();
});

it('does not turn a connected IPA transcription into a player label with a background', () => {
  const [group] = groupEntryPhonetics({
    id: 7,
    display_writing: '甲禾',
    pronunciation_variants: [{
      id: 4, plan_romanization: 'ga2 na2', ipa: 'ka21na13', ipa_context: 'connected',
    }],
  });
  const view = mount(EntryPhoneticGroup, {
    props: { group }, global: { stubs: { InlinePhonetic: true } },
  });
  const form = view.get('.phonetic-group__form');
  expect(form.get('.phonetic-group__ipa').text()).toBe('/ka21na13/');
  expect(form.getComponent({ name: 'InlinePhonetic' }).props('iconOnly')).toBe(true);
  expect(view.text().match(/ka21na13/g)).toHaveLength(1);
  view.unmount();
});

it.each(['loan', '训读'])('describes the %s label in full', (stratum) => {
  const view = mount(ReadingStratumBadge, { props: { stratum } });
  expect(view.get('.reading-stratum').attributes('title')).toBe('训读 · 借义读本音');
  view.unmount();
});

it.each([
  ['loan', '训', '训读 · 借义读本音'],
  ['借读', '借', '借读'],
  ['literary', '文', '文读'],
  ['colloquial', '白', '白读'],
])('shows only the short %s mark with full speech text', (stratum, text, description) => {
  const view = mount(ReadingStratumBadge, { props: { stratum } });
  expect(view.text()).toBe(text);
  expect(view.get('.reading-stratum').attributes('aria-label')).toBe(description);
  view.unmount();
});

it('marks sandhi only on an explicit, unambiguous two-syllable boundary', async () => {
  const view = mount(RubyWordBlock, { props: { writing: '甲乙', spelling: 'ka2li3' } });
  expect(view.findAll('.headword__syllable').map((node) => node.text())).toEqual(['ka2', 'li3']);
  expect(view.find('.headword__join').exists()).toBe(false);
  await view.setProps({ sandhi: true });
  expect(view.get('.headword__join').text()).toBe('⁀');
  expect(view.attributes('aria-label')).toContain('连读变调');
  await view.setProps({ writing: '甲、乙' });
  expect(view.find('.headword__join').exists()).toBe(false);
  await view.setProps({ writing: '甲乙丙', spelling: 'ka2li3pa5' });
  expect(view.find('.headword__join').exists()).toBe(false);
  view.unmount();
});

it('keeps the lexical reading and opens connected notation and tones on demand', async () => {
  const [group] = groupEntryPhonetics({
    id: 7,
    display_writing: '甲禾',
    pronunciation_variants: [{
      id: 4,
      plan_romanization: 'ga2 na2',
      ipa: 'ka21na13',
      ipa_context: 'connected',
      syllables: [{ char: '甲', surface_tone: '21' }, { char: '禾', surface_tone: '13' }],
    }],
  });
  const view = mount(EntryPhoneticGroup, {
    props: { group, deferPhonetics: true }, global: { stubs: { InlinePhonetic: true } },
  });
  const trigger = view.get('.phonetic-group__reading');
  expect(trigger.text()).toContain('ga2');
  expect(view.text()).not.toContain('ka21na13');
  expect(view.findComponent({ name: 'PitchContourTrack' }).exists()).toBe(false);
  await trigger.trigger('keydown.enter');
  expect(view.text()).toContain('/ka21na13/');
  expect(view.findComponent({ name: 'PitchContourTrack' }).exists()).toBe(true);
  await trigger.trigger('click');
  expect(view.text()).not.toContain('ka21na13');
  view.unmount();
});
