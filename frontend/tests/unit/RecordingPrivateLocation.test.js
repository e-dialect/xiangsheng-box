// Synthetic coordinates used by a stubbed device, never sampled from a person.
import { mount, flushPromises } from '@vue/test-utils';
import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';
import BaseButton from '@/components/BaseButton.vue';
import RecordingPrivateLocation from '@/components/RecordingPrivateLocation.vue';
import RecordingDetail from '@/pages/recordings/details.vue';
import { confirm } from '@/services/feedback';
import { deleteRecordingPrivateLocation, getRecordingPrivateLocation } from '@/services/recordingLocation';
import { resolveSessionUserId } from '@/services/session';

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
    expect(RecordingDetail.computed.recordedPlaceLabel.call(ctx)).toBe('莆田市仙游县游洋镇');
    expect(RecordingDetail.computed.showPrivateLocation.call(ctx)).toBe(false);
    ctx.sessionUserId = 7;
    expect(RecordingDetail.computed.showPrivateLocation.call(ctx)).toBe(true);
    ctx.discussionActive = false;
    expect(RecordingDetail.computed.showPrivateLocation.call(ctx)).toBe(false);
    expect(RecordingDetail.computed.recordedPlaceLabel.call({ recording: { usage_dialect: ctx.recording.usage_dialect } })).toBe('');
  });
});
