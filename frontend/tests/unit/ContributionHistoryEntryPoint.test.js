import { flushPromises, shallowMount } from '@vue/test-utils';
import { expect, it, vi } from 'vitest';
import BaseButton from '@/components/BaseButton.vue';
import ContributionHistory from '@/pages/users/contributions.vue';
import { getMyContributionHistory, listRecordings } from '@/services/entryRecording';

vi.mock('@/services/entryRecording', () => ({
  getMyContributionHistory: vi.fn(),
  listRecordings: vi.fn(),
}));

it('lets contributors find their recording status before the footprint without eager private loading', async () => {
  vi.stubGlobal('uni', { getStorageSync: () => 'fixture-session' });
  getMyContributionHistory.mockResolvedValue({ summary: { recordings: 1 } });
  listRecordings.mockResolvedValue({
    results: [{ id: 12, status: 'submitted', original_gloss: '待审核的测试录音' }],
    next: false,
  });

  const page = shallowMount(ContributionHistory, { global: { renderStubDefaultSlot: true } });
  try {
    ContributionHistory.onLoad.call(page.vm);
    await flushPromises();
    expect(listRecordings).not.toHaveBeenCalled();
    const button = page.findAllComponents(BaseButton)
      .find((item) => item.props('text') === '查看录音投稿状态');
    expect(button).toBeTruthy();
    const footprint = page.findAll('.section-title').find((heading) => heading.text() === '地区足迹');
    expect(button.element.compareDocumentPosition(footprint.element) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    button.vm.$emit('click');
    await flushPromises();
    expect(listRecordings.mock.calls).toEqual([[{ mine: true, page: 1 }]]);
    expect(page.findAllComponents(BaseButton).some((item) => item.props('text').includes('待审核的测试录音'))).toBe(true);
    ContributionHistory.onHide.call(page.vm);
    await page.vm.$nextTick();
    expect(page.text()).not.toContain('待审核的测试录音');
  } finally {
    page.unmount();
    vi.unstubAllGlobals();
  }
});
