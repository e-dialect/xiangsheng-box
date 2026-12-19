import { mount } from '@vue/test-utils';
import { describe, expect, it } from 'vitest';

import { productProfile } from '@/services/productProfile';
import AuthJourney from '@/components/login/AuthJourney.vue';

describe('AuthJourney component', () => {
  it('reacts to a late regional profile without replacing an explicit login label', async () => {
    const previous = { ...productProfile };
    const wrapper = mount(AuthJourney, { props: { title: '登录', lead: '确认账号' } });
    try {
      expect(wrapper.get('.auth-journey__eyebrow').text()).toBe('乡声通行证');
      Object.assign(productProfile, {
        key: 'sample-region', name: '岭上乡音', default_dialect: '示例.地方话',
      });
      await wrapper.vm.$nextTick();
      expect(wrapper.get('.auth-journey__eyebrow').text()).toBe('岭上乡音');
      expect(wrapper.get('.auth-journey__mark').text()).toBe('岭');
      await wrapper.setProps({ eyebrow: '账号验证', mark: '验' });
      expect(wrapper.get('.auth-journey__eyebrow').text()).toBe('账号验证');
      expect(wrapper.get('.auth-journey__mark').text()).toBe('验');
    } finally {
      wrapper.unmount();
      Object.assign(productProfile, previous);
    }
  });

  it('exposes real journey progress and keeps hero and form content together', () => {
    const wrapper = mount(AuthJourney, {
      props: {
        eyebrow: '建立乡声档案',
        title: '先留下一个署名',
        lead: '设置账号后继续完善身份。',
        step: 2,
        stepTotal: 4,
        stepLabel: '验证邮箱',
      },
      slots: {
        hero: '<div class="journey-context">登录后继续</div>',
        default: '<div class="journey-form">表单内容</div>',
      },
    });

    const progress = wrapper.get('[role="progressbar"]');
    expect(progress.attributes('aria-label')).toBe('验证邮箱：第 2 步，共 4 步');
    expect(progress.attributes('aria-valuenow')).toBe('2');
    expect(wrapper.get('.auth-journey__progress-value').attributes('style')).toContain('50%');
    expect(wrapper.text()).toContain('登录后继续');
    expect(wrapper.text()).toContain('表单内容');
  });
});
