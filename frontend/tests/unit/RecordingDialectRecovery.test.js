import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';
import { flushPromises, shallowMount } from '@vue/test-utils';

vi.mock('@/services/guantou', () => ({ listAllDialects: vi.fn() }));
const { hydrateAppSessionFromStorage } = await import('@/services/session');
const { listAllDialects } = await import('@/services/guantou');
const RecordingCreate = (await import('@/pages/recordings/create.vue')).default;
const catalog = [
  { id: 2, name: '莆仙语', qualified_code: '闽.莆仙' },
  { id: 3, name: '城里', qualified_code: '闽.莆仙.莆田.城里' },
];
function pageContext() {
  return {
    ...RecordingCreate.data(),
    ...RecordingCreate.methods,
    primaryDialect: { id: 2 },
  };
}

describe('recording region catalog recovery', () => {
  beforeEach(() => {
    vi.resetAllMocks();
    vi.stubGlobal('getApp', () => ({ globalData: { userInfo: {} } }));
  });

  it('retries a failed initial request without losing the contribution', async () => {
    listAllDialects.mockRejectedValueOnce(new Error('offline')).mockResolvedValue(catalog);
    const page = pageContext();
    await page.loadDialects();
    expect(page.dialectsError).toContain('请重试');
    expect(page.dialectsLoading).toBe(false);
    page.audio = { path: 'blob:recording' };
    page.form.original_gloss = '日常问候';
    page.selectedEntry = { id: 17 };
    const before = { ...page.form };
    await page.loadDialects();
    expect(page.dialects).toEqual(catalog);
    expect(page.dialectsError).toBe('');
    expect(page.form).toEqual({ ...before, usage_dialect_id: 2 });
    expect(page.audio.path).toBe('blob:recording');
    expect(page.selectedEntry).toEqual({ id: 17 });
  });

  it('preserves a restored or manually selected region through failure and recovery', async () => {
    listAllDialects.mockRejectedValueOnce(new Error('offline')).mockResolvedValue(catalog);
    const page = pageContext();
    page.form.usage_dialect_id = 3;
    page.dialects = catalog;
    await page.loadDialects();
    expect(page.form.usage_dialect_id).toBe(3);
    expect(page.dialects).toEqual(catalog);
    await page.loadDialects();
    expect(page.form.usage_dialect_id).toBe(3);
  });

  it.each([null, 2])('preserves a manual choice while loading requested region %s', async (requested) => {
    let resolve;
    listAllDialects.mockReturnValue(new Promise((done) => { resolve = done; }));
    const page = pageContext();
    page.circleDialectId = requested;
    const pending = page.loadDialects();
    await page.loadDialects();
    expect(listAllDialects).toHaveBeenCalledTimes(1);
    expect(page.dialectsLoading).toBe(true);
    page.onDialectChange({ value: 3 });
    resolve(catalog);
    await pending;
    expect(page.form.usage_dialect_id).toBe(3);
    expect(page.dialectsLoading).toBe(false);
  });

  it('still applies the profile default on the initial successful load', async () => {
    listAllDialects.mockResolvedValue(catalog);
    const page = pageContext();
    await page.loadDialects();
    expect(page.form.usage_dialect_id).toBe(2);
  });

  it('uses only a matching profile dialect from the station catalogue', async () => {
    listAllDialects.mockResolvedValue([{ id: 2, qualified_code: '其他.甲' }]);
    const page = pageContext();
    page.primaryDialect = { id: 9 };
    await page.loadDialects();
    expect(page.form.usage_dialect_id).toBe('');
    page.primaryDialect = { id: 2, qualified_code: '闽.莆仙' };
    page.applyDefaultDialect();
    expect(page.form.usage_dialect_id).toBe('');
    expect(page.dialectAvailable()).toBe(false);
  });

  it('uses a late owner-matched profile, preserving venue, coordinates and manual choices', async () => {
    const state = { id: '4' };
    const account = new Map([['id', '4'], ['token', 'test']]);
    vi.stubGlobal('getApp', () => ({ globalData: state }));
    vi.stubGlobal('uni', {
      getStorageSync: (key) => account.get(key), navigateTo: vi.fn(),
    });
    const wrapper = shallowMount(RecordingCreate, { global: { renderStubDefaultSlot: true } });
    try {
      await wrapper.setData({ ownerScope: 'user:4', dialects: catalog });
      expect(wrapper.vm.form.usage_dialect_id).toBe('');
      state.userInfo = { id: 5, primary_dialect: { id: 3 } };
      hydrateAppSessionFromStorage(state);
      await flushPromises();
      expect(wrapper.vm.form.usage_dialect_id).toBe('');
      state.userInfo = { id: 4, primary_dialect: { id: 2 } };
      hydrateAppSessionFromStorage(state);
      await flushPromises();
      expect(wrapper.vm.form.usage_dialect_id).toBe(2);
      expect(wrapper.vm.form.recorded_place_id).toBeNull();
      expect(wrapper.vm.privateLocation).toBeNull();
      wrapper.vm.onDialectChange({ value: 2 });
      state.userInfo = { id: 4, primary_dialect: { id: 3 } };
      hydrateAppSessionFromStorage(state);
      await flushPromises();
      expect(wrapper.vm.form.usage_dialect_id).toBe(2);
      account.set('id', '5');
      state.id = 5;
      state.userInfo = { id: 5, primary_dialect: { id: 3 } };
      hydrateAppSessionFromStorage(state);
      await flushPromises();
      expect(wrapper.vm.form.usage_dialect_id).toBe('');
      expect(wrapper.vm.ownerScope).toBe('');
      expect(uni.navigateTo).not.toHaveBeenCalled();
      RecordingCreate.onShow.call(wrapper.vm);
      expect(uni.navigateTo).toHaveBeenCalledOnce();
    } finally {
      wrapper.unmount();
      vi.unstubAllGlobals();
    }
  });

  it('requires a current local match before suggesting a profile dialect', async () => {
    const page = pageContext();
    page.draftReady = true;
    page.draftId = 'saved';
    page.form.usage_dialect_id = 17;
    const suggestion = () => RecordingCreate.computed.suggestedDialect.call(page);
    expect(page.dialectAvailable()).toBe(false);
    expect(suggestion()).toBeNull();
    page.dialects = [{ id: 2, qualified_code: '甲.乙' }];
    page.primaryDialect = { id: 2, qualified_code: '丙.丁' };
    expect(suggestion()).toBeNull();
    page.primaryDialect = { id: 2, qualified_code: '甲.乙' };
    expect(suggestion()).toEqual(page.dialects[0]);
    expect(page.form.usage_dialect_id).toBe(17);
    page.onDialectChange({ value: 2 });
    expect(page.dialectAvailable()).toBe(true);
    expect(suggestion()).toBeNull();
  });

  it.each([
    [7, '甲.乙', 2],
    [7, '丙.丁', null],
    [8, '甲.乙', null],
  ])('uses only a verified shortcut inside the picker for account %s and code %s', async (id, code, expected) => {
    const userInfo = { id, primary_dialect: { id: 2, qualified_code: code } };
    const state = { userInfo };
    vi.stubGlobal('getApp', () => ({ globalData: state }));
    vi.stubGlobal('uni', {
      getStorageSync: (key) => ({ id: '7', token: 'test' }[key]),
    });
    hydrateAppSessionFromStorage(state);
    const wrapper = shallowMount(RecordingCreate, {
      global: { renderStubDefaultSlot: true, stubs: { DialectSelector: false } },
    });
    try {
      await wrapper.setData({
        ownerScope: 'user:7',
        dialects: [{ id: 2, name: '乙', qualified_code: '甲.乙' }],
        dialectPickerVisible: true,
      });
      const picker = wrapper.findComponent({ name: 'DialectSelector' });
      expect(picker.vm.resolvedDefaultDialect?.id ?? null).toBe(expected);
      expect(wrapper.vm.form.usage_dialect_id).toBe('');
    } finally {
      wrapper.unmount();
      vi.unstubAllGlobals();
    }
  });

  it('ignores another account’s preference and refuses confirmation after switching owners', () => {
    const page = pageContext();
    page.ownerScope = 'user:7';
    const userInfo = { id: 8, primary_dialect: catalog[0] };
    vi.stubGlobal('getApp', () => ({ globalData: { userInfo } }));
    expect(RecordingCreate.computed.primaryDialect.call(page)).toBeNull();
    page.suggestedDialect = catalog[0];
    vi.stubGlobal('uni', { getStorageSync: () => '8' });
    page.confirmPreferredDialect();
    expect(page.form.usage_dialect_id).toBe('');
  });

  it('offers recovery for an empty catalog instead of a silent dead end', async () => {
    listAllDialects.mockResolvedValue([]);
    const page = pageContext();
    await page.loadDialects();
    expect(page.dialectsError).toContain('地区列表暂时无法读取');
    expect(page.dialectsLoading).toBe(false);
  });

  it('renders a working retry action beside the required region step', async () => {
    listAllDialects.mockResolvedValue(catalog);
    const wrapper = shallowMount(RecordingCreate, {
      global: { renderStubDefaultSlot: true },
    });
    await wrapper.setData({ dialectsError: '地区列表暂时无法读取，请重试。' });
    const retry = wrapper.findComponent({ name: 'EmptyState' });
    expect(retry.exists()).toBe(true);
    expect(retry.props('actionText')).toBe('重新加载地区');
    retry.vm.$emit('action');
    await vi.waitFor(() => expect(wrapper.vm.dialects).toEqual(catalog));
    expect(wrapper.vm.dialectsError).toBe('');
    wrapper.unmount();
  });
});
