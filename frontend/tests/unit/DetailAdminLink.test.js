import { flushPromises, shallowMount } from '@vue/test-utils';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import EntryDetail from '@/components/details/EntryDetailBody.vue';
import RecordingDetail from '@/components/details/RecordingDetailBody.vue';
import { getEntry, getRecording, listRecordings } from '@/services/entryRecording';
import { hydrateAppSessionFromStorage } from '@/services/session';

vi.mock('@/services/entryRecording', async (original) => ({
  ...await original(), getEntry: vi.fn(), getRecording: vi.fn(), listRecordings: vi.fn(),
}));
vi.mock('@/const/urls', async (original) => ({
  ...await original(), BASE_URL: 'https://backend.example.test/box/',
}));

const button = 'button[aria-label="后台深度处理 ↗"]';
const queue = '/admin/guantou/usagesignalgroup/';
let account;
let wrapper;

function detail(component, route = {}) {
  wrapper = shallowMount(component, {
    props: { routeParams: { id: '12', ...route } },
    global: {
      stubs: {
        DetailAdminLink: false,
        PageShell: { template: '<main><slot /></main>' },
        BaseButton: {
          props: ['text'],
          emits: ['click'],
          template: '<button :aria-label="text" @click="$emit(\'click\')">{{ text }}</button>',
        },
      },
    },
  });
}

beforeEach(() => {
  account = { token: 'first', id: 4 };
  vi.stubGlobal('uni', { getStorageSync: (key) => account[key] });
  hydrateAppSessionFromStorage();
  vi.spyOn(window, 'open').mockImplementation(() => null);
  listRecordings.mockResolvedValue({ results: [] });
});

afterEach(() => {
  wrapper?.unmount();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe.each([
  ['entry', EntryDetail, getEntry, 'recording'],
  ['recording', RecordingDetail, getRecording, 'entry'],
])('%s admin access in shared detail bodies', (kind, component, get, other) => {
  const change = `/admin/guantou/${kind}/12/change/`;
  const filtered = `${queue}?${kind}_id=12`;
  const row = { id: 12, visibility: true, admin_url: change };

  it.each([change, filtered])('opens the exact server target %s without sharing it', async (path) => {
    get.mockResolvedValueOnce({ ...row, admin_url: path });
    detail(component);
    expect(wrapper.find(button).exists()).toBe(false);
    await flushPromises();
    await wrapper.get(button).trigger('click');
    const expected = `https://backend.example.test/box${path}`;
    expect(window.open).toHaveBeenCalledWith(expected, '_blank', 'noopener,noreferrer');
    const message = wrapper.vm.shareAppMessage();
    expect(message.path).toContain('id=12');
    expect(JSON.stringify(message)).not.toContain('/admin/');
    await wrapper.setProps({ routeActive: false });
    expect(wrapper.find(button).exists()).toBe(false);
  });

  it.each([
    '', undefined, [change], `https://other.invalid${change}`, `/${change}`,
    `/admin/guantou/${other}/12/change/`, `/admin/guantou/${kind}/13/change/`,
    `${queue}?${other}_id=12`, `${queue}?${kind}_id=13`, `${filtered}&closed=1`,
    `${filtered}#fragment`, `${change}?next=/`, queue,
  ].map((path) => [path]))('rejects an unauthorized or invalid target %j', async (path) => {
    get.mockResolvedValueOnce({ ...row, admin_url: path });
    detail(component);
    await flushPromises();
    expect(wrapper.find(button).exists()).toBe(false);
    expect(window.open).not.toHaveBeenCalled();
  });

  it.each([{}, { token: 'previous', id: 7 }])('does not reuse a response after a login change from %j', async (before) => {
    account = before;
    get.mockResolvedValueOnce(row);
    detail(component);
    account = { token: 'other', id: 7 };
    await flushPromises();
    expect(wrapper.find(button).exists()).toBe(false);
  });

  it.each([{ id: '13' }, { id: '012' }, { id: 12, share_kind: kind }])('hides on a route change to %j', async (routeParams) => {
    get.mockResolvedValueOnce(row);
    detail(component);
    await flushPromises();
    expect(wrapper.find(button).exists()).toBe(true);
    await wrapper.setProps({ routeParams });
    expect(wrapper.find(button).exists()).toBe(false);
  });

  it('checks the current session again on click before a cross-tab logout rerenders', async () => {
    get.mockResolvedValueOnce(row);
    detail(component);
    await flushPromises();
    account = {};
    await wrapper.get(button).trigger('click');
    expect(window.open).not.toHaveBeenCalled();
    hydrateAppSessionFromStorage();
    await flushPromises();
    expect(wrapper.find(button).exists()).toBe(false);
  });

  it('revoking access wins over a late earlier response for the same record', async () => {
    const late = Promise.withResolvers();
    get.mockResolvedValueOnce(row)
      .mockReturnValueOnce(late.promise)
      .mockResolvedValueOnce({ id: 12 });
    detail(component);
    await flushPromises();
    expect(wrapper.find(button).exists()).toBe(true);
    const pending = wrapper.vm.load();
    await flushPromises();
    expect(wrapper.find(button).exists()).toBe(false);
    await wrapper.vm.load();
    late.resolve(row);
    await pending;
    await flushPromises();
    expect(wrapper.find(button).exists()).toBe(false);
  });

  it('rereads the detail after a same-account startup renewal, ignoring the earlier response', async () => {
    const late = Promise.withResolvers();
    get.mockReturnValueOnce(late.promise).mockResolvedValueOnce({ ...row, admin_url: filtered });
    detail(component);
    account.token = 'renewed';
    hydrateAppSessionFromStorage({ userInfo: { id: account.id } });
    await flushPromises();
    await wrapper.get(button).trigger('click');
    expect(window.open.mock.calls[0][0]).toBe(`https://backend.example.test/box${filtered}`);
    late.resolve(row);
    await flushPromises();
    await wrapper.get(button).trigger('click');
    expect(window.open.mock.calls[1][0]).toBe(`https://backend.example.test/box${filtered}`);
  });
});
