import { flushPromises, shallowMount } from '@vue/test-utils';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import HeritagePage from '@/pages/heritage/index.vue';
import { heritage, signedIn } from '@/services/heritage';
import { request } from '@/utils/httpClient';
import { stationActionEnabled } from '@/services/capabilities';
import { fallbackProductProfile, productProfile } from '@/services/productProfile';

vi.mock('@/services/heritage', () => ({
  heritage: vi.fn(), signedIn: vi.fn(),
}));
vi.mock('@/utils/httpClient', async (original) => ({ ...await original(), request: vi.fn() }));
vi.mock('@/services/capabilities', () => ({
  observeStationActions: () => vi.fn(),
  stationActionEnabled: vi.fn(() => true),
  refreshStationActionOnDenial: vi.fn(),
}));
vi.mock('@/services/platform', async (original) => ({
  ...await original(), isH5Runtime: () => true, isWechatMiniProgram: () => false,
}));

let page;
let storage;
const bearer = (id) => `jwt.${window.btoa(JSON.stringify({ id }))}.sig`;
async function open(section) {
  page = shallowMount(HeritagePage, { global: { renderStubDefaultSlot: true } });
  HeritagePage.onLoad.call(page.vm, { section });
  HeritagePage.onShow.call(page.vm);
  await flushPromises();
  return page.vm;
}

beforeEach(() => {
  vi.clearAllMocks();
  storage = {};
  vi.stubGlobal('uni', { navigateTo: vi.fn(), getStorageSync: (key) => storage[key] });
  stationActionEnabled.mockReturnValue(true);
  Object.assign(productProfile, fallbackProductProfile('pxm.test.example.invalid'));
});

afterEach(() => {
  if (page) {
    HeritagePage.onUnload.call(page.vm);
    page.unmount();
    page = null;
  }
  vi.unstubAllGlobals();
  Object.assign(productProfile, fallbackProductProfile());
});

describe('PXM tools directory', () => {
  it('groups local tools, preserves configured actions and deep-links to the chosen task', async () => {
    const vm = await open('tools');
    const items = () => vm.toolGroups.flatMap((group) => group.items);
    const get = (label) => items().find((item) => item.label === label);
    expect(vm.openGroup).toBe('查词与日用');
    expect(vm.toolGroups.map((group) => group.title)).toEqual([
      '查词与日用', '听音与读音', '练习与自测', '乡土文章',
    ]);
    expect(get('语音合成')).toBeTruthy();
    expect(get('水平自测')).toBeTruthy();
    expect(get('读乡土文章')).toBeTruthy();
    vm.openTool(get('亲属称谓'));
    expect(uni.navigateTo).toHaveBeenLastCalledWith({
      url: '/pages/tools/local?dialect=%E9%97%BD.%E8%8E%86%E4%BB%99&tool=kinship',
    });
    vm.openTool(get('语音识别'));
    expect(uni.navigateTo).toHaveBeenLastCalledWith({ url: '/pages/tools/translate?mode=puxian' });
    vm.openTool(get('测测我的口音'));
    expect(uni.navigateTo).toHaveBeenLastCalledWith({ url: '/pages/tools/accents?tab=quiz' });
    productProfile.enabled_tools = ['pinyin'];
    expect(get('亲属称谓')).toBeUndefined();
    expect(get('聪明花开')).toBeUndefined();
    expect(get('拼音方案')).toBeTruthy();
    vm.openSection('corrections');
    expect(uni.navigateTo).toHaveBeenLastCalledWith({
      url: '/pages/heritage/index?section=corrections',
    });
    expect(heritage).not.toHaveBeenCalled();
  });

  it('omits closed article and test features', async () => {
    stationActionEnabled.mockReturnValue(false);
    const vm = await open('tools');
    const labels = vm.toolGroups.flatMap((group) => group.items.map(({ label }) => label));
    expect(labels).not.toContain('水平自测');
    expect(labels).not.toContain('读乡土文章');
    expect(labels).not.toContain('写文章');
  });
});

describe('personal corrections', () => {
  it('discards a late submission after logging out and back into the same account', async () => {
    Object.assign(storage, { id: '7', token: bearer('7') });
    signedIn.mockReturnValue(true);
    const vm = await open('correct');
    vm.suggestion = { writing: '原草稿', body: '说明', reason: '' };
    let finish;
    request.mockImplementationOnce(() => new Promise((resolve) => { finish = resolve; }));
    const pending = vm.correct();
    expect(vm.posting).toBe(true);
    storage.id = '8';
    window.dispatchEvent(new StorageEvent('storage', { key: 'id' }));
    expect(vm.suggestion.writing).toBe('');
    expect(vm.posting).toBe(false);
    storage.id = '7';
    window.dispatchEvent(new StorageEvent('storage', { key: 'id' }));
    vm.suggestion.writing = '新草稿';
    finish({});
    await pending;
    expect(vm.suggestion.writing).toBe('新草稿');
    expect(uni.navigateTo).not.toHaveBeenCalled();
  });

  it('loads every status from the owner endpoint and clears old rows on an account change', async () => {
    const vm = await open('corrections');
    expect(request).not.toHaveBeenCalled();
    expect(page.text()).not.toContain('某个词');
    vm.signInForHistory();
    expect(signedIn).toHaveBeenCalledWith('corrections');
    Object.assign(storage, { id: '7', token: bearer('7') });
    const records = ['旧站记录', '待复核', '采纳', '退回'].map((status, id) => (
      {
        id, writing: '某个词', body: '我的说明', status,
      }
    ));
    request.mockResolvedValueOnce({ results: records, next: 'page2' });
    vm.syncHistory();
    await flushPromises();
    expect(vm.items).toEqual(records);
    expect(vm.more).toBe(true);
    expect(request).toHaveBeenCalledWith(
      'GET',
      '/heritage/corrections/',
      { page: 1 },
      expect.objectContaining({ authIntent: { action: 'resume_page', context: { section: 'corrections' } } }),
    );
    let finish;
    request.mockImplementationOnce(() => new Promise((resolve) => { finish = resolve; }));
    const pending = vm.load(2);
    storage.token = bearer('8');
    window.dispatchEvent(new StorageEvent('storage', { key: 'token' }));
    expect(vm.items).toEqual([]);
    expect(vm.historyOwner).toBe('');
    expect(request).toHaveBeenCalledTimes(2);
    storage.id = '8';
    request.mockResolvedValueOnce({ results: [], next: null });
    vm.syncHistory();
    await flushPromises();
    finish({ results: records, next: false });
    await pending;
    expect(vm.items).toEqual([]);
    expect(vm.more).toBe(false);
    expect(vm.historyOwner).toBe('8');
  });
});
