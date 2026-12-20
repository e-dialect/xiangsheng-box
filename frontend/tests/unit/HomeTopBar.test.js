import { mount } from '@vue/test-utils';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';
import BaseButton from '@/components/BaseButton.vue';
import HomeTopBar from '@/components/home/HomeTopBar.vue';

function setupUni() {
  globalThis.uni = {
    navigateTo: vi.fn(),
    showToast: vi.fn(),
  };
}

function mountTopBar(activeTab = 'recommended') {
  return mount(HomeTopBar, { props: { activeTab } });
}

describe('HomeTopBar', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    setupUni();
  });

  it('shares the public circle directory without a stale recording scope', async () => {
    const wrapper = mountTopBar('circles');
    await wrapper.setProps({ localCircles: true, scopeName: '莆田' });
    expect(wrapper.text()).not.toContain('莆田');
    expect(wrapper.vm.homeShareMessage.path).toBe('/pages/circles/index?view=all');
    await wrapper.setProps({ activeTab: 'recommended' });
    expect(wrapper.vm.homeShareMessage.path).toBe('/pages/index');
    wrapper.unmount();
  });

  it('selects the circles channel without leaving the listening page', async () => {
    const wrapper = mountTopBar();
    await wrapper.get('#channel-circles').trigger('tap');
    expect(wrapper.emitted('change')).toEqual([['circles']]);
    expect(uni.navigateTo).not.toHaveBeenCalled();
  });

  it('keeps five horizontal channels and a single share action without a tool directory', () => {
    const wrapper = mountTopBar();
    expect(wrapper.findAll('[role="tab"]').map((tab) => tab.text())).toEqual([
      '推荐', '短语', '专栏', '方言圈', '挑战',
    ]);
    expect(wrapper.findAll('[role="tab"]').map((tab) => tab.attributes('aria-label'))).toEqual([
      '推荐乡音', '日常短语', '乡土专栏', '方言圈', '趣味挑战',
    ]);
    expect(wrapper.text()).not.toContain('更多工具');
    expect(wrapper.find('.home-top-bar__brand').exists()).toBe(false);
    expect(wrapper.findAllComponents({ name: 'PublicShareButton' })).toHaveLength(1);
    wrapper.unmount();
  });

  it('switches the active channel with the desktop arrow keys', async () => {
    const wrapper = mountTopBar();
    await wrapper.get('#channel-recommended').trigger('keydown', { key: 'ArrowRight' });
    await wrapper.get('#channel-recommended').trigger('keydown', { key: 'ArrowLeft' });
    expect(wrapper.emitted('change')).toEqual([['phrase'], ['challenge']]);
    wrapper.unmount();
  });

  it('navigates to the search page', async () => {
    const wrapper = mountTopBar();

    await wrapper.find('[aria-label="查找词条"]').trigger('tap');

    expect(uni.navigateTo).toHaveBeenCalledWith({ url: '/pages/search' });
  });

  it('emits change when tapping another tab', async () => {
    const wrapper = mountTopBar('phrase');

    await wrapper.find('[role="tab"]:nth-child(1)').trigger('tap');

    expect(wrapper.emitted('change')).toBeTruthy();
    expect(wrapper.emitted('change')[0]).toEqual(['recommended']);
  });

  it('does not emit change when tapping the already active tab', async () => {
    const wrapper = mountTopBar('recommended');

    await wrapper.find('[role="tab"]:nth-child(1)').trigger('tap');

    expect(wrapper.emitted('change')).toBeFalsy();
  });

  it('marks the active tab with aria-selected', () => {
    const wrapper = mountTopBar('phrase');

    const tabs = wrapper.findAll('[role="tab"]');
    expect(tabs[1].attributes('aria-selected')).toBe('true');
    expect(tabs[0].attributes('aria-selected')).toBe('false');
  });

  it('retains following as a switch inside the recommended channel', async () => {
    const wrapper = mountTopBar();
    const follow = wrapper.findAllComponents(BaseButton).find((button) => button.props('text') === '关注动态');
    follow.vm.$emit('click');
    expect(wrapper.emitted('change')).toEqual([['following']]);
    await wrapper.setProps({ activeTab: 'following' });
    expect(wrapper.get('#channel-recommended').attributes('aria-selected')).toBe('true');
    expect(wrapper.text()).toContain('返回推荐');
  });

  it('lets the home shell restyle top and bottom chrome with the active accent', () => {
    const source = readFileSync(resolve(process.cwd(), 'src/pages/index.vue'), 'utf8');
    expect(source).toMatch(/accent-\$\{accent\}/);
    expect(source).toContain('paintNativeChrome');
    expect(source).toContain('hydrateOutfitStyle');
    expect(source).toContain('getAppliedOutfitVars');
    expect(source).toContain(':style="outfitVars"');
    expect(source).not.toContain('immersive: true');
    expect(source).toContain('paintNativeChrome({ resolved: this.theme, accent: this.accent });');
  });
});
