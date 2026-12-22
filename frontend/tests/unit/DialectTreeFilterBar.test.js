import { mount } from '@vue/test-utils';
import { defineComponent } from 'vue';
import DialectTreeFilterBar from '@/components/DialectTreeFilterBar.vue';

const dialects = Array.from({ length: 8 }, (_, index) => {
  const name = `测试点${index + 1}`;
  const area = index < 4 ? '甲片' : '乙片';
  return { qualified_code: `a.${area}.${name}`, name, path_names: ['试验话', area, name] };
});

const host = defineComponent({
  components: { DialectTreeFilterBar },
  data: () => ({ prefix: '', dialects }),
  template: '<DialectTreeFilterBar v-model="prefix" :dialects="dialects" />',
});

describe('DialectTreeFilterBar', () => {
  it('selects branches using tap, navigates by breadcrumbs and clears the choice', async () => {
    const wrapper = mount(host);
    expect(wrapper.get('[aria-current=true]').text()).toBe('全部');
    await wrapper.get('[aria-label="试验话 · 甲片"]').trigger('tap');
    expect(wrapper.vm.prefix).toBe('a.甲片');
    expect(wrapper.get('[aria-current=true]').text()).toBe('甲片');
    await wrapper.get('[aria-label="试验话 · 甲片 · 测试点1"]').trigger('tap');
    expect(wrapper.vm.prefix).toBe('a.甲片.测试点1');
    await wrapper.get('[aria-label="返回甲片"]').trigger('tap');
    expect(wrapper.vm.prefix).toBe('a.甲片');
    await wrapper.get('[aria-label="清除方言筛选"]').trigger('tap');
    expect(wrapper.vm.prefix).toBe('');
    expect(wrapper.get('[aria-current=true]').text()).toBe('全部');
  });

  it('uses Enter and Space, restores focus and supports Escape', async () => {
    const wrapper = mount(host, { attachTo: document.body });
    try {
      const control = wrapper.get('[aria-label="试验话 · 乙片"]');
      control.element.focus();
      await control.trigger('keydown', { key: 'Enter' });
      expect(wrapper.vm.prefix).toBe('a.乙片');
      expect(document.activeElement).toBe(wrapper.get('[aria-current=true]').element);
      await wrapper.get('[aria-label="试验话 · 乙片 · 测试点5"]').trigger('keydown', { key: ' ' });
      expect(wrapper.vm.prefix).toBe('a.乙片.测试点5');
      await wrapper.get('[aria-current=true]').trigger('keydown', { key: 'Escape' });
      expect(wrapper.vm.prefix).toBe('');
      expect(document.activeElement).toBe(wrapper.get('[aria-current=true]').element);
    } finally {
      wrapper.unmount();
    }
  });

  it('retains the current filter and reset button when an updated result set has no matching rows', async () => {
    const wrapper = mount(DialectTreeFilterBar, { props: { dialects, modelValue: 'a.甲片' } });
    await wrapper.setProps({ dialects: [] });
    expect(wrapper.get('[aria-current=true]').text()).toBe('甲片');
    expect(wrapper.find('[aria-label="可选方言"]').exists()).toBe(false);
    await wrapper.get('[aria-label="清除方言筛选"]').trigger('tap');
    expect(wrapper.emitted('update:modelValue')).toEqual([['']]);
  });
});

it('starts at the station split without offering the parent namespace or a similarly named neighbor', () => {
  const root = '甲.本地';
  const zones = ['北', '东', '西', '南', '中'].map((name) => ({
    name, qualified_code: root + '.' + name,
  }));
  const wrapper = mount(DialectTreeFilterBar, { props: {
    root, dialects: [{ qualified_code: root }, ...zones, { qualified_code: '甲.本地外.旁' }],
  } });
  expect(wrapper.findAll('.dialect-filter__chip').map((item) => item.text()))
    .toEqual(['全部', '北', '东', '西', '南', '中']);
  wrapper.unmount();
});
