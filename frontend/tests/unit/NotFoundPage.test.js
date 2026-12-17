import { mount } from '@vue/test-utils';
import {
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from 'vitest';

vi.mock('@/routers', () => ({ toIndexPage: vi.fn() }));

vi.mock('@/services/navigation', async (original) => ({ ...await original(), goSearch: vi.fn() }));
const { goSearch } = await import('@/services/navigation');
const { toIndexPage } = await import('@/routers');
const { default: NotFoundPage } = await import('@/pages/error/not-found.vue');

function mountPage() {
  return mount(NotFoundPage, {
    global: {
      stubs: {
        PageShell: { template: '<main><slot /></main>' },
        BaseButton: {
          emits: ['click'],
          props: ['text', 'ariaLabel'],
          template: '<button :aria-label="ariaLabel" @click="$emit(\'click\')">{{ text }}</button>',
        },
      },
    },
  });
}

describe('not-found recovery page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.unstubAllGlobals();
    window.history.replaceState(null, '', '/pages/error/not-found');
  });

  it('shows a long attempted path without exposing its query string', async () => {
    const wrapper = mountPage();
    const attemptedPath = '/shared/dialect/entry/a-very-long-and-unavailable-route';

    wrapper.vm.$options.onLoad.call(wrapper.vm, {
      path: encodeURIComponent(`${attemptedPath}?token=private-value#evidence`),
    });
    await wrapper.vm.$nextTick();

    expect(wrapper.text()).toContain(attemptedPath);
    expect(wrapper.text()).not.toContain('private-value');
    expect(wrapper.text()).toContain('找不到这个页面');
  });

  it.each(['/articles', '/search', '/pages/words/details', '/tools/characters', '/Quiz', '/PuxianExam'])(
    'shows the same 404 without restoring old or private parameters for %s',
    async (path) => {
      const wrapper = mountPage();
      wrapper.vm.$options.onLoad.call(wrapper.vm, { path, token: 'private', id: '34' });
      await wrapper.vm.$nextTick();
      expect(wrapper.text()).toContain('404');
      expect(wrapper.text()).toContain(path);
      expect(wrapper.text()).not.toContain('private');
      expect(goSearch).not.toHaveBeenCalled();
      await wrapper.find('button').trigger('click');
      expect(goSearch).toHaveBeenCalledWith();
    },
  );

  it('uses only an unreplaced H5 history path as the attempted route', () => {
    const wrapper = mountPage();
    window.history.replaceState({
      back: '/shared/missing-entry?token=private-value',
      replaced: false,
    }, '', '/pages/error/not-found');

    expect(wrapper.vm.resolveRequestedPath()).toBe('/shared/missing-entry');

    window.history.replaceState({
      back: '/pages/search',
      replaced: true,
    }, '', '/pages/error/not-found');
    expect(wrapper.vm.resolveRequestedPath()).toBe('');
  });

  it('offers an accessible home button after the search action', async () => {
    const wrapper = mountPage();

    const actions = wrapper.findAll('button');
    expect(actions).toHaveLength(2);
    expect(actions[1].attributes('aria-label')).toBe('返回首页');

    await actions[1].trigger('click');
    expect(toIndexPage).toHaveBeenCalledOnce();
  });
});
