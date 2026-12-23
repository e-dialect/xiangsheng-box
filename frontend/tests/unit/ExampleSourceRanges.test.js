import { mount } from '@vue/test-utils';
import { describe, expect, it } from 'vitest';
import SenseExamples from '@/components/SenseExamples.vue';
import ReaderText from '@/components/lexicon/ReaderText.vue';

describe('example evidence display', () => {
  it('highlights supplied UTF-16 ranges across token boundaries', () => {
    const wrapper = mount(ReaderText, {
      props: {
        text: '𠀀甲乙甲乙',
        tokens: [{ text: '𠀀甲' }, { text: '乙甲乙' }],
        headwordRanges: [{ start: 2, end: 4 }, { start: 4, end: 6 }],
      },
    });
    expect(wrapper.findAll('.reader-text__headword').map((part) => part.text()).join('')).toBe('甲乙甲乙');
  });

  it('rejects invalid ranges as a whole without guessing from the original', () => {
    const wrapper = mount(ReaderText, {
      props: {
        text: '𠀀甲',
        original: '𠀀～',
        headword: '甲',
        headwordRanges: [{ start: 2, end: 3 }, { start: 1, end: 2 }],
      },
    });
    expect(wrapper.findAll('.reader-text__headword')).toHaveLength(0);
    return wrapper.setProps({ headwordRanges: [{ start: 1, end: 2 }] }).then(() => {
      expect(wrapper.findAll('.reader-text__headword')).toHaveLength(0);
    });
  });

  it('retains each public citation once and does not invent a missing citation', () => {
    const first = { source: { id: 1, title: '测试书甲' }, locator: '1', source_sense_number: 1 };
    const second = { source: { id: 2, title: '测试书乙' }, locator: '2', source_sense_number: 1 };
    const wrapper = mount(SenseExamples, {
      props: {
        examples: [{
          text: '甲乙。',
          headword_ranges: [{ start: 0, end: 2 }],
          sources: [first, second, first, { source: { title: '匿名' } }],
        }],
      },
    });
    expect(wrapper.findAll('.reader-text__headword').map((part) => part.text())).toEqual(['甲乙']);
    expect(wrapper.text()).toContain('测试书甲');
    expect(wrapper.text()).toContain('测试书乙');
    expect(wrapper.text()).not.toContain('匿名');
  });
});
