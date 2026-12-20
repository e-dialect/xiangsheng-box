import { mount } from '@vue/test-utils';
import { describe, expect, it } from 'vitest';
import RecordingContext from '@/components/RecordingContext.vue';

describe('recording context is explicit about known and missing facts', () => {
  it('keeps restrictions verbatim and separates visibility from a draft', () => {
    const recording = {
      visibility: true,
      status: 'draft',
      rights_statement: '仅用于核查，不对外使用',
    };
    const wrapper = mount(RecordingContext, { props: { recording, expanded: true } });
    expect(wrapper.text()).toContain('公开可见');
    expect(wrapper.text()).toContain('初稿·待核对');
    expect(wrapper.text()).toContain(recording.rights_statement);
    expect(wrapper.text()).toContain('公开可见不表示已核对或获准引用');
  });
  it.each([
    ['published', '已公开'],
    ['disputed', '有不同说法'],
    ['rejected', '本次未采用'],
    ['future_status', '状态待确认'],
  ])('uses the shared status contract for %s', (status, label) => {
    const wrapper = mount(RecordingContext, {
      props: { recording: { status, visibility: false } },
    });
    expect(wrapper.text()).toContain(label);
    expect(wrapper.text()).toContain('未公开');
  });
  it('does not infer review or permission when fields are missing', () => {
    const wrapper = mount(RecordingContext, { props: { recording: {} } });
    expect(wrapper.text()).toContain('可见性未提供');
    expect(wrapper.text()).toContain('状态待确认');
    expect(wrapper.text()).toContain('暂未补充引用授权说明');
    expect(wrapper.text()).not.toContain('审核通过');
  });
});

describe('recording context presentation', () => {
  it('omits routine public status and missing rights in the home feed', () => {
    const wrapper = mount(RecordingContext, {
      props: {
        recording: { status: 'published', visibility: true, rights_statement: '' },
        concise: true,
        expanded: true,
      },
    });

    expect(wrapper.text()).toBe('');
    expect(wrapper.find('.recording-context__note').exists()).toBe(false);
  });

  it('retains a stated restriction and a disputed status in the home feed', () => {
    const wrapper = mount(RecordingContext, {
      props: {
        recording: { status: 'disputed', visibility: true, rights_statement: '仅供个人学习' },
        concise: true,
      },
    });
    expect(wrapper.text()).toContain('有不同说法');
    expect(wrapper.text()).toContain('仅供个人学习');
  });

  it('preserves the detailed wording for other recording surfaces', () => {
    const wrapper = mount(RecordingContext, {
      props: {
        recording: { status: 'published', visibility: true, rights_statement: '' },
        expanded: true,
      },
    });

    expect(wrapper.get('.recording-context__states').text()).toContain('公开可见');
    expect(wrapper.get('.recording-context__states').text()).toContain('已公开');
    expect(wrapper.get('.recording-context__rights').text()).toContain('授权说明：');
    expect(wrapper.get('.recording-context__note').exists()).toBe(true);
  });
});
