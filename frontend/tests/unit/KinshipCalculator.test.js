import { mount } from '@vue/test-utils';
import {
  describe, expect, it, vi,
} from 'vitest';
import KinshipCalculator from '@/components/localtools/KinshipCalculator.vue';
import kinshipFixture from '../fixtures/kinship';

function calculator(content = kinshipFixture(), initialConcept = '') {
  const wrapper = mount(KinshipCalculator, {
    props: { content, version: 'fixture', initialConcept },
  });
  const press = async (label) => {
    const button = wrapper.findAllComponents({ name: 'BaseButton' }).find((item) => (
      (item.props('ariaLabel') || item.props('text')) === label
    ));
    expect(button.props('disabled')).toBe(false);
    button.vm.$emit('click');
    await wrapper.vm.$nextTick();
  };
  const reverse = () => wrapper.findAll('.kinship-reverse__role')
    .map((row) => row.text().replace(/\s/g, ''));
  return { wrapper, press, reverse };
}

describe('kinship reciprocal terms', () => {
  it('shows conditional terms in the result and keeps the shared concept independent of sex', async () => {
    const { wrapper, press, reverse } = calculator();
    await press('父亲');
    expect(wrapper.get('.kinship-results').text()).toContain('爸爸');
    expect(reverse()).toEqual(['我是男性：儿子儿', '我是女性：女儿闺女']);
    expect(wrapper.vm.session.context.sex).toBe('unknown');
    await press('父亲');
    expect(reverse()).toEqual(['我是男性：孙子', '我是女性：孙女']);
    await press('撤销一步');
    expect(reverse()).toEqual(['我是男性：儿子儿', '我是女性：女儿闺女']);
    await press('女性');
    expect(reverse()).toEqual([]);
    await press('父亲');
    expect(reverse()).toEqual(['女儿闺女']);
    expect(wrapper.emitted('result-change').at(-1)).toEqual([{ code: 'kin-father', label: '父亲' }]);
    await press('清空关系');
    expect(reverse()).toEqual([]);
  });

  it('keeps a condition on a single known branch and omits ambiguous or unlisted roles', async () => {
    const data = kinshipFixture();
    const self = data.nodes.find(({ id }) => id === 'me');
    self.relations.zi = ['son', 'other-son'];
    data.nodes.push({ id: 'other-son', label: '次子' });
    const { press, reverse } = calculator(data);
    await press('父亲');
    expect(reverse()).toEqual(['我是女性：女儿闺女']);
    await press('男性');
    await press('父亲');
    expect(reverse()).toEqual([]);
    const missing = kinshipFixture();
    missing.nodes.find(({ id }) => id === 'me').relations = { fa: 'father' };
    expect(calculator(missing, 'kin-father').reverse()).toEqual([]);
  });

  it('does not reuse a previous answer for an unresolved choice or for oneself', async () => {
    const { wrapper, press, reverse } = calculator();
    await press('父亲');
    await press('儿子');
    expect(wrapper.vm.session.status).toBe('needsChoice');
    expect(reverse()).toEqual([]);
    await press('自己（我）');
    expect(reverse()).toEqual([]);
    await press('兄弟（另一位）');
    // The reverse path has more than one possible child of this father.
    expect(reverse()).toEqual(['我是女性：姐妹']);
    await press('自己（我）');
    expect(reverse()).toEqual([]);
  });

  it('uses the sex inferred by a chosen co-parent without changing the preference', async () => {
    const data = kinshipFixture();
    Object.assign(data.nodes.find(({ id }) => id === 'son').relations, {
      fa: 'husband', mu: 'wife',
    });
    data.nodes.push({ id: 'husband', label: '丈夫' }, { id: 'wife', label: '妻子' });
    const { wrapper, press, reverse } = calculator(data);
    await press('儿子');
    await press('父亲');
    await press('丈夫（另一位）');
    expect(wrapper.vm.session.context.sex).toBe('unknown');
    expect(reverse()).toEqual(['妻子']);
  });

  it('collapses identical roles and never treats a collective role as one speaker', () => {
    const data = kinshipFixture();
    const self = data.nodes.find(({ id }) => id === 'me');
    self.relations.zi = 'child';
    self.relations.nv = 'child';
    data.nodes.push({ id: 'child', label: '孩子' });
    expect(calculator(data, 'kin-father').reverse()).toEqual(['孩子']);
    data.nodes.find(({ id }) => id === 'child').kind = 'group';
    expect(calculator(data, 'kin-father').reverse()).toEqual([]);
  });

  it('stops both directions when changing steps and leaving a restored result', async () => {
    const { wrapper, press, reverse } = calculator(kinshipFixture(), 'kin-father');
    expect(reverse()).toHaveLength(2);
    const observeStops = () => [
      ...wrapper.vm.$refs.termReadings, ...wrapper.vm.$refs.reciprocalReadings,
    ].map((term) => vi.spyOn(term, 'stopPlayback'));
    const previous = observeStops();
    expect(previous).toHaveLength(3);
    await press('父亲');
    previous.forEach((stop) => expect(stop).toHaveBeenCalled());
    await press('撤销一步');
    const active = observeStops();
    expect(active).toHaveLength(3);
    wrapper.unmount();
    active.forEach((stop) => expect(stop).toHaveBeenCalled());
  });
});
