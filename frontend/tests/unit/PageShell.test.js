import { mount } from '@vue/test-utils';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';

import { layoutState } from '@/services/layoutState';
import DualPaneFrame from '@/components/DualPaneFrame.vue';
import AppShell from '@/components/AppShell.vue';
import PageShell from '@/components/PageShell.vue';
import BaseButton from '@/components/BaseButton.vue';
import FeedbackHost from '@/components/FeedbackHost.vue';

describe('PageShell', () => {
  beforeEach(() => {
    global.uni = {
      $emit: vi.fn(),
      $off: vi.fn(),
      $on: vi.fn(),
      getStorageSync: vi.fn(() => 'light'),
      setStorageSync: vi.fn(),
      getSystemInfoSync: vi.fn(() => ({ theme: 'light' })),
      navigateBack: vi.fn(),
    };
  });

  it('provides one responsive navigation on standalone pages, none inside a pane', async () => {
    const previous = global.getCurrentPages;
    global.getCurrentPages = () => [{ route: 'pages/users/settings/index' }];
    const options = {
      props: { title: '设置' },
      global: { stubs: { PlatformScroll: true, QuickAppearance: true, DialectScopeChip: true } },
    };
    const page = mount(PageShell, {
      ...options, slots: { default: '<div class="draft">草稿</div>' },
      props: { ...options.props, scroll: false },
    });
    const pane = mount(PageShell, {
      ...options, global: { ...options.global, provide: { detailPane: { path: '/pages/entries/details' } } },
    });
    try {
      await page.vm.$nextTick();
      const draft = page.get('.draft').element;
      expect(page.get('[aria-current="page"]').attributes('aria-label')).toBe('我的账户');
      expect(pane.find('[role="navigation"]').exists()).toBe(false);
      global.getCurrentPages = () => [{ route: 'pages/exams/index' }];
      layoutState.isSplitView = true;
      await page.vm.$nextTick();
      expect(page.findAll('[role="navigation"]')).toHaveLength(1);
      expect(page.get('.rail [aria-current="page"]').attributes('aria-label')).toBe('我的账户');
      expect(pane.find('[role="navigation"]').exists()).toBe(false);
      expect(page.get('.draft').element).toBe(draft);
      layoutState.isSplitView = false;
      await page.vm.$nextTick();
      expect(page.find('.rail').exists()).toBe(false);
      expect(page.get('[aria-current="page"]').attributes('aria-label')).toBe('我的账户');
      expect(page.get('.draft').element).toBe(draft);
    } finally {
      page.unmount();
      pane.unmount();
      layoutState.isSplitView = false;
      global.getCurrentPages = previous;
    }
  });

  it('keeps the recording drawer mounted when the split view folds', async () => {
    layoutState.isSplitView = true;
    const wrapper = mount(DualPaneFrame, {
      props: { active: 'listen' },
      global: {
        stubs: {
          DetailHost: true,
          OfficialShelf: true,
          DialectScopeChip: true,
          QuickAppearance: true,
          'scroll-view': true,
        },
      },
    });
    try {
      wrapper.vm.frame.detailTarget = { key: 'record', path: '/pages/recordings/create', token: 13 };
      await wrapper.vm.$nextTick();
      const drawer = wrapper.getComponent({ name: 'DetailHost' }).vm;
      layoutState.isSplitView = false;
      await wrapper.vm.$nextTick();
      expect(wrapper.getComponent({ name: 'DetailHost' }).vm).toBe(drawer);
      expect(wrapper.findAll('[role="navigation"]')).toHaveLength(1);
      expect(wrapper.get('[aria-current="page"]').attributes('aria-label')).toBe('录语料');
    } finally {
      wrapper.unmount();
      layoutState.isSplitView = false;
    }
  });

  it('keeps the title in the heading column when back is hidden', () => {
    const wrapper = mount(PageShell, {
      props: {
        title: '乡声集盒',
        showBack: false,
      },
      global: {
        stubs: { 'scroll-view': { template: '<div><slot /></div>' } },
      },
      slots: { default: '<div>content</div>' },
    });

    const topbar = wrapper.find('.shell-topbar');
    expect(topbar.find('.shell-back').exists()).toBe(false);
    expect(topbar.find('.shell-back-placeholder').exists()).toBe(true);
    expect(topbar.find('.shell-title').text()).toBe('乡声集盒');
    expect(wrapper.findComponent(FeedbackHost).exists()).toBe(true);
    wrapper.unmount();
  });

  it('uses a named design-system circle for the back affordance', () => {
    const wrapper = mount(PageShell, {
      props: { title: '词条详情' },
      global: {
        stubs: { 'scroll-view': { template: '<div><slot /></div>' } },
      },
    });

    const back = wrapper.findAllComponents(BaseButton)
      .find((button) => button.props('ariaLabel') === '返回');
    expect(back?.props()).toMatchObject({
      size: 'small',
      variant: 'ghost',
      toolbar: true,
    });
    expect(back?.props('icon')).toBe('arrow-left');
    wrapper.unmount();
  });

  it('uses the shared button contract for topbar actions', () => {
    const wrapper = mount(PageShell, {
      props: { title: '编辑', actionText: '保存' },
      global: {
        stubs: { 'scroll-view': { template: '<div><slot /></div>' } },
      },
    });
    const action = wrapper.findAllComponents(BaseButton)
      .find((button) => button.props('text') === '保存');
    expect(action.props('text')).toBe('保存');
    action.vm.$emit('click');
    expect(wrapper.emitted('action')).toHaveLength(1);
    wrapper.unmount();
  });

  it.each([PageShell, AppShell])('mounts a fresh shell with the saved dark palette', (shell) => {
    uni.getStorageSync.mockImplementation((key) => ({ ui_theme: 'dark', ui_accent: 'tea' }[key]));
    const wrapper = mount(shell, { shallow: true, props: { title: '主题', ...(shell === AppShell && { active: 'me' }) } });
    expect(wrapper.classes()).toEqual(expect.arrayContaining(['theme-dark', 'accent-tea']));
    wrapper.unmount();
  });

  it('applies a theme update without browser-only globals', async () => {
    uni.getStorageSync.mockReturnValue('light');
    uni.getSystemInfoSync.mockReturnValue({ theme: 'light' });
    const wrapper = mount(PageShell, {
      props: { title: '主题' },
      global: {
        stubs: { 'scroll-view': { template: '<div><slot /></div>' } },
      },
    });

    wrapper.vm.handleThemeChange({ preference: 'dark', resolved: 'dark', accent: 'tea' });
    await wrapper.vm.$nextTick();

    expect(wrapper.classes()).toContain('theme-dark');
    expect(wrapper.classes()).toContain('accent-tea');
    wrapper.unmount();
    expect(uni.$off).toHaveBeenCalled();
  });

  it('uses a shared surface and allows themed header overrides', () => {
    const source = readFileSync(resolve(process.cwd(), 'src/components/PageShell.vue'), 'utf8');
    expect(source).toContain('--dress-nav-bar-background');
    expect(source).toContain('var(--dress-nav-bar-background, var(--page-color))');
    expect(source).toContain('var(--dress-nav-bar-border-color, transparent)');
    expect(source).toContain('shell-grain');
    expect(source).toContain('var(--dress-grain-image, var(--grain-dot))');
  });

  it('skips stack back when interceptBack is set', async () => {
    global.getCurrentPages = () => [
      { route: 'pages/users/me' },
      { route: 'pages/users/theme-center' },
    ];
    uni.reLaunch = vi.fn();
    const wrapper = mount(PageShell, {
      props: {
        title: '主题中心',
        interceptBack: true,
      },
      global: {
        stubs: { 'scroll-view': { template: '<div><slot /></div>' } },
      },
    });
    const back = wrapper.findAllComponents(BaseButton)
      .find((button) => button.props('ariaLabel') === '返回');
    back.vm.$emit('click');
    await wrapper.vm.$nextTick();
    expect(wrapper.emitted('back')).toHaveLength(1);
    expect(uni.navigateBack).not.toHaveBeenCalled();
    expect(uni.reLaunch).not.toHaveBeenCalled();
    wrapper.unmount();
  });

  it('forwards normalized scrolling from the platform scroll container', () => {
    const wrapper = mount(PageShell, {
      props: { title: '主题中心' },
      global: {
        stubs: { 'scroll-view': { template: '<div><slot /></div>' } },
      },
    });
    wrapper.vm.onScroll({ scrollTop: 180 });
    expect(wrapper.emitted('scroll')[0][0]).toEqual({ scrollTop: 180 });
    wrapper.unmount();
  });
});
