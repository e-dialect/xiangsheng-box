import { mount } from '@vue/test-utils';
import { describe, expect, it } from 'vitest';
import ReadingIndex from '@/pages/search/components/ReadingIndex.vue';
import { correctedSpelling, wordReadings } from '@/components/lexicon/wordPresentation';

describe('character reading index', () => {
  it('collapses duplicate sources, keeps the selection visible and opens a specific reading', async () => {
    const results = Array.from({ length: 28 }, (_, index) => {
      const region = { id: (index % 12) + 1, name: `示例点${index % 12}` };
      return {
        id: index + 1,
        entry_id: index + 100,
        region,
        writing: '行',
        gloss: '～业',
        reading_only: true,
        pronunciations: [{
          id: index + 200,
          region,
          base_romanization: 'hang2',
          status: 'reviewed',
          reading_type: 'literary',
        }],
      };
    });
    const sounds = wordReadings(results, {}, null);
    expect(sounds).toHaveLength(12);
    const wrapper = mount(ReadingIndex, { props: { sounds, activeKey: sounds[9].key } });
    expect(wrapper.findAll('.reading-index__row')).toHaveLength(4);
    expect(wrapper.get('.reading-index__row--selected').text()).toContain(sounds[9].region);
    expect(wrapper.text()).toContain('行业');
    await wrapper.get('.reading-index__more').trigger('keydown', { key: ' ' });
    expect(wrapper.findAll('.reading-index__row')).toHaveLength(12);
    await wrapper.findAll('.reading-index__row')[5].trigger('tap');
    expect(wrapper.emitted('choose')[0][0]).toEqual(sounds[5]);
    wrapper.unmount();
  });

  it('keeps the active meaning as the tap and keyboard target of a shared reading row', async () => {
    const dialect = { id: 7, name: '东城', qualified_code: '示例.东城' };
    const sounds = ['向前', '次序'].map((text, index) => ({
      key: String(index),
      writing: '例',
      reading: 'li2',
      dialect,
      region: dialect.name,
      meanings: [{ text, sourceSenseIds: [index + 1] }],
      originals: [{ id: String(index + 11), reading: index + 21 }],
      variant: {
        id: index + 21,
        status: 'reviewed',
        plan_romanization: 'li2',
        ipa_context: 'citation',
        ipa: 'li13',
      },
    }));
    const wrapper = mount(ReadingIndex, { props: { sounds, activeKey: sounds[1].key } });
    try {
      expect(wrapper.findAll('.reading-index__row')).toHaveLength(1);
      expect(wrapper.get('.reading-index__hint').text()).toBe('向前、次序');
      const row = wrapper.get('.reading-index__row--selected');
      expect(row.attributes('aria-pressed')).toBe('true');
      await row.trigger('tap');
      await row.trigger('keydown', { key: 'Enter' });
      await row.trigger('keydown', { key: ' ' });
      expect(wrapper.emitted('choose')).toHaveLength(3);
      wrapper.emitted('choose').forEach(([sound]) => {
        expect(sound.key).toBe('1');
        expect(sound.originals[0]).toEqual(sounds[1].originals[0]);
        expect(sound.meanings[0].sourceSenseIds).toEqual([2]);
      });

      await wrapper.setProps({ activeKey: '' });
      const unselected = wrapper.get('.reading-index__row');
      expect(unselected.attributes('aria-pressed')).toBe('false');
      await unselected.trigger('tap');
      expect(wrapper.emitted('choose')[3][0].key).toBe('0');
      expect(wrapper.emitted('choose')[3][0].originals[0]).toEqual(sounds[0].originals[0]);
    } finally {
      wrapper.unmount();
    }
  });

  it('shows distinct readings first without dropping repeated regional witnesses', async () => {
    const sounds = ['pa2', 'pa2', 'pa2', 'pa2', 'ka2'].map((reading, i) => {
      const dialect = { id: i + 1, name: `点${i}`, qualified_code: `示例.点${i}` };
      return {
        key: String(i),
        writing: '例',
        reading,
        dialect,
        region: dialect.name,
        meanings: [{ text: `分义${i}` }],
        variant: {
          id: i + 10,
          status: 'reviewed',
          plan_romanization: reading,
          ipa_context: 'citation',
          ipa: i === 4 ? 'ka13' : 'pa13',
        },
      };
    });
    const wrapper = mount(ReadingIndex, { props: { sounds } });
    const labels = () => wrapper.findAll('.reading-index__phonetic').map((node) => node.text());
    expect(labels()).toEqual(['pa2', 'ka2', 'pa2', 'pa2']);
    await wrapper.get('.reading-index__more').trigger('tap');
    expect(labels()).toEqual(['pa2', 'ka2', 'pa2', 'pa2', 'pa2']);
    await wrapper.findAll('.reading-index__row')[4].trigger('tap');
    expect(wrapper.emitted('choose')[0][0].key).toBe('3');
    wrapper.unmount();
  });

  it('prefers a checked spelling and short gloss without losing the original passage', () => {
    const region = { id: 7, name: '示例点' };
    const rows = ['①出行：～路。|②行走。', '走。'].map((gloss, i) => ({
      id: i + 1,
      entry_id: i + 3,
      writing: '行',
      region,
      gloss,
      pronunciations: [{
        id: i + 5,
        region,
        ipa: 'kia13',
        ipa_context: 'citation',
        status: i ? 'reviewed' : 'draft',
        plan_version: 'pxm-plan-1',
        plan_romanization: i ? 'gia2' : 'kia13',
      }],
    }));
    const sounds = wordReadings(rows, {}, null);
    expect(sounds).toHaveLength(1);
    expect(sounds[0].variant.id).toBe(6);
    expect(sounds[0].meanings.map((item) => item.supplementary)).toEqual([false, true]);
    const wrapper = mount(ReadingIndex, { props: { sounds } });
    expect(wrapper.get('.reading-index__phonetic').text()).toBe('gia2');
    expect(wrapper.get('.reading-index__hint').text()).toBe('走');
    expect(wrapper.get('.reading-index__ipa').text()).toBe('/kia13/');
    wrapper.unmount();
  });

  it.each([
    [{}, {}, true],
    [{ inferred: true }, {}, false],
    [{ status: 'draft' }, {}, false],
    [{ plan_note: '跨书异注' }, {}, false],
    [{ plan_note: '推导' }, {}, false],
    [{}, { disputed: true }, false],
    [{}, { questionable: true }, false],
  ])('limits plan IPA to substantiated readings (%j, %j)', (patch, flags, visible) => {
    const variant = {
      status: 'reviewed',
      plan_version: 'v1',
      plan_romanization: 'pa2',
      ipa_context: 'connected',
      ipa: 'pɑ²˥',
      ...patch,
    };
    const wrapper = mount(ReadingIndex, {
      props: {
        sounds: [{
          key: 'a', reading: 'pa2', region: '示例点', variant, ...flags,
        }],
      },
    });
    expect(wrapper.text().includes('连读 /pɑ²˥/')).toBe(visible);
    wrapper.unmount();
  });

  it('uses the same reviewed record for a mixed register and its sound', () => {
    const region = { id: 3, name: '示例点' };
    const register = {
      writing: '开学',
      units: [{ character: '开', stratum: 'colloquial' }, { character: '学', stratum: 'literary' }],
    };
    const rows = [null, register].map((annotation, i) => ({
      id: i + 30,
      entry_id: i + 10,
      region,
      writing: '开学',
      gloss: '示例',
      pronunciations: [{
        id: i + 40,
        region,
        status: 'reviewed',
        plan_version: 'pxm-plan-1',
        plan_romanization: 'kui1 ah7',
        register_annotation: annotation,
      }],
    }));
    const sounds = wordReadings(rows, {}, null);
    expect(sounds).toHaveLength(1);
    expect(sounds[0].variant.id).toBe(41);
    expect(sounds[0].entry.id).toBe('11');
    expect(sounds[0].variant.register_annotation).toEqual(register);
    expect(sounds[0].originals).toHaveLength(2);
  });

  it('distinguishes a change of traditional form from the current headword', () => {
    expect(correctedSpelling({ corrected: true, initial_form: '菴', corrected_form: '庵' }))
      .toBe('初校「菴」 → 正字「庵」');
  });

  it('shows only the published sound and uncertainty, never the proposed reading', () => {
    const variant = {
      status: 'reviewed', plan_version: 'pxm-plan-1', plan_romanization: 'hang2', reading_type: 'colloquial',
    };
    const revision = {
      corrected_form: '甲', corrected: true, questionable: true, labels: ['鼻尾待核'], inferred: 'hong3',
    };
    const sound = {
      key: 'a',
      variant,
      region: '示例点',
      reading: 'hang2',
      meanings: [{ revision, examples: [{ text: '行业' }] }],
    };
    const wrapper = mount(ReadingIndex, { props: { sounds: [sound] } });
    const text = wrapper.text();
    expect(wrapper.get('[aria-label="白读"]').text()).toBe('白');
    ['示例点', 'hang2', '鼻尾待核', '行业', '校作「甲」'].forEach((label) => {
      expect(text).toContain(label);
    });
    expect(text).not.toContain('hong3');
    wrapper.unmount();
  });
});
