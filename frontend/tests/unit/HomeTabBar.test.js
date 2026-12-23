import { mount } from '@vue/test-utils';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';

import TPopup from '@tdesign/uniapp/popup/popup.vue';
import HomeTabBar from '@/components/home/HomeTabBar.vue';

const source = readFileSync(
  resolve(process.cwd(), 'src/components/home/HomeTabBar.vue'),
  'utf8',
);

function setupUni(token = 'token-value') {
  globalThis.uni = {
    getStorageSync: vi.fn((key) => (key === 'token' ? token : '')),
    setStorageSync: vi.fn(),
    removeStorageSync: vi.fn(),
    navigateTo: vi.fn(),
    reLaunch: vi.fn(),
    showToast: vi.fn(),
  };
  globalThis.getCurrentPages = vi.fn(() => [{ route: 'pages/index' }]);
}

describe('HomeTabBar routing', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    setupUni();
  });

  it('renders four glyphs and their captions with complete accessible names', () => {
    const wrapper = mount(HomeTabBar, { props: { active: 'listen' } });

    const items = wrapper.findAll('.home-tab-bar__item');
    expect(items.map((item) => item.get('.home-tab-bar__name').text())).toEqual(['乡音', '词条', '语料', '账户']);
    expect(items.map((item) => item.get('.home-tab-bar__glyph').text())).toEqual(['听', '查', '录', '我']);
    items.forEach((item) => expect(item.attributes('title')).toBe(item.attributes('aria-label')));
    expect(wrapper.find('[aria-label="听乡音"]').exists()).toBe(true);
    expect(wrapper.find('[aria-label="查词条"]').exists()).toBe(true);
    expect(wrapper.find('[aria-label="录语料"]').exists()).toBe(true);
    expect(wrapper.find('[aria-label="我的账户"]').exists()).toBe(true);
  });

  it.each(['listen', 'search', 'record', 'me'])(
    'exposes exactly one selected destination when %s is active',
    (active) => {
      const wrapper = mount(HomeTabBar, { props: { active } });
      const selected = wrapper.findAll('[data-nav-state="selected"]');

      expect(selected).toHaveLength(1);
      expect(selected[0].attributes('aria-current')).toBe('page');
      expect(wrapper.findAll('[aria-current="page"]')).toHaveLength(1);
    },
  );

  it('keeps record as an action without presenting it as a second selection', () => {
    const wrapper = mount(HomeTabBar, { props: { active: 'search' } });
    const record = wrapper.get('[aria-label="录语料"]');

    expect(record.attributes('data-nav-state')).toBe('action');
    expect(record.attributes('aria-current')).toBeUndefined();
    expect(record.classes()).not.toContain('home-tab-bar__item--active');
  });

  it('uses a paper or ink background and an accent line instead of a solid selected tile', () => {
    [
      '--dress-tab-bar-background',
      '--dress-tab-bar-color',
      '--dress-tab-bar-accent',
      '--dress-tab-bar-emphasis',
      '--dress-tab-bar-border-color',
    ].forEach((token) => expect(source).toContain(token));
    expect(source).not.toContain('--immersive-');
    expect(source).toContain('background: var(--page-color)');
    expect(source).toContain('.home-tab-bar__item--active::after');
    expect(source).toContain('.home-tab-bar__item:focus-visible');
  });

  it('routes search and mine to their primary pages', async () => {
    const wrapper = mount(HomeTabBar, { props: { active: 'listen' } });

    await wrapper.find('[aria-label="查词条"]').trigger('tap');
    expect(uni.reLaunch).toHaveBeenCalledWith(expect.objectContaining({
      url: '/pages/search',
    }));

    await wrapper.find('[aria-label="我的账户"]').trigger('tap');
    expect(uni.reLaunch).toHaveBeenCalledWith(expect.objectContaining({
      url: '/pages/users/me',
    }));
  });

  it('does not re-navigate when home is already active', async () => {
    const wrapper = mount(HomeTabBar, { props: { active: 'listen' } });

    await wrapper.find('[aria-label="听乡音"]').trigger('tap');

    expect(uni.reLaunch).not.toHaveBeenCalled();
  });

  it('opens the highlighted axis root from an inner page', async () => {
    globalThis.getCurrentPages.mockReturnValue([{ route: 'pages/entries/details' }]);
    const wrapper = mount(HomeTabBar, { props: { active: 'search' } });
    await wrapper.get('[aria-current="page"]').trigger('tap');
    expect(uni.reLaunch).toHaveBeenCalledWith({ url: '/pages/search' });
    wrapper.unmount();
  });

  it('navigates home when active elsewhere', async () => {
    globalThis.getCurrentPages.mockReturnValue([{ route: 'pages/search' }]);
    const wrapper = mount(HomeTabBar, { props: { active: 'search' } });

    await wrapper.find('[aria-label="听乡音"]').trigger('tap');

    expect(uni.reLaunch).toHaveBeenCalledWith(expect.objectContaining({
      url: '/pages/index',
    }));
  });

  it('opens the public hub without interrupting an anonymous visitor', async () => {
    setupUni('');
    const wrapper = mount(HomeTabBar);
    await wrapper.get('[aria-label="录语料"]').trigger('tap');
    expect(uni.reLaunch).toHaveBeenCalledWith({ url: '/pages/recordings/index' });
    expect(uni.navigateTo).not.toHaveBeenCalled();
  });

  it('keeps longpress distinct from tap and protects the recording shortcut', async () => {
    setupUni('');
    const wrapper = mount(HomeTabBar);
    const trigger = wrapper.get('[aria-label="录语料"]');
    const release = () => {
      const event = new Event('touchend', { cancelable: true, bubbles: true });
      trigger.element.dispatchEvent(event);
      return event.defaultPrevented;
    };
    expect(release()).toBe(false);
    await trigger.trigger('longpress');
    expect(release()).toBe(true);
    await trigger.trigger('tap');
    expect(uni.reLaunch).not.toHaveBeenCalled();
    expect(trigger.attributes('aria-expanded')).toBe('true');
    const dialog = wrapper.getComponent({ name: 'AxisQuickJumpPopover' });
    dialog.vm.$emit('select', '/pages/recordings/create');
    expect(uni.navigateTo).toHaveBeenCalledWith({ url: '/pages/login/login' });
  });

  it('closes the shortcut popup without navigating when its mask is dismissed', async () => {
    const wrapper = mount(HomeTabBar);
    const trigger = wrapper.get('[aria-label="查词条"]');
    await trigger.trigger('longpress');
    const dialog = wrapper.getComponent({ name: 'AxisQuickJumpPopover' });
    const popup = dialog.getComponent(TPopup);
    popup.vm.$emit('visible-change', { visible: false, trigger: 'overlay' });
    await wrapper.vm.$nextTick();
    expect(trigger.attributes('aria-expanded')).toBe('false');
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
    expect(uni.reLaunch).not.toHaveBeenCalled();
    expect(uni.navigateTo).not.toHaveBeenCalled();
    wrapper.unmount();
  });

  it('opens the contribution hub for a signed-in contributor', async () => {
    const wrapper = mount(HomeTabBar, { props: { active: 'listen' } });

    await wrapper.find('[aria-label="录语料"]').trigger('tap');

    expect(uni.reLaunch).toHaveBeenCalledWith({ url: '/pages/recordings/index' });
  });
});
