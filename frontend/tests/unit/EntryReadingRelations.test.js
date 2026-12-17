import { mount } from '@vue/test-utils';
import { describe, expect, it } from 'vitest';
import PronunciationForms from '@/components/PronunciationForms.vue';
import SenseConcepts from '@/components/SenseConcepts.vue';
import { pronunciationSummary } from '@/utils/pronunciationAlignment';

const reading = (variant, writing = '') => mount(PronunciationForms, {
  props: { variant, writing },
});
const disclosure = '.pronunciation-forms__reading[role="button"]';
const texts = (wrapper, selector) => wrapper.findAll(selector).map((row) => row.text());

describe('entry pronunciation forms', () => {
  it('shows a reading register immediately and its evidence only on request', async () => {
    const wrapper = reading({
      reading_type: 'colloquial', reading_type_evidence: '县志字表明确标白',
    }, '甲');
    expect(wrapper.get('.reading-stratum').text()).toBe('白');
    expect(wrapper.text()).not.toContain('县志');
    await wrapper.find(disclosure).trigger('click');
    expect(wrapper.text()).toContain('县志字表明确标白');
    await wrapper.setProps({ variant: { reading_type: 'both' } });
    expect(wrapper.get('.reading-stratum').text()).toBe('文白');
    expect(wrapper.text()).not.toContain('县志');
  });

  it('keeps citations for the chosen scheme behind the reading evidence button', async () => {
    const wrapper = reading({
      plan_version: 'v1',
      plan_romanization: 'ga2 na2',
      plan_note: '据两种资料核对。',
      base_romanization: 'original form',
      ipa: 'ka21na13',
      ipa_context: 'connected',
    }, '甲禾');
    expect(wrapper.text()).toContain('实际连读');
    expect(wrapper.text()).not.toContain('据两种资料');
    expect(wrapper.text()).not.toContain('original form');
    await wrapper.get(disclosure).trigger('click');
    expect(wrapper.text()).toContain('据两种资料核对');
    expect(wrapper.text()).toContain('original form');
  });

  it('preserves distinct forms and original IPA without deriving missing IPA dimensions', () => {
    const wrapper = reading({ base_romanization: 'base', surface_romanization: 'surface', ipa: 'ipa' });
    expect(wrapper.text().replace(/\s/g, '')).toContain('本调（单读）base');
    expect(wrapper.text().replace(/\s/g, '')).toContain('连读（已标注）surface');
    expect(wrapper.text().replace(/\s/g, '')).toContain('→');
    expect(wrapper.text().replace(/\s/g, '')).toContain('IPA（原记录）ipa');
  });
  it('collapses identical forms without a self-transition', () => {
    const wrapper = reading({ base_romanization: ' same ', surface_romanization: 'same' });
    expect(wrapper.findAll('.pronunciation-forms__value')).toHaveLength(1);
    expect(wrapper.text()).not.toContain('→');
  });
  it.each([
    { base_romanization: 'base' }, { surface_romanization: 'surface' }, { ipa: 'ipa' },
  ])('does not invent the missing form: %j', (variant) => {
    const wrapper = reading(variant);
    expect(wrapper.findAll('.pronunciation-forms__value')).toHaveLength(1);
    expect(wrapper.text()).not.toContain('→');
  });
  it('shows missing data without rendering objects', () => {
    expect(reading({ ipa: {}, base_romanization: ' ' }).text()).toBe('读音标注待补充');
  });
  it('preserves reading type and escapes evidence notes', async () => {
    const wrapper = reading({ reading_type: 'literary', usage_note: '<b>sourcenote</b>' }, '甲');
    expect(wrapper.get('.reading-stratum').text()).toBe('文');
    expect(wrapper.text()).not.toContain('sourcenote');
    await wrapper.get(disclosure).trigger('keydown.space');
    expect(wrapper.text().replace(/\s/g, '')).toContain('<b>sourcenote</b>');
    expect(wrapper.find('b').exists()).toBe(false);
  });

  it('aligns both documentary systems for 甲禾 without interpreting differences across them', () => {
    const wrapper = reading({
      plan_version: 'pxm-plan-test',
      plan_romanization: 'ga2 na2',
      base_romanization: 'ga2na2',
      ipa: 'ka21na13',
      ipa_context: 'connected',
    }, '甲禾');
    expect(texts(wrapper, '.pronunciation-alignment__han')).toEqual(['甲', '禾']);
    expect(texts(wrapper, '.pronunciation-alignment__reading')).toEqual([
      'ga2', 'ka21', 'na2', 'na13',
    ]);
    const firstCharacter = wrapper.findAll('.pronunciation-alignment__column')[1];
    expect([...firstCharacter.element.children].map((node) => (
      node.classList.contains('pronunciation-alignment__han')
        ? 'character' : 'reading'
    ))).toEqual(['reading', 'character', 'reading']);
    expect(firstCharacter.findAll('.pronunciation-alignment__reading').map((node) => node.text()))
      .toEqual(['ga2', 'ka21']);
    expect(wrapper.text()).toContain('本调拼音');
    expect(wrapper.text()).toContain('实际连读（IPA）');
    expect(wrapper.find('.pronunciation-alignment__change').exists()).toBe(false);
  });

  it.each([
    [['literary', 'literary'], ['文', '文']],
    [['colloquial', 'literary'], ['白', '文']],
  ])('puts each selected register directly under its own character', (strata, marks) => {
    const writing = '甲乙';
    const units = [...writing].map((character, index) => ({ character, stratum: strata[index] }));
    const wrapper = reading({
      plan_romanization: 'a1 e2', register_annotation: { writing, units },
    }, writing);
    const columns = wrapper.findAll('.pronunciation-alignment__column').slice(1);
    expect(columns.map((column) => [...column.element.children].map((child) => (
      child.textContent.trim()
    )))).toEqual([['a1', '甲', marks[0]], ['e2', '乙', marks[1]]]);
  });

  it('gives legacy surface-only forms a documentary label without assuming sandhi', () => {
    const wrapper = reading({
      surface_romanization: 'ɑk1ɡônɡ533', ipa: 'Ǿaʔ2kɒŋ533',
    }, '阿公');
    expect(texts(wrapper, '.pronunciation-alignment__han')).toEqual(['阿', '公']);
    expect(wrapper.text()).toContain('原记拼音');
    expect(wrapper.text()).toContain('原记 IPA');
    expect(wrapper.text()).not.toContain('连读');
  });

  it('prefers verified plan romanization and preserves original dictionary notation behind a disclosure', async () => {
    const wrapper = reading({
      plan_romanization: 'ga2na2',
      plan_note: '方案拼音按原书音值核对。',
      surface_romanization: 'ɡuɑi21niɑo13',
      ipa: 'ka21na13',
    }, '甲禾');
    expect(texts(wrapper, '.pronunciation-alignment__reading')).toEqual([
      'ga2', 'ka21', 'na2', 'na13',
    ]);
    expect(wrapper.text()).toContain('本调拼音');
    expect(wrapper.text()).not.toContain('方案拼音按原书音值核对。');
    expect(wrapper.text()).not.toContain('ɡuɑi21niɑo13');
    await wrapper.get(disclosure).trigger('click');
    expect(wrapper.get('.pronunciation-forms__source-text').text()).toContain('ɡuɑi21niɑo13');
    expect(wrapper.get('.pronunciation-forms__source-text').text()).toContain('方案拼音按原书音值核对。');
    expect(wrapper.get('.pronunciation-forms__source-text').text()).not.toContain('连读');
  });

  it('keeps a source citation base visible on demand when a plan and connected IPA are available', async () => {
    const wrapper = reading({
      plan_romanization: 'ah6gorng1',
      base_romanization: 'ah6gorng1',
      ipa: 'ak1kɒŋ533',
      ipa_context: 'connected',
    }, '阿公');
    expect(wrapper.text()).toContain('本调拼音');
    expect(wrapper.text()).toContain('实际连读（IPA）');
    expect(wrapper.find('.pronunciation-alignment__change').exists()).toBe(false);
    await wrapper.get(disclosure).trigger('click');
    expect(wrapper.get('.pronunciation-forms__source-text').text()).toContain('原书拼音（逐字本调）');
  });

  it('shows neither a scheme claim nor a conversion note without a plan', () => {
    const wrapper = reading({
      plan_note: '方案转换说明',
      romanization: 'ga2na2',
    }, '甲禾');
    expect(wrapper.text()).toContain('原记拼音');
    expect(wrapper.text()).not.toContain('方案');
    expect(wrapper.find(disclosure).exists()).toBe(false);
  });

  it('never promotes unverified source numerals to the local reading scheme', () => {
    const raw = { base_romanization: 'ga2na2', surface_romanization: 'ga21na13' };
    expect(pronunciationSummary('甲禾', raw, true)).toBe('本调待核');
    expect(pronunciationSummary('字', { plan_romanization: 'jü2' }, true)).toBe('本调待核');
  });

  it('keeps verified phrase alternatives and white/literary notes out of the alignment grid', () => {
    const variant = { plan_format: 'phrase', plan_version: 'phrase-v1' };
    ['dy3 ho3 / dyh3 ho3', 'soh7 （白） / ih6 （文）', 'gua3 zing1 (h)o3']
      .forEach((plan) => {
        const wrapper = reading({ ...variant, plan_romanization: plan }, '汝好');
        expect(wrapper.text()).toContain(plan);
        expect(wrapper.find('.pronunciation-alignment').exists()).toBe(false);
      });
    expect(pronunciationSummary('甲禾', { ...variant, plan_romanization: 'ga21 na13' }, true)).toBe('本调待核');
  });

  it('clears plan pinyin when its syllable count cannot cover the known characters', () => {
    const wrapper = reading({
      plan_romanization: 'ma4',
      plan_version: 'example-test-version',
      ipa: 'ka21na13',
      ipa_context: 'connected',
    }, '甲禾');
    expect(wrapper.text()).not.toContain('ma4');
    expect(texts(wrapper, '.pronunciation-alignment__reading')).toEqual(['ka21', 'na13']);
    expect(wrapper.text()).toContain('本调待核');
  });

  it('aligns attested spelling beside undetermined tones and keeps the exact source note', async () => {
    const wrapper = reading({
      plan_romanization: 'guaⁿ2 □',
      plan_version: 'example-test-version',
      plan_note: '第2字本调待核',
      surface_romanization: 'ka21na13',
      ipa: 'ka21na13',
      ipa_context: 'connected',
    }, '甲禾');
    expect(texts(wrapper, '.pronunciation-alignment__reading')).toEqual(['guaⁿ2', 'ka21', '□', 'na13']);
    expect(wrapper.text()).toContain('本调待核');
    expect(wrapper.text()).not.toContain('第2字本调待核');
    expect(wrapper.find('.pronunciation-forms__source-text').exists()).toBe(false);
    await wrapper.get(disclosure).trigger('click');
    expect(wrapper.get('.pronunciation-forms__source-text').text()).toContain('ka21na13');
    expect(wrapper.get('.pronunciation-forms__source-text').text()).toContain('第2字本调待核');
  });

  it('keeps a versioned record with missing pinyin on IPA and folds raw forms and notes', async () => {
    const wrapper = reading({
      plan_version: 'example-test-version',
      surface_romanization: 'ga21 na13',
      pinyin: 'ga21 na13',
      usage_note: '也念 ga13 na21',
      ipa: 'ka21na13',
      ipa_context: 'connected',
    }, '甲禾');
    expect(texts(wrapper, '.pronunciation-alignment__reading')).toEqual(['ka21', 'na13']);
    expect(wrapper.text()).toContain('本调待核');
    expect(wrapper.text()).not.toContain('ga21');
    expect(wrapper.text()).not.toContain('也念');
    await wrapper.get(disclosure).trigger('click');
    expect(wrapper.get('.pronunciation-forms__source-text').text()).toContain('ga21 na13');
    expect(wrapper.get('.pronunciation-forms__source-text').text()).toContain('也念 ga13 na21');
  });

  it('keeps contour numbers out of recording-card pinyin', () => {
    const variant = {
      plan_version: 'example-test-version',
      surface_romanization: 'ga21 na13',
      ipa: 'ka21na13',
      ipa_context: 'connected',
    };
    expect(pronunciationSummary('甲禾', variant, true)).toBe('实际连读（IPA） ka21na13 · 本调待核');
    expect(pronunciationSummary('甲禾', { ...variant, plan_romanization: 'ga2 na2' }, true)).toBe('ga2 na2');
  });

  it('highlights only changed portions in paired romanizations', () => {
    const wrapper = reading({
      base_romanization: 'ah6gorng1', surface_romanization: 'a6gorng2',
    }, '阿公');
    expect(texts(wrapper, '.pronunciation-alignment__change')).toEqual(['h', '1', '2']);
    expect(texts(wrapper, '.pronunciation-alignment__reading')).toEqual(['ah6', 'a6', 'gorng1', 'gorng2']);
  });

  it('keeps a supplementary character and its variation selector in a single reading column', () => {
    const variation = '𡚦\u{E0100}';
    const wrapper = reading({
      ipa: 'a˨˩na˥', ipa_context: 'citation', reading_type: 'colloquial',
    }, `${variation}娘`);
    expect(texts(wrapper, '.pronunciation-alignment__han')).toEqual([variation, '娘']);
    expect(texts(wrapper, '.pronunciation-alignment__reading')).toEqual(['a˨˩', 'na˥']);
    expect(wrapper.text()).toContain('本调（IPA）');
    expect(texts(wrapper, '.reading-stratum')).toEqual(['白', '白']);
  });

  it('allows explicit neutral tone and space boundaries without guessing unmarked continuous IPA', () => {
    const wrapper = reading({
      base_romanization: 'a0 nia', ipa: 'aina', ipa_context: 'connected',
    }, '甲禾');
    expect(texts(wrapper, '.pronunciation-alignment__reading')).toEqual(['a0', 'nia']);
    expect(texts(wrapper, '.pronunciation-forms__value')).toEqual(['aina']);
    expect(wrapper.text()).toContain('实际连读（IPA）');
  });

  it.each([
    ['甲禾', 'a53'],
    ['月□', 'a53na21'],
    ['甲禾', 'a53/na21'],
    ['甲禾', 'k uai21'],
    ['甲禾', '̃53na21'],
  ])('keeps ambiguous or contracted data in its recorded form (%s, %s)', (writing, ipa) => {
    const wrapper = reading({ ipa, ipa_context: 'connected' }, writing);
    expect(wrapper.find('.pronunciation-alignment').exists()).toBe(false);
    expect(wrapper.get('.pronunciation-forms__value').text()).toBe(ipa);
  });
});

describe('sense concept relations', () => {
  it('distinguishes all four relations and retains notes', () => {
    const wrapper = mount(SenseConcepts, {
      props: {
        concepts: [
          { label: '甲', relation_type: 'exact' }, { label: '乙', relation_type: 'broader' },
          { label: '丙', relation_type: 'narrower' }, { label: '丁', relation_type: 'related', note: '说明' },
        ],
      },
    });
    ['对应概念：甲', '较宽关联：乙', '较窄关联：丙', '相关概念：丁', '说明'].forEach((text) => {
      expect(wrapper.text().replace(/\s/g, '')).toContain(text);
    });
  });
  it('does not silently upgrade unknown relations to exact', () => {
    const wrapper = mount(SenseConcepts, { props: { concepts: [{ code: 'code', relation_type: 'new' }] } });
    expect(wrapper.text().replace(/\s/g, '')).toContain('关联关系待核实：code');
  });
  it('keeps sense labels separate when the sense changes', async () => {
    const wrapper = mount(SenseConcepts, { props: { concepts: [{ label: '亲属', relation_type: 'related' }] } });
    await wrapper.setProps({ concepts: [{ label: '器官', relation_type: 'related' }] });
    expect(wrapper.text()).not.toContain('亲属');
    expect(wrapper.text().replace(/\s/g, '')).toContain('器官');
  });
  it('gracefully shows unannotated senses and rejects invalid labels', () => {
    const wrapper = mount(SenseConcepts, { props: { concepts: [null, {}, { label: {} }] } });
    expect(wrapper.text().replace(/\s/g, '')).toBe('');
  });
});
