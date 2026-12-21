import { shallowMount } from '@vue/test-utils';
import {
  beforeEach, afterEach, describe, expect, it, vi,
} from 'vitest';

vi.mock('@/services/entryRecording', async (importOriginal) => ({
  ...await importOriginal(), getEntry: vi.fn(),
}));
const { getEntry } = await import('@/services/entryRecording');
const RecordingCreate = (await import('@/pages/recordings/create.vue')).default;

let wrapper;
beforeEach(() => {
  vi.useFakeTimers();
  getEntry.mockResolvedValue({ id: 42, display_writing: '行', summary: '走路' });
  globalThis.uni = { getStorageSync: vi.fn(() => 1), setStorageSync: vi.fn(), showToast: vi.fn() };
  globalThis.getApp = () => ({ globalData: {} });
});
afterEach(() => {
  wrapper?.unmount();
  vi.clearAllTimers();
  vi.useRealTimers();
});

function mountPage(pane = null) {
  // The unit runtime maps TDesign controls to one stub. Keep separate identities
  // for the two controls whose slot visibility is part of this test.
  const page = { ...RecordingCreate, components: {
    ...RecordingCreate.components,
    TCollapse: { name: 'TCollapse' },
    TCollapsePanel: { name: 'TCollapsePanel' },
  } };
  wrapper = shallowMount(page, {
    global: {
      provide: { detailPane: pane },
      stubs: {
        AppShell: { template: '<main><slot /></main>' },
        BaseForm: { template: '<form><slot /></form>' },
        BaseButton: { props: ['text'], template: '<button @click="$emit(\'click\')">{{ text }}</button>' },
        TCollapse: { props: ['value'], template: '<section><slot v-if="value.includes(\'optional\')" /></section>' },
        TCollapsePanel: { template: '<section><slot /></section>' },
      },
    },
  });
  return wrapper.vm;
}

describe('linked recording task', () => {
  it('keeps all edit modes mounted and draft navigation outside the mode switch', async () => {
    const page = mountPage();
    page.ownerScope = 'user:1';
    page.audio = { path: 'blob:kept', durationMs: 900 };
    page.form.original_gloss = '未完成的录音';
    const audioControl = page.$refs.audioCapture;
    expect(audioControl).toBeTruthy();
    expect(wrapper.get('.record-tabs').text()).not.toContain('草稿箱');
    expect(wrapper.get('.record-drafts').text()).toContain('草稿箱');
    await page.switchEditor('correct');
    await page.$nextTick();
    const editor = page.$refs.contribution;
    expect(editor).toBeTruthy();
    expect(wrapper.get('.record-page').element.style.display).toBe('none');
    await page.switchEditor('write');
    await page.switchEditor('record');
    await page.$nextTick();
    expect(wrapper.get('.record-page').element.style.display).not.toBe('none');
    expect(page.$refs.contribution).toBe(editor);
    expect(page.$refs.audioCapture).toBe(audioControl);
    expect(page.audio.path).toBe('blob:kept');
    expect(page.form.original_gloss).toBe('未完成的录音');
  });

  it('assigns the current step once and distinguishes word and non-word submissions', async () => {
    const page = mountPage();
    const current = () => wrapper.get('.record-progress__item--current');
    expect(current().attributes('aria-current')).toBe('step');
    expect(current().text()).toContain('录音');
    expect(wrapper.find('.record-section__index').exists()).toBe(false);
    page.audio = { path: 'blob:kept', durationMs: 900 };
    await page.$nextTick();
    expect(current().text()).toContain('方言点');
    expect(wrapper.find('.record-type__options').exists()).toBe(false);
    page.optionalSections = ['optional'];
    await page.$nextTick();
    const types = wrapper.get('.record-type__options').findAll('button');
    expect(types.map((button) => button.text())).toEqual(['词', '短语', '例句', '其他']);
    await types[2].trigger('click');
    expect(page.form.recording_type).toBe('example');
    expect(types[2].attributes('aria-pressed')).toBe('true');
    await types[0].trigger('click');
    expect(page.form.recording_type).toBe('word');
  });

  it('shows the selected reading and one example in the drawer without guessing an ambiguous reading', async () => {
    const page = mountPage({ key: 'record' });
    page.linkedEntryId = 42;
    page.selectedEntry = {
      id: 42,
      display_writing: '行',
      pronunciation_variants: [{ id: 5, romanization: 'gia2' }],
      senses: [{ id: 1, gloss: '走', examples: [{ content: '行路' }] }],
    };
    await page.$nextTick();
    expect(wrapper.find('.record-page--drawer .record-tools .selected-entry__example').text()).toBe('行路');
    expect(page.form.target_pron_id).toBe('');
    expect(page.optionalSections).toEqual([]);
    page.fieldErrors.recorded_place_id = '请重新确认地点';
    await page.$nextTick();
    expect(page.optionalSections).toEqual(['optional']);
    page.selectedEntry.pronunciation_variants.push({ id: 6, romanization: 'ng2' });
    expect(page.targetGroup).toBeNull();
    page.form.target_pron_id = '5';
    expect(page.targetGroup.variant.id).toBe(5);
  });

  it('shows retained association and retry when metadata is unavailable', async () => {
    const page = mountPage();
    getEntry.mockRejectedValueOnce(new Error('offline'));
    await page.loadEntry(42);
    await page.$nextTick();
    expect(wrapper.find('.record-entry-context').text()).toContain('已保留原词条关联');
    expect(wrapper.find('.record-entry-context').text()).toContain('保存草稿或提交不会取消关联');
    expect(wrapper.find('.entry-linker').exists()).toBe(false);
    await wrapper.find('.record-entry-context button').trigger('click');
    await page.$nextTick();
    expect(page.linkedEntryId).toBe(42);
    expect(page.selectedEntry.summary).toBe('走路');
  });

  it('shows the selected word outside the collapsed optional fields and allows cancellation', async () => {
    const page = mountPage();
    await page.loadEntry(42);
    await page.$nextTick();
    expect(page.optionalSections).toEqual([]);
    expect(wrapper.find('.record-entry-context').text()).toContain('这次录这个词');
    expect(wrapper.find('.record-entry-context').text()).toContain('走路');
    await wrapper.find('.record-entry-context button').trigger('click');
    expect(page.selectedEntry).toBeNull();
    expect(wrapper.find('.record-entry-context').exists()).toBe(false);
  });

  it('preserves restored fields and the user’s explicit expanded state when loading context', async () => {
    const page = mountPage();
    page.optionalSections = ['optional'];
    page.form.original_gloss = '我自己写的大意';
    page.form.rights_statement = '保留原来的授权说明';
    page.form.original_pronunciation = '原读音';
    await page.loadEntry(42);
    expect(page.optionalSections).toEqual(['optional']);
    expect(page.form).toMatchObject({
      original_gloss: '我自己写的大意', rights_statement: '保留原来的授权说明', original_pronunciation: '原读音',
    });
    expect(wrapper.find('.entry-linker').exists()).toBe(false);
  });
});
