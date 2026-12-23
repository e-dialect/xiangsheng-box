import { flushPromises, mount } from '@vue/test-utils';
import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';
import { downloadMediaPreview } from '@/services/media';
import CulturalMediaFigure from '@/components/lexicon/CulturalMediaFigure.vue';

vi.mock('@/services/media', () => ({ downloadMediaPreview: vi.fn() }));

const sampleMedia = {
  url: 'https://media.example.test/files/assets/11111111-1111-1111-1111-111111111111/',
  thumb_url: 'https://media.example.test/files/assets/11111111-1111-1111-1111-111111111111/?variant=thumb',
  alt: '红团手工木模实拍',
  credit: '乡土图库',
  license: 'cc-by-4.0',
  license_label: 'CC BY 4.0',
  license_note: '转载需注明原作者',
};

const stubs = {
  TPopup: {
    props: ['visible', 'placement'],
    emits: ['visible-change'],
    template: '<div v-if="visible" class="popup-stub"><slot /></div>',
  },
  BaseButton: {
    props: ['text'],
    emits: ['click'],
    template: '<button type="button" @click="$emit(\'click\')">{{ text }}</button>',
  },
};

describe('CulturalMediaFigure', () => {
  beforeEach(() => {
    globalThis.uni = { previewImage: vi.fn() };
  });

  it('uses authenticated temporary images and releases both when leaving a private box', async () => {
    const thumb = { source: 'blob:thumb', release: vi.fn() };
    const full = { source: 'blob:full', release: vi.fn() };
    downloadMediaPreview.mockResolvedValueOnce(thumb).mockResolvedValueOnce(full);
    const wrapper = mount(CulturalMediaFigure, {
      props: { media: sampleMedia, restricted: true }, global: { stubs },
    });
    await flushPromises();
    const item = { kind: 'image', id: '11111111-1111-1111-1111-111111111111' };
    expect(downloadMediaPreview).toHaveBeenCalledWith(item, { thumb: true });
    expect(wrapper.get('image').attributes('src')).toBe(thumb.source);
    await wrapper.get('.cultural-media__trigger').trigger('click');
    await flushPromises();
    expect(downloadMediaPreview).toHaveBeenCalledWith(item, { thumb: false });
    expect(wrapper.get('.cultural-media__full').attributes('src')).toBe(full.source);
    await wrapper.get('button').trigger('click');
    expect(uni.previewImage).toHaveBeenCalledWith({ current: full.source, urls: [full.source] });
    await wrapper.setProps({ media: null });
    expect(thumb.release).toHaveBeenCalledOnce();
    expect(full.release).toHaveBeenCalledOnce();
    wrapper.unmount();
  });

  it('discards a late private download after switching to a public image', async () => {
    let finish;
    downloadMediaPreview.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    const wrapper = mount(CulturalMediaFigure, {
      props: { media: sampleMedia, restricted: true }, global: { stubs },
    });
    await wrapper.setProps({ restricted: false });
    const release = vi.fn();
    finish({ source: 'blob:old', release });
    await flushPromises();
    expect(release).toHaveBeenCalledOnce();
    expect(wrapper.get('image').attributes('src')).toBe(sampleMedia.thumb_url);
    wrapper.unmount();
  });

  it('renders nothing when media or url is missing', () => {
    const empty = mount(CulturalMediaFigure, { props: { media: null }, global: { stubs } });
    expect(empty.find('.cultural-media').exists()).toBe(false);
    empty.unmount();

    const noUrl = mount(CulturalMediaFigure, {
      props: { media: { alt: '无地址' } }, global: { stubs },
    });
    expect(noUrl.find('.cultural-media').exists()).toBe(false);
    noUrl.unmount();
  });

  it('uses thumb_url first, shows compact badge/meta, and opens accessible details dialog', async () => {
    const parentTap = vi.fn();
    const wrapper = mount({
      components: { CulturalMediaFigure },
      data: () => ({ media: sampleMedia }),
      methods: { parentTap },
      template: '<div @click="parentTap"><CulturalMediaFigure :media="media" variant="inline" /></div>',
    }, { global: { stubs } });

    const img = wrapper.get('image.cultural-media__image');
    expect(img.attributes('src')).toBe(sampleMedia.thumb_url);
    expect(wrapper.text()).toContain(sampleMedia.alt);
    expect(wrapper.text()).toContain('乡土图库 · CC BY 4.0');

    await wrapper.get('.cultural-media__trigger').trigger('click');
    expect(parentTap).not.toHaveBeenCalled();

    const dialog = wrapper.get('[role="dialog"]');
    expect(dialog.attributes('aria-modal')).toBe('true');
    expect(dialog.get('image.cultural-media__full').attributes('src')).toBe(sampleMedia.url);
    expect(dialog.text()).toContain('来源：乡土图库');
    expect(dialog.text()).toContain('许可：CC BY 4.0');
    expect(dialog.text()).toContain('转载需注明原作者');

    await dialog.findAll('button').find((btn) => btn.text() === '查看原图').trigger('click');
    expect(globalThis.uni.previewImage).toHaveBeenCalledWith({
      current: sampleMedia.url,
      urls: [sampleMedia.url],
    });

    await dialog.findAll('button').find((btn) => btn.text() === '关闭').trigger('click');
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
    wrapper.unmount();
  });

  it('hides completely on thumbnail error and recovers when media url changes', async () => {
    const wrapper = mount(CulturalMediaFigure, {
      props: { media: sampleMedia, variant: 'thumb' },
      global: { stubs },
    });
    expect(wrapper.find('.cultural-media__badge').text()).toBe('乡土图库');

    await wrapper.get('image.cultural-media__image').trigger('error');
    expect(wrapper.find('.cultural-media').exists()).toBe(false);

    await wrapper.setProps({
      media: {
        ...sampleMedia,
        url: 'https://media.example.test/files/assets/22222222-2222-2222-2222-222222222222/',
        thumb_url: '',
      },
    });
    expect(wrapper.find('.cultural-media').exists()).toBe(true);
    expect(wrapper.get('image.cultural-media__image').attributes('src')).toBe(
      'https://media.example.test/files/assets/22222222-2222-2222-2222-222222222222/',
    );
    wrapper.unmount();
  });

  it('supports Escape key closing and banner variant', async () => {
    const wrapper = mount(CulturalMediaFigure, {
      props: { media: sampleMedia, variant: 'banner' },
      global: { stubs },
    });
    expect(wrapper.classes()).toContain('cultural-media--banner');
    await wrapper.get('.cultural-media__trigger').trigger('keydown.enter');
    expect(wrapper.find('[role="dialog"]').exists()).toBe(true);
    await wrapper.get('[role="dialog"]').trigger('keydown.esc');
    expect(wrapper.find('[role="dialog"]').exists()).toBe(false);
    wrapper.unmount();
  });
});
