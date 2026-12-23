import { flushPromises, mount } from '@vue/test-utils';
import { describe, expect, it, vi } from 'vitest';
import LocalQuiz from '@/components/localtools/LocalQuiz.vue';
import SoundLookup from '@/components/localtools/SoundLookup.vue';
import LocalToolsPage from '@/pages/phonology/filter.vue';
import { quizShareMessage, resolveLocalDialect } from '@/services/localTools';
import * as dialectService from '@/services/guantou';
import * as localToolsService from '@/services/localTools';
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

  it('drills through dialect branches without fetching other places or replacing the open material', async () => {
    const dialects = [
      { qualified_code: 'a.x', name: '甲片', path_names: ['测试话', '甲片'] },
      ...Array.from({ length: 8 }, (_, index) => {
        const area = index < 4 ? 'x' : 'y';
        const name = `测试点${index + 1}`;
        return {
          qualified_code: `a.${area}.p${index}`,
          name,
          path_names: ['测试话', area === 'x' ? '甲片' : '乙片', name],
        };
      }),
    ];
    const catalog = vi.spyOn(dialectService, 'listAllDialects').mockResolvedValue(dialects);
    const load = vi.spyOn(localToolsService, 'loadLocalMaterials').mockResolvedValue({
      dialect: dialects[1], packs: {},
    });
    const wrapper = mount(LocalToolsPage, {
      global: { stubs: { PageShell: { template: '<main><slot /></main>' } } },
    });
    try {
      await wrapper.setData({
        routeDialect: 'old.dialect', selectedDialect: 'old.dialect', quizVersion: 'pinned',
      });
      await wrapper.vm.openSelector();
      await wrapper.get('[aria-label="测试话 · 甲片"]').trigger('tap');
      expect(load).not.toHaveBeenCalled();
      expect(wrapper.vm.selectedDialect).toBe('old.dialect');
      expect(wrapper.vm.quizVersion).toBe('pinned');
      expect(wrapper.text()).toContain('查看甲片资料');

      await wrapper.get('[aria-label="测试话 · 甲片 · 测试点1"]').trigger('tap');
      await flushPromises();
      expect(load.mock.calls).toEqual([['a.x.p0', '']]);
      expect(wrapper.vm.selectorVisible).toBe(false);
      expect(wrapper.vm.currentDialect).toEqual(dialects[1]);
    } finally {
      wrapper.unmount();
      load.mockRestore();
      catalog.mockRestore();
    }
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
