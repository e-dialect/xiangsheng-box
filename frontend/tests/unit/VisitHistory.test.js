import { flushPromises, mount } from '@vue/test-utils';
import {
  afterEach, beforeEach, expect, it, vi,
} from 'vitest';
import EmptyState from '@/components/EmptyState.vue';
import VisitHistory from '@/pages/users/me/components/VisitHistory.vue';
import rawRequest from '@/utils/rawRequest';

vi.mock('@/utils/rawRequest', () => ({
  default: {
    get: vi.fn(),
    post: vi.fn(),
  },
}));

vi.mock('@/services/feedback', () => ({
  confirm: vi.fn(),
  notify: vi.fn(),
}));

const buttonStub = {
  props: ['text', 'expanded', 'disabled', 'loading'],
  emits: ['click'],
  template: '<button type="button" @click="$emit(\'click\')">{{ text }}</button>',
};

const emptyStub = {
  template: '<div class="t-empty-stub"><slot name="description" /><slot name="action" /></div>',
};

const loadingStub = {
  template: '<div class="loading-stub" />',
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.stubGlobal('uni', {
    getStorageSync: (key) => {
      if (key === 'token') return 'member-token';
      if (key === 'id') return '7';
      return '';
    },
    setStorageSync: vi.fn(),
    removeStorageSync: vi.fn(),
  });
  vi.stubGlobal('getApp', () => ({ globalData: { id: 7, userInfo: { id: 7 } } }));
});

afterEach(() => {
  vi.unstubAllGlobals();
});

it('uses EmptyState for failed fetch retry and empty activity results', async () => {
  rawRequest.get
    .mockRejectedValueOnce(new Error('network'))
    .mockResolvedValueOnce({ results: [], visits: [], next: null });

  const wrapper = mount(VisitHistory, {
    props: { owner: 7 },
    global: {
      stubs: {
        BaseButton: buttonStub,
        BaseLoading: loadingStub,
        TEmpty: emptyStub,
      },
    },
  });

  await wrapper.find('button').trigger('click');
  await flushPromises();

  const errorState = wrapper.findComponent(EmptyState);
  expect(errorState.exists()).toBe(true);
  expect(errorState.props('title')).toBe('获取足迹失败');
  expect(errorState.props('actionText')).toBe('重试');

  await errorState.find('button').trigger('click');
  await flushPromises();

  const emptyResult = wrapper.findComponent(EmptyState);
  expect(emptyResult.exists()).toBe(true);
  expect(emptyResult.props('title')).toBe('暂无可显示的活动');
  expect(emptyResult.props('actionText')).toBe('');
  expect(rawRequest.get).toHaveBeenCalledTimes(2);

  wrapper.unmount();
});
