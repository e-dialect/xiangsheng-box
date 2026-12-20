import { beforeEach, describe, expect, it, vi } from 'vitest';
import { mount } from '@vue/test-utils';
import { setClipboard, setClipboardQuiet } from '@/utils/clipboard';
import { copyThemeShareLink } from '@/utils/themeShare';
import MaterialSource from '@/components/localtools/MaterialSource.vue';
import { notify } from '@/services/feedback';

vi.mock('@/services/feedback', () => ({ notify: vi.fn() }));

describe('clipboard completion', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    global.uni = { showToast: vi.fn(), setClipboardData: vi.fn() };
  });
  it('preserves ordinary success and quiet behavior', () => {
    uni.setClipboardData.mockImplementation(({ success }) => success());
    setClipboard('text');
    expect(uni.setClipboardData).toHaveBeenLastCalledWith(expect.objectContaining({
      data: 'text', showToast: false,
    }));
    expect(uni.showToast).toHaveBeenCalledWith({ title: '已复制', icon: 'none' });
    uni.showToast.mockClear();
    setClipboardQuiet('text');
    expect(uni.setClipboardData).toHaveBeenLastCalledWith(expect.objectContaining({
      data: 'text', showToast: false,
    }));
    expect(uni.showToast).not.toHaveBeenCalled();
  });
  it.each(['fail', 'throw', 'unavailable'])('does not announce success on %s and permits retry', (mode) => {
    const done = vi.fn();
    if (mode === 'fail') uni.setClipboardData.mockImplementation(({ fail }) => fail());
    if (mode === 'throw') uni.setClipboardData.mockImplementation(() => { throw new Error('denied'); });
    if (mode === 'unavailable') delete uni.setClipboardData;
    copyThemeShareLink('theme', { id: 'paper' }, done);
    expect(done).not.toHaveBeenCalled();
    expect(uni.showToast).toHaveBeenCalledTimes(1);
    expect(uni.showToast).toHaveBeenCalledWith({ title: '复制失败', icon: 'none' });
    uni.setClipboardData = vi.fn(({ success }) => success());
    copyThemeShareLink('theme', { id: 'paper' }, done);
    expect(done).toHaveBeenCalledOnce();
  });

  it('suppresses the platform toast when a source link has its own feedback', () => {
    let callbacks;
    uni.setClipboardData.mockImplementation((options) => { callbacks = options; });
    const wrapper = mount(MaterialSource, {
      props: {
        material: {
          source: '资料', version: '1', accent: '莆仙', source_url: 'https://example.test',
        },
      },
    });

    wrapper.vm.copySource();
    expect(uni.setClipboardData).toHaveBeenCalledWith(expect.objectContaining({
      data: 'https://example.test', showToast: false,
    }));
    callbacks.success();
    expect(notify).toHaveBeenCalledWith({ title: '已复制来源网址' });
    expect(uni.showToast).not.toHaveBeenCalled();
    wrapper.unmount();
  });
});
