import { describe, expect, it } from 'vitest';
import { mount } from '@vue/test-utils';
import ReadingTabs from '@/components/lexicon/ReadingTabs.vue';
import readingLabels from '@/utils/readingLabels';
import { compareTabs } from '@/components/lexicon/readingTab';

function point(code, path) {
  return {
    qualified_code: code, reading_root: code.split('.').slice(0, 2).join('.'),
    path_names: path.split('.'), name: path.split('.').at(-1),
  };
}

const a = point('group.lang.N.N1.A.a', '语系.示例话.北部.上游.甲片.前山');
const b = point('group.lang.N.N1.A.b', '语系.示例话.北部.上游.甲片.后山');
const c = point('group.lang.N.N1.B.c', '语系.示例话.北部.上游.乙片.桥头');
const d = point('group.lang.S.S1.B.d', '语系.示例话.南部.下游.乙片.桥头');
const e = point('group.other.N.C', '语系.另一话.北部.前山');
function labels(points) {
  const label = readingLabels(points);
  return points.map(label);
}

describe('adaptive public reading labels', () => {
  it('changes depth with the closest differing branches, independently of order', () => {
    expect(labels([a, d])).toEqual(['北部 · 上游', '南部 · 下游']);
    expect(labels([a, c])).toEqual(['甲方言 · 前山', '乙方言 · 桥头']);
    expect(labels([a, b])).toEqual(['甲方言 · 前山', '甲方言 · 后山']);
    expect(labels([b, d, a, a])).toEqual([
      '北部 · 后山', '南部 · 下游', '北部 · 前山', '北部 · 前山',
    ]);
    expect(labels([a, e])).toEqual(['示例话 · 北部', '另一话 · 北部']);
  });

  it('distinguishes an ancestor from its child and disambiguates homonyms', () => {
    const area = point('group.lang.N.N1', '语系.示例话.北部.上游');
    expect(labels([area, a])).toEqual(['北部 · 上游', '甲方言 · 前山']);
    const twin = point('group.lang.T.T1.D', '语系.示例话.北部.上游.河口');
    expect(labels([a, twin])).toEqual(['示例话 · 北部 · 上游 · 甲方言 · 前山', '示例话 · 北部 · 上游 · 河口']);
    const similar = point('group.lang.N.N11', '语系.示例话.北部.东湾');
    expect(labels([area, similar])).toEqual(['北部 · 上游', '北部 · 东湾']);
  });

  it('uses only accent nodes and preserves single-spot, missing and unverified fallbacks', () => {
    const outside = { address: '某街某号', place: '录音处', usage_dialect: b };
    expect(labels([outside, a, { ...a }, null, {}])).toEqual(['', '', '', '', '']);
    const filter = readingLabels([a, b]);
    expect(filter({ ...a, name: '另一录音地址', longitude: 0 })).toBe('甲方言 · 前山');
    expect(filter(e)).toBe('');
  });

  it('resolves microzones and nearby sites without a loaded directory', () => {
    function local(micro, name, place) {
      const root = '闽.莆仙.仙溪.城关';
      return {
        qualified_code: [root, name, place].filter(Boolean).join('.'),
        name: place || `${name}微片`,
        taxonomy_v2: {
          macro_code: 'III', macro_2char: '仙溪', sub_code: 'III-1', sub_2char: '城关',
          micro_code: micro, micro_2char: name,
        },
      };
    }
    const hidden = ['示例镇', '另一村', '第三乡'].map((name) => local('III-1a', '鲤城', name));
    expect(labels([...hidden, hidden[0]])).toEqual(['', '', '', '']);
    const county = local('III-1a', '鲤城');
    const nearby = local('III-1b', '度尾', '度尾');
    const town = local('III-1a', '鲤城', '龙华');
    expect(labels([county, nearby])).toEqual(['城关 · 鲤城微片', '城关 · 度尾微片']);
    expect(labels([county, town])).toEqual(['城关 · 鲤城微片', '鲤城微片 · 龙华']);
    expect(labels([{ qualified_code: 'internal.A' }, { qualified_code: 'internal.B' }]))
      .toEqual(['', '']);
  });

  it('recalculates visible tab labels without changing keyboard or pointer targets', async () => {
    const rows = [a, b, d].map((dialect, index) => ({
      key: String(index), comparisonPoint: dialect, value: { id: index },
      label: '声音，旧称', region: '旧称', units: [{ text: 'a' }],
    }));
    const tab = mount(ReadingTabs, {
      props: {
        rows, idPrefix: 'region', label: '口音', activeKey: '0',
      },
    });
    expect(tab.get('[role=tab]').attributes('aria-label')).toBe('声音，北部 · 前山');
    await tab.setProps({ rows: rows.slice(0, 2) });
    const next = tab.findAll('[role=tab]')[1];
    expect(next.text()).toContain('甲方言 · 后山');
    expect(next.attributes('aria-label')).toBe('声音，甲方言 · 后山');
    await next.trigger('click');
    await tab.get('[role=tab]').trigger('keydown', { key: 'ArrowRight' });
    expect(tab.emitted('choose')).toEqual([[rows[1].value], [rows[1].value]]);
    tab.unmount();
  });

  it('keeps codes, click targets, accessible labels and unmarked recording tabs separate', () => {
    const tabs = [a, d, null].map((dialect, index) => ({
      key: String(index), comparisonPoint: dialect, value: { id: index },
      label: '读音，旧称，白读', region: '旧称',
    }));
    const sorted = compareTabs(tabs);
    expect(sorted.map((row) => row.region)).toEqual(['北部 · 上游', '南部 · 下游', '旧称']);
    expect(sorted[0].label).toBe('读音，北部 · 上游，白读');
    expect(sorted[1].value).toBe(tabs[1].value);
    expect(sorted[2]).toBe(tabs[2]);
    expect(tabs[0].region).toBe('旧称');
  });
});
