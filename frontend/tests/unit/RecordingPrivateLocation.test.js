// Synthetic coordinates used by a stubbed device, never sampled from a person.
import { mount, flushPromises } from '@vue/test-utils';
import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';
import BaseButton from '@/components/BaseButton.vue';
import RecordingPrivateLocation from '@/components/RecordingPrivateLocation.vue';
import RecordingPlaceField from '@/components/RecordingPlaceField.vue';
import PrivatePlacePicker from '@/pages/recordings/components/PrivatePlacePicker.vue';
import rawRequest from '@/utils/rawRequest';
import RecordingDetail from '@/components/details/RecordingDetailBody.vue';
import { confirm } from '@/services/feedback';
import { deleteRecordingPrivateLocation, getRecordingPrivateLocation } from '@/services/recordingLocation';
import { resolveSessionUserId } from '@/services/session';

vi.mock('@/utils/rawRequest', () => ({ default: { get: vi.fn() } }));
vi.mock('@/services/feedback', async (importOriginal) => ({
  ...await importOriginal(), confirm: vi.fn(),
}));
vi.mock('@/services/recordingLocation', async (importOriginal) => ({
  ...await importOriginal(),
  deleteRecordingPrivateLocation: vi.fn(),
  getRecordingPrivateLocation: vi.fn(),
}));
vi.mock('@/services/session', async (importOriginal) => ({
  ...await importOriginal(), resolveSessionUserId: vi.fn(),
}));

const click = (wrapper, text) => wrapper.findAllComponents(BaseButton).find((button) => (
  button.props('text') === text
)).vm.$emit('click');

beforeEach(() => {
  vi.clearAllMocks();
  resolveSessionUserId.mockReturnValue(7);
});

describe('private recording coordinates', () => {
  it('does not request coordinates until the owner opens them, and clears them on confirmed deletion', async () => {
    const wrapper = mount(RecordingPrivateLocation, { props: { recordingId: 12, ownerId: 7 } });
    expect(getRecordingPrivateLocation).not.toHaveBeenCalled();
    getRecordingPrivateLocation.mockResolvedValueOnce({ latitude: -0.5, longitude: -0.25, crs: 'WGS84' });
    click(wrapper, '查看精确位置');
    await flushPromises();
    expect(getRecordingPrivateLocation).toHaveBeenCalledWith(12);
    expect(wrapper.text()).toContain('纬度 -0.5');
    confirm.mockResolvedValueOnce(false);
    click(wrapper, '撤销精确位置');
    await flushPromises();
    expect(deleteRecordingPrivateLocation).not.toHaveBeenCalled();
    confirm.mockResolvedValueOnce(true);
    click(wrapper, '撤销精确位置');
    await flushPromises();
    expect(deleteRecordingPrivateLocation).toHaveBeenCalledWith(12);
    expect(wrapper.text()).not.toContain('纬度 -0.5');
    expect(wrapper.text()).toContain('精确位置已撤销');
    wrapper.unmount();
  });

  it('neither fetches nor shows coordinates for a different session and preserves access failures', async () => {
    const wrapper = mount(RecordingPrivateLocation, { props: { recordingId: 12, ownerId: 7 } });
    resolveSessionUserId.mockReturnValueOnce(8);
    click(wrapper, '查看精确位置');
    expect(getRecordingPrivateLocation).not.toHaveBeenCalled();
    getRecordingPrivateLocation.mockRejectedValueOnce({ statusCode: 403 });
    click(wrapper, '查看精确位置');
    await flushPromises();
    expect(wrapper.text()).toContain('当前账号没有权限');
    getRecordingPrivateLocation.mockRejectedValueOnce({ statusCode: 404 });
    click(wrapper, '查看精确位置');
    await flushPromises();
    expect(wrapper.text()).toContain('没有可访问的精确位置');
    wrapper.unmount();
  });

  it('loads optional villages and natural villages only after explicit actions', async () => {
    rawRequest.get.mockResolvedValueOnce({ results: [{ id: 7, name: '示例镇', level: 'town' }] });
    const field = mount(RecordingPlaceField, { props: { placeId: 7 } });
    await flushPromises();
    expect(field.emitted('town')).toEqual([[7]]);
    const picker = mount(PrivatePlacePicker, { props: { townId: 7 } });
    expect(rawRequest.get).toHaveBeenCalledTimes(1);
    rawRequest.get.mockResolvedValueOnce({
      private_storage_enabled: true,
      results: [{
        id: 9, name: '甲村', level: 'village', has_children: true,
      }],
    });
    click(picker, '补充村或社区（选填）');
    await flushPromises();
    expect(rawRequest.get.mock.lastCall.slice(0, 2))
      .toEqual(['/recordings/local-places/', { town_id: 7 }]);
    rawRequest.get.mockResolvedValueOnce({
      private_storage_enabled: true,
      results: [{
        id: 11, name: '乙组', level: 'natural_village', town_id: 7, parent_id: 9,
      }],
    });
    click(picker, '自然村');
    await flushPromises();
    expect(picker.emitted('change')).toBeUndefined();
    expect(rawRequest.get.mock.lastCall.slice(0, 2))
      .toEqual(['/recordings/local-places/', { town_id: 7, parent_id: 9 }]);
    click(picker, '乙组');
    expect(picker.emitted('change')).toEqual([[{ id: 11, name: '甲村 · 乙组', townId: 7 }]]);
    picker.unmount();
    field.unmount();
  });

  it('shows a private village without requiring or fabricating coordinates', async () => {
    const wrapper = mount(RecordingPrivateLocation, { props: { recordingId: 12, ownerId: 7 } });
    getRecordingPrivateLocation.mockResolvedValueOnce({
      local_place_id: 99, local_place: { id: 99, full_name: '示例镇试验村东组' },
    });
    click(wrapper, '查看精确位置');
    await flushPromises();
    expect(wrapper.text()).toContain('示例镇试验村东组');
    expect(wrapper.text()).not.toMatch(/纬度|经度/u);
    click(wrapper, '隐藏精确位置');
    await flushPromises();
    expect(wrapper.text()).not.toContain('试验村');
    wrapper.unmount();
  });

  it('keeps public locality separate and only mounts private controls for the active owner', () => {
    const ctx = {
      discussionActive: true,
      recording: {
        recorder: { id: 7 },
        usage_dialect: { name: '城里话' },
        recorded_place: { name: '游洋镇', full_name: '莆田市仙游县游洋镇' },
      },
      sessionUserId: 8,
    };
    expect(RecordingDetail.data().recordedPlaceLabel).toBe('');
    expect(RecordingDetail.computed.showPrivateLocation.call(ctx)).toBe(false);
    ctx.sessionUserId = 7;
    expect(RecordingDetail.computed.showPrivateLocation.call(ctx)).toBe(true);
    ctx.discussionActive = false;
    expect(RecordingDetail.computed.showPrivateLocation.call(ctx)).toBe(false);
  });
});
