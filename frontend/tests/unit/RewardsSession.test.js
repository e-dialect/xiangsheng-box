import { flushPromises, shallowMount } from '@vue/test-utils';
import {
  afterEach, beforeEach, expect, it, vi,
} from 'vitest';
import Rewards from '@/pages/heritage/rewards.vue';
import { cancelConfirmation, confirm, notifySuccess } from '@/services/feedback';
import { resolveAuthDestination } from '@/services/authJourney';
import { hydrateAppSessionFromStorage } from '@/services/session';
import { request } from '@/utils/httpClient';

vi.mock('@/services/feedback', async (original) => ({
  ...await original(), confirm: vi.fn(), cancelConfirmation: vi.fn(), notifySuccess: vi.fn(),
}));
vi.mock('@/utils/httpClient', async (original) => ({ ...await original(), request: vi.fn() }));

const product = {
  id: 3, name: '礼物', points: 20, quantity: 2,
};
const account = (balance) => ({ balance, products: [{ ...product }], orders: [] });
const bearer = (id) => `header.${window.btoa(JSON.stringify({ id }))}.sig`;
let storage;
let wrapper;
function later() {
  let resolve;
  let reject;
  const promise = new Promise((yes, no) => { resolve = yes; reject = no; });
  return { promise, resolve, reject };
}
function write(key, value) {
  storage[key] = value;
  window.dispatchEvent(new StorageEvent('storage', { key }));
}
async function open(history = false) {
  wrapper = shallowMount(Rewards);
  Rewards.onLoad.call(wrapper.vm, history ? { mode: 'history' } : {});
  Rewards.onShow.call(wrapper.vm);
  await flushPromises();
  return wrapper.vm;
}
const posts = () => request.mock.calls.filter(([method]) => method === 'POST');

beforeEach(() => {
  vi.resetAllMocks();
  storage = { id: '7', token: bearer('7') };
  vi.stubGlobal('uni', { getStorageSync: (key) => storage[key] });
});
afterEach(() => {
  if (wrapper) {
    Rewards.onUnload.call(wrapper.vm);
    wrapper.unmount();
    wrapper = null;
  }
  vi.unstubAllGlobals();
});

it.each(['id', 'token'])('clears the old history when %s changes first, ignoring late pages', async (first) => {
  request.mockResolvedValueOnce(account(80)).mockResolvedValueOnce({
    results: [{ id: 1, reason: 'A 的记录' }], next: 'p2',
  });
  const vm = await open(true);
  expect(vm.account.balance).toBe(80);
  expect(vm.events[0].reason).toBe('A 的记录');
  const old = later();
  request.mockReturnValueOnce(old.promise);
  const pending = vm.load(2);
  const oldOptions = request.mock.lastCall[3];
  write(first, first === 'id' ? '8' : bearer('8'));
  expect(vm.owner).toBe('');
  expect(vm.account).toBe(null);
  expect(vm.events).toEqual([]);
  expect(oldOptions.canPresent()).toBe(false);
  expect(request).toHaveBeenCalledTimes(3);
  request.mockResolvedValueOnce(account(30)).mockResolvedValueOnce({ results: [], next: null });
  write(first === 'id' ? 'token' : 'id', first === 'id' ? bearer('8') : '8');
  await flushPromises();
  old.resolve({ results: [{ id: 5, reason: 'A 的迟到记录' }], next: true });
  await pending;
  expect(vm.owner).toBe('8');
  expect(vm.account.balance).toBe(30);
  expect(vm.events).toEqual([]);
  expect(vm.more).toBe(false);
  expect(resolveAuthDestination({
    ...oldOptions.authIntent, trail: [{ path: '/pages/heritage/rewards', params: { mode: 'history' } }],
  }).url).toBe('/pages/heritage/rewards?mode=history');
});

it('cancels the old confirmation on a reactive account change and ignores its delayed answer', async () => {
  request.mockResolvedValueOnce(account(80));
  const vm = await open();
  const confirmation = later();
  confirm.mockReturnValueOnce(confirmation.promise);
  const pending = vm.redeem(vm.account.products[0]);
  const confirmationOwner = confirm.mock.lastCall[0].owner;
  expect(confirmationOwner).toBeTruthy();
  cancelConfirmation.mockClear();
  Object.assign(storage, { id: '8', token: bearer('8') });
  request.mockResolvedValueOnce(account(40));
  hydrateAppSessionFromStorage();
  await flushPromises();
  expect(cancelConfirmation.mock.calls.some(([owner]) => owner === confirmationOwner)).toBe(true);
  confirmation.resolve(true);
  await pending;
  expect(posts()).toEqual([]);
  expect(vm.account.balance).toBe(40);
  expect(vm.busy).toBe(false);
});

it('drops an earlier account response after a switch and never interprets it as a new exchange', async () => {
  request.mockResolvedValueOnce(account(80));
  const vm = await open();
  const order = later();
  request.mockReturnValueOnce(order.promise);
  confirm.mockResolvedValueOnce(true);
  const pending = vm.redeem(vm.account.products[0]);
  await flushPromises();
  expect(posts()).toHaveLength(1);
  const options = posts()[0][3];
  expect(options.authIntent).toEqual({ action: 'resume_page', context: { section: 'rewards' } });
  write('id', '8');
  request.mockResolvedValueOnce(account(99));
  write('token', bearer('8'));
  await flushPromises();
  order.resolve({ id: 1, balance: 60 });
  await pending;
  expect(notifySuccess).not.toHaveBeenCalled();
  expect(vm.account.balance).toBe(99);
  expect(vm.retry).toEqual({});
  expect(posts()).toHaveLength(1);
});

it('reuses an uncertain order key for the same owner and blocks further submission after 401', async () => {
  request.mockResolvedValueOnce(account(100));
  const vm = await open();
  const item = vm.account.products[0];
  confirm.mockResolvedValue(true);
  request.mockRejectedValueOnce(new Error('连接中断'));
  await vm.redeem(item);
  const key = posts()[0][2].request_key;
  Rewards.onHide.call(vm);
  request.mockResolvedValueOnce(account(100));
  Rewards.onShow.call(vm);
  await flushPromises();
  request.mockRejectedValueOnce({ statusCode: 401 });
  await vm.redeem(vm.account.products[0]);
  expect(posts()[1][2].request_key).toBe(key);
  expect(vm.expired).toBe(true);
  expect(vm.account).toBe(null);
  await vm.redeem(item);
  expect(posts()).toHaveLength(2);
  expect(notifySuccess).not.toHaveBeenCalled();
});

it('drops a late balance and requires a fresh confirmation after a bearer is replaced', async () => {
  const oldBalance = later();
  request.mockReturnValueOnce(oldBalance.promise);
  const vm = await open();
  write('id', '8');
  request.mockResolvedValueOnce(account(55));
  write('token', bearer('8'));
  await flushPromises();
  oldBalance.resolve(account(90));
  await flushPromises();
  expect(vm.account.balance).toBe(55);
  const answer = later();
  confirm.mockReturnValueOnce(answer.promise);
  const pending = vm.redeem(vm.account.products[0]);
  request.mockResolvedValueOnce(account(55));
  write('token', bearer('8').replace('.sig', '.new'));
  answer.resolve(true);
  await pending;
  expect(posts()).toHaveLength(0);
});
