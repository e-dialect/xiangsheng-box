import { mount } from '@vue/test-utils';
import { describe, expect, it } from 'vitest';
import LocalQuiz from '@/components/localtools/LocalQuiz.vue';
import SoundLookup from '@/components/localtools/SoundLookup.vue';
import LocalToolsPage from '@/pages/phonology/filter.vue';
import { quizShareMessage, resolveLocalDialect } from '@/services/localTools';
import { createKinshipEngine } from '@/utils/localtools/kinshipEngine.mjs';
import quiz from '../../../backend/guantou/localtools/examples/quiz.json';
import kinship from '../../../backend/guantou/localtools/examples/kinship.json';
import pinyin from '../../../backend/guantou/localtools/examples/pinyin.json';

describe('local materials', () => {
  it.each([
    ['pinyin', '地方拼音'],
    ['sounds', '按声韵调找字'],
    ['quiz', '听辨练习'],
    ['kinship', '亲属称谓'],
  ])('shows the selected %s tool as the page focus', (id, label) => {
    const page = { tool: id, tools: [{ id, label }] };
    expect(LocalToolsPage.computed.pageTitle.call(page)).toBe(label);
  });

  it.each(['pinyin', 'sounds'])('shares the stable %s tool and selected dialect only', (tool) => {
    const shareMessage = LocalToolsPage.computed.shareMessage.call({
      tool,
      currentDialect: { qualified_code: '闽.莆仙.莆田.城里' },
      routeDialect: '',
    });
    expect(shareMessage.path).toContain(`tool=${tool}`);
    expect(shareMessage.path).toContain('dialect=');
    expect(shareMessage.path).not.toMatch(/text|writing|answers|token|relation/iu);
  });

  it('uses an explicit selection, then the shared dialect or profile', () => {
    const values = { chosen: 'other', shared: 'share', profile: 'profile', route: 'route' };
    expect(resolveLocalDialect(values)).toBe('other');
    expect(resolveLocalDialect({ ...values, chosen: '' })).toBe('share');
    expect(resolveLocalDialect({ ...values, chosen: '', shared: '' })).toBe('profile');
  });

  it('intersects sound conditions on one row and distinguishes zero onset from no filter', async () => {
    const rows = [
      ...pinyin.payload.sound_rows,
      // A synthetic second reading verifies that matching retains multiple rows per character.
      { character: '枝', form: 'gi7', initial: 'g', final: 'i', tone: '7' },
    ];
    const lookup = mount(SoundLookup, {
      props: { rows, dialect: pinyin.dialect },
    });
    const choose = async (field, option) => {
      const button = lookup.findAllComponents({ name: 'BaseButton' })
        .find((component) => component.props('text').startsWith(`${field} ·`));
      await button.vm.$emit('click');
      lookup.vm.pickerVisible = false;
      lookup.vm.choose({
        value: [lookup.vm.activeField.options.find(({ label }) => label === option).value],
      });
      await lookup.vm.$nextTick();
    };
    const readings = () => lookup.findAll('.sound-lookup__reading')
      .map((row) => row.text().replace(/\s/g, ''));

    expect(readings()).toEqual([]);
    await choose('声母', '零声母');
    expect(readings()).toEqual(['红ang2']);
    await choose('韵母', 'i');
    expect(lookup.text()).toContain('没有符合条件');
    await choose('声母', 'g');
    expect(readings()).toEqual(['枝gi1', '期gi2', '指gi3', '记gi4', '义gi5', '枝gi7']);
    await choose('声调', '1');
    expect(readings()).toEqual(['枝gi1']);
    const clear = lookup.findAllComponents({ name: 'BaseButton' })
      .find((component) => component.props('text') === '清空条件');
    await clear.vm.$emit('click');
    expect(readings()).toEqual([]);
  });

  it('shares a pinned quiz and cold-starts a fresh copy at question one', async () => {
    const local = mount(LocalQuiz, { props: { questions: quiz.payload.questions } });
    await local.findAllComponents({ name: 'BaseButton' })[0].vm.$emit('click');
    await local.findAllComponents({ name: 'BaseButton' }).at(-1).vm.$emit('click');
    expect(local.text()).toContain('第 2 题');

    const message = quizShareMessage(quiz.dialect, { ...quiz, score: 1, answers: [0], userId: 888 });
    const url = new URL(message.path, 'https://example.test');
    expect(Object.fromEntries(url.searchParams.entries())).toEqual({
      dialect: quiz.dialect,
      tool: 'quiz',
      quiz: quiz.version,
    });
    const fresh = mount(LocalQuiz, { props: { questions: quiz.payload.questions } });
    expect(fresh.text()).toContain('第 1 题');
  });

  it('uses scoped roles and reports ambiguity or missing coverage', () => {
    const engine = createKinshipEngine(kinship.payload);
    const step = (state, field) => engine.reduce(state, { type: 'advance', field });
    const initial = engine.createSession();
    const father = step(initial, 'fa');
    expect(engine.selected(father).roleId).toBe('father');
    const uncle = step(father, 'di');
    expect(engine.selected(uncle).roleId).toBe('younger-uncle');
    const aunt = step(uncle, 'qi');
    expect(engine.selected(aunt).roleId).toBe('younger-aunt');
    expect(engine.selected(engine.reduce(aunt, { type: 'back' })).roleId).toBe('younger-uncle');
    expect(engine.reduce(aunt, { type: 'clear' }).path).toEqual([]);
    const grandfather = step(father, 'fa');
    const candidates = step(grandfather, 'zi');
    expect(candidates.candidates.map((item) => item.roleId)).toEqual(
      expect.arrayContaining(['father', 'younger-uncle', 'elder-uncle']),
    );
    expect(engine.selected(candidates)).toBeNull();
    expect(step(initial, 'zi').status).toBe('unsupported');
  });
});
