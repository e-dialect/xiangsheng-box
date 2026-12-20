import { flushPromises, mount } from '@vue/test-utils';
import {
  describe, expect, it, vi,
} from 'vitest';
import DialectProfile from '@/components/DialectProfile.vue';
import { dialectProfile } from '@/services/dialectProfile';
import rawRequest from '@/utils/rawRequest';

vi.mock('@/utils/rawRequest', () => ({ default: { get: vi.fn() } }));

const dialect = { id: 12, qualified_code: '闽.莆仙.莆田.甲', name: '甲' };
const catalog = {
  dialects: [{ id: 12, code: dialect.qualified_code, features: ['档案特点'] }],
  places: [{
    level: 'town',
    full_name: '测试镇',
    default_dialect: dialect.qualified_code,
    sub_areas: [
      { dialect_leaf: dialect.qualified_code, label: '东部' },
      { dialect_leaf: '闽.莆仙.莆田.乙', label: '西部' },
    ],
  }],
};

describe('dialect information', () => {
  it('publishes the five current Puxian divisions without dropping names from unrelated trees', () => {
    const current = ['洋面', '山海', '仙溪', '北山', '下路'];
    const children = ['莆田', '仙游', '山里', ...current].map((name) => ({
      name, qualified_code: `闽.莆仙.${name}`,
    }));
    const profile = dialectProfile({ qualified_code: '闽.莆仙', children });
    expect(profile.branches).toEqual(current.map((name) => `${name}大片`));
    const other = dialectProfile({ qualified_code: '其他', children: [{ name: '山里' }] });
    expect(other.branches).toEqual(['山里']);
  });

  it('keeps related subareas distinct from authored distribution and matches the point exactly', () => {
    expect(dialectProfile(dialect, catalog)).toMatchObject({
      distribution: [], features: ['档案特点'], towns: ['测试镇 · 东部'],
    });
    expect(dialectProfile({ ...dialect, id: 99 }, catalog)).toMatchObject({
      features: [], towns: [], distribution: [],
    });
    const edited = {
      ...dialect,
      external_refs: { profile: { distribution: ['示例范围'], features: '编辑核实的特点' } },
    };
    expect(dialectProfile(edited, catalog)).toMatchObject({
      features: ['编辑核实的特点'], distribution: ['示例范围'],
    });
  });

  it('does not replace the current dialect with a late response', async () => {
    let complete;
    rawRequest.get.mockReturnValueOnce(new Promise((resolve) => { complete = resolve; }));
    const wrapper = mount(DialectProfile, { props: { dialect, catalog } });
    const other = { id: 13, name: '乙', qualified_code: '测试.乙' };
    rawRequest.get.mockResolvedValueOnce(other);
    await wrapper.setProps({ dialect: other });
    await flushPromises();
    complete({ ...dialect, description: '甲的介绍' });
    await flushPromises();
    expect(wrapper.text()).toContain('暂无方言介绍');
    expect(wrapper.text()).not.toContain('甲的介绍');
    expect(wrapper.text()).not.toContain('档案特点');
    wrapper.unmount();
  });
});
