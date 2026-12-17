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
