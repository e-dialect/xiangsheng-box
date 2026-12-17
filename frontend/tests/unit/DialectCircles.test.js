import { flushPromises, mount } from '@vue/test-utils';
import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';

import CircleDetails from '@/pages/circles/details.vue';
import CircleIndex from '@/pages/circles/index.vue';
import { productProfile } from '@/services/productProfile';
import { createUsageAttestation } from '@/services/entryRecording';
import { notify } from '@/services/feedback';
import { requireAuth } from '@/services/authGuard';
import {
  getCircle, joinCircle, listCircleRecordings, listCircles, resolveDialect,
} from '@/services/guantou';

vi.mock('@/services/guantou', () => ({
  getCircle: vi.fn(),
  joinCircle: vi.fn(),
  leaveCircle: vi.fn(),
  listCircleRecordings: vi.fn(),
  listCircles: vi.fn(),
  resolveDialect: vi.fn(),
}));
vi.mock('@/services/entryRecording', async (original) => ({
  ...await original(), createUsageAttestation: vi.fn(),
}));
vi.mock('@/services/feedback', () => ({ notify: vi.fn(), notifySuccess: vi.fn() }));
vi.mock('@/services/capabilities', () => ({
  ensureCapability: () => true, CAPABILITIES: { USAGE_ATTESTATION: 'usage_attestation' },
}));
vi.mock('@/services/authGuard', () => ({ requireAuth: vi.fn(() => true) }));

const circle = {
  id: 4,
  name: '闽语圈',
  description: '一起记录闽语乡音',
  dialect: { id: 2, name: '闽语' },
  is_member: false,
  member_count: 3,
  recording_count: 8,
};

function stubs() {
  return {
    BaseButton: { template: '<button><slot /></button>' },
    BaseLoading: true,
    BaseField: true,
    EntryRecordingCard: true,
    EmptyState: true,
    PageShell: { template: '<main><slot /></main>' },
  };
}

describe('dialect circles', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    getCircle.mockResolvedValue(circle);
    joinCircle.mockResolvedValue({ changed: true, is_member: true, member_count: 4 });
    listCircles.mockResolvedValue({ results: [circle] });
    listCircleRecordings.mockResolvedValue({ results: [], next: null });
    requireAuth.mockReturnValue(true);
    globalThis.uni = { navigateTo: vi.fn(), getStorageSync: vi.fn(() => 'circle-test') };
  });

  it('opens the selected circle before exposing its membership action', async () => {
    const wrapper = mount(CircleIndex, { global: { stubs: stubs() } });
    await wrapper.vm.refresh();
    await wrapper.get('[aria-label="查看圈子：闽语圈"]').trigger('tap');
    expect(uni.navigateTo).toHaveBeenCalledWith({ url: '/pages/circles/details?id=4' });
    expect(joinCircle).not.toHaveBeenCalled();
    expect(circle.is_member).toBe(false);
  });

  it.each([
    ['pxm', '闽.莆仙'],
    ['sample-region', '示例.地方话'],
  ])('opens the %s station root before applying any personal feed filter', async (key, dialectCode) => {
    const prior = { ...productProfile };
    const values = new Map([
      ['token', 'test'], ['id', 7], [`listen-scope:${key}:7`, { id: 3, name: '上游' }],
    ]);
    const dialect = { id: 70, name: '江口' };
    const user = { primary_dialect: dialect };
    vi.stubGlobal('getApp', () => ({ globalData: { userInfo: user } }));
    uni.getStorageSync = (key) => values.get(key);
    uni.redirectTo = vi.fn();
    const root = {
      ...circle, name: '莆仙话圈', dialect: { id: 2, name: '莆仙话' }, member_count: 0,
    };
    listCircles.mockResolvedValue({ results: [root] });
    getCircle.mockResolvedValue(root);
    listCircleRecordings.mockResolvedValue({
      results: [{ id: 10, usage_dialect: dialect }, { id: 11, usage_dialect: { name: '枫亭' } }],
    });
    try {
      Object.assign(productProfile, { key, default_dialect: dialectCode });
      const wrapper = mount(CircleIndex, { global: { stubs: stubs() } });
      await CircleIndex.onLoad.call(wrapper.vm);
      expect(listCircles).toHaveBeenCalledWith({ station_root: true, page_size: 1 }, true);
      expect(uni.redirectTo).toHaveBeenCalledWith({ url: '/pages/circles/details?id=4' });

      const detail = mount(CircleDetails, { global: { stubs: stubs() } });
      CircleDetails.onLoad.call(detail.vm, { id: root.id });
      await flushPromises();
      expect(listCircleRecordings).toHaveBeenCalledWith(root.id, { page: 1, page_size: 12 });
      expect(detail.vm.recordings.map((item) => item.usage_dialect.name)).toEqual(['江口', '枫亭']);
      expect(detail.text()).not.toContain('0 位成员');
      expect(detail.findAllComponents({ name: 'EntryRecordingCard' }).map((row) => row.props('circleRow')))
        .toEqual([true, true]);
      expect(joinCircle).not.toHaveBeenCalled();
      expect(user.primary_dialect).toBe(dialect);
      detail.vm.openDirectory();
      expect(uni.navigateTo).toHaveBeenCalledWith({ url: '/pages/circles/index?view=all' });
      listCircles.mockClear();
      await CircleIndex.onLoad.call(wrapper.vm, { view: 'all' });
      await flushPromises();
      expect(listCircles).toHaveBeenCalledWith({ page: 1, search: '' }, true);
      detail.unmount();
      wrapper.unmount();
    } finally {
      vi.unstubAllGlobals();
      Object.assign(productProfile, prior);
    }
  });

  it('opens the same broad circle for a Puxian account on the shared client', async () => {
    const prior = productProfile.key;
    productProfile.key = 'box';
    const dialect = { id: 100, name: '江口', qualified_code: '闽.莆仙.莆田.江口' };
    vi.stubGlobal('getApp', () => ({
      globalData: { userInfo: { id: 10, primary_dialect: dialect } },
    }));
    uni.getStorageSync = (key) => ({ token: 'credential', id: 10 }[key]);
    uni.redirectTo = vi.fn();
    resolveDialect.mockResolvedValueOnce({ id: 23, name: '莆仙话' });
    const wrapper = mount(CircleIndex, { global: { stubs: stubs() } });
    try {
      await CircleIndex.onLoad.call(wrapper.vm);
      expect(resolveDialect).toHaveBeenCalledWith('闽.莆仙');
      expect(listCircles).toHaveBeenCalledWith({ dialect_id: 23, page_size: 1 }, true);
      expect(joinCircle).not.toHaveBeenCalled();
    } finally {
      wrapper.unmount();
      vi.unstubAllGlobals();
      productProfile.key = prior;
    }
  });

  it('switches directly between public divisions with the real circle IDs', async () => {
    uni.redirectTo = vi.fn();
    const detail = mount(CircleDetails, { global: { stubs: stubs() } });
    const navigation = {
      root_id: 2,
      divisions: [{ id: 4, name: '洋面大片' }, { id: 13, name: '下路大片' }],
    };
    await detail.setData({ loadingCircle: false, circle: { ...circle, navigation } });
    expect(detail.vm.divisions.map((item) => item.name)).toEqual(['全部', '洋面', '下路']);
    detail.vm.switchCircle(4);
    expect(uni.redirectTo).not.toHaveBeenCalled();
    detail.vm.switchCircle(13);
    expect(uni.redirectTo).toHaveBeenCalledWith({ url: '/pages/circles/details?id=13' });
    expect(joinCircle).not.toHaveBeenCalled();
    detail.unmount();
  });

  it('routes to membership and does not load recordings in that view', async () => {
    const wrapper = mount(CircleDetails, { global: { stubs: stubs() } });
    CircleDetails.onLoad.call(wrapper.vm, { id: 4, view: 'membership' });
    await flushPromises();
    expect(listCircleRecordings).not.toHaveBeenCalled();
    await wrapper.vm.toggleMembership();
    expect(joinCircle).toHaveBeenCalledWith(4);
    expect(wrapper.vm.circle.is_member).toBe(true);
  });

  it('opens recording creation with the circle dialect preselected', async () => {
    const wrapper = mount(CircleDetails, { global: { stubs: stubs() } });
    wrapper.vm.circleId = 4;
    await wrapper.vm.loadCircle();

    wrapper.vm.recordHere();

    expect(requireAuth).toHaveBeenCalledWith('record_recording', {
      page: 'circle_detail',
      circleId: 4,
      dialectId: 2,
    });
    expect(uni.navigateTo).toHaveBeenCalledWith({
      url: '/pages/recordings/create?dialect_id=2&circle_id=4',
    });
  });

  it('guards, retries and serializes local attestations per account', async () => {
    const wrapper = mount(CircleDetails, { global: { stubs: stubs() } });
    wrapper.vm.circleId = 4;
    const payload = { entryId: 11, dialectId: 2 };
    const recording = { entry_links: [{ entry: { id: 11 } }], usage_dialect: { id: 2 } };
    requireAuth.mockReturnValueOnce(false);
    await wrapper.vm.attest(payload);
    expect(createUsageAttestation).not.toHaveBeenCalled();
    createUsageAttestation.mockRejectedValueOnce(new Error('网络错误'));
    await wrapper.vm.attest(payload);
    expect(notify).toHaveBeenCalledWith({ title: '网络错误' });
    const pending = wrapper.vm.attest(payload);
    await wrapper.vm.attest(payload);
    await pending;
    expect(createUsageAttestation).toHaveBeenCalledTimes(2);
    expect(wrapper.vm.isAttested(recording)).toBe(true);
    uni.getStorageSync.mockReturnValue('other');
    CircleDetails.onShow.call(wrapper.vm);
    expect(wrapper.vm.isAttested(recording)).toBe(false);
  });

  it('keeps circle context visible when only recordings fail to load', async () => {
    listCircleRecordings.mockRejectedValueOnce(new Error('录音服务繁忙'));
    const wrapper = mount(CircleDetails, { global: { stubs: stubs() } });
    wrapper.vm.circleId = 4;

    await wrapper.vm.loadCircle();

    expect(wrapper.vm.circle).toEqual(circle);
    expect(wrapper.vm.error).toBe('');
    expect(wrapper.vm.recordingsError).toBe('录音服务繁忙');
    expect(wrapper.vm.loadingRecordings).toBe(false);
  });
});
