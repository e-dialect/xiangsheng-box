import { flushPromises, mount } from '@vue/test-utils';
import { describe, expect, it, vi } from 'vitest';
import ContributionCards from '@/pages/recordings/components/ContributionCards.vue';
import { eligibleCard, quickPromptSeed } from '@/pages/recordings/services/contributionCards';
import { completePrompt, promptCompleted, takePromptReceipt } from '@/pages/recordings/services/promptReceipts';
import { resolveAuthDestination } from '@/services/authJourney';
import { ROUTES } from '@/services/navigation';
import rawRequest from '@/utils/rawRequest';

const peer = {
  id: 11, status: 'published', visibility: true, audio_url: '/sample.wav',
  usage_dialect: { id: 3 },
  entry_links: [{ entry: { id: 21 }, is_current: true, role: 'primary', status: 'accepted' }],
};

describe('contribution cards', () => {
  it('keeps the hub and a linked recording distinct after login', () => {
    expect(resolveAuthDestination({
      action: 'record_recording', context: { page: 'main_navigation' },
    }).url).toBe(ROUTES.contributionHub);
    expect(resolveAuthDestination({
      action: 'record_recording', context: { page: 'entry', entryId: 21, dialectId: 3 },
    }).url).toBe(ROUTES.record + '?entry_id=21&dialect_id=3');
  });

  it('remembers a successful prompt only for the same session and exact region', () => {
    const values = { token: 'fixture-a', id: '7' };
    vi.stubGlobal('uni', { getStorageSync: (key) => values[key] });
    try {
      completePrompt(21, 3);
      expect(promptCompleted(21, 3)).toBe(true);
      expect(promptCompleted(21, 9)).toBe(false);
      values.token = 'fixture-b';
      expect(promptCompleted(21, 3)).toBe(false);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it('offers a single short-lived receipt only to the submitting session in the same dialect', () => {
    const values = { token: 'fixture-a', id: '7' };
    vi.stubGlobal('uni', { getStorageSync: (key) => values[key] });
    vi.useFakeTimers();
    try {
      completePrompt(21, 3, 11);
      expect(takePromptReceipt('3')).toBe(11);
      expect(takePromptReceipt(3)).toBeNull();
      expect(promptCompleted(21, 3)).toBe(true);
      completePrompt(22, 3, 12);
      expect(takePromptReceipt(4)).toBeNull();
      expect(takePromptReceipt(3)).toBeNull();
      completePrompt(23, 3, 13);
      values.token = 'fixture-b';
      expect(takePromptReceipt(3)).toBeNull();
      completePrompt(24, 3, 14);
      values.id = '8';
      expect(takePromptReceipt(3)).toBeNull();
      completePrompt(25, 3, 15);
      vi.advanceTimersByTime(15000);
      expect(takePromptReceipt(3)).toBeNull();
      completePrompt(26, 3, 0);
      expect(takePromptReceipt(3)).toBeNull();
    } finally {
      vi.useRealTimers();
      vi.unstubAllGlobals();
    }
  });

  it('uses missing-audio public catalog rows only for the exact requested region', () => {
    const entry = { id: 21, display_writing: '例', needs_audio: true, recording_count: 0, usage_dialect: { id: 3 } };
    expect(eligibleCard(entry, 'prompt', 3)).toBe(true);
    expect(eligibleCard(entry, 'prompt', 2)).toBe(false);
    expect(eligibleCard({ ...entry, needs_audio: false }, 'prompt', 3)).toBe(false);
  });

  it('seeds quick recording only from a reviewed prompt with sufficient text in the exact primary dialect', () => {
    const dialect = { id: 3, qualified_code: '样本.本地' };
    const entry = {
      id: 21, display_writing: ' 例词 ', summary: ' 合成释义 ', status: 'reviewed',
      needs_audio: true, recording_count: 0, usage_dialect: dialect,
    };
    expect(quickPromptSeed(entry, dialect)).toEqual({
      entryId: 21, dialectId: 3, writing: '例词', gloss: '合成释义',
    });
    expect(quickPromptSeed(entry, { ...dialect, id: 4 })).toBeNull();
    expect(quickPromptSeed(entry, { id: 3 })).toBeNull();
    expect(quickPromptSeed({ ...entry, status: 'draft' }, dialect)).toBeNull();
    expect(quickPromptSeed({ ...entry, summary: '  ' }, dialect)).toBeNull();
  });

  it.each([
    [{}, true],
    [{ usage_dialect: { id: 2 } }, false],
    [{ visibility: false }, false],
    [{ status: 'withdrawn' }, false],
    [{ is_test: true }, false],
    [{ entry_links: [] }, false],
    [{ entry_links: [...peer.entry_links, ...peer.entry_links] }, false],
  ])('selects only public audio with a single accepted primary link (%j)', (overrides, result) => {
    expect(eligibleCard({ ...peer, ...overrides }, 'peer', 3)).toBe(result);
  });

  it.each(['prompt', 'peer'])('lets %s continue to the next page without changing the exact scope', async (mode) => {
    const local = { id: 3, name: '本地', qualified_code: '样本.本地' };
    const prompt = {
      id: 21, display_writing: '合成题词', needs_audio: true, recording_count: 0,
      status: 'reviewed', summary: '给测试使用的释义',
    };
    const card = mode === 'prompt' ? prompt : { ...peer, original_writing: '合成核音条目' };
    const get = vi.spyOn(rawRequest, 'get').mockResolvedValueOnce({
      results: [{ ...card, usage_dialect: { id: 9, qualified_code: '样本.外地' } }],
      next: 'fixture-next',
    }).mockResolvedValueOnce({
      results: [{ ...card, usage_dialect: local }],
      next: null,
    });
    const wrapper = mount(ContributionCards, {
      props: { mode, dialect: local, active: true },
      global: { stubs: { PeerRecording: true, PromptQuickRecording: true } },
    });
    try {
      await flushPromises();
      expect(wrapper.text()).not.toContain('合成题词');
      expect(wrapper.text()).not.toContain('合成核音条目');
      expect(wrapper.text()).toContain('继续查找');
      await wrapper.findComponent({ name: 'EmptyState' }).vm.$emit('action');
      await flushPromises();

      expect(wrapper.text()).toContain(mode === 'prompt' ? '合成题词' : '合成核音条目');
      expect(get.mock.calls.map(([, params]) => [params.dialect_id, params.dialect_scope, params.page]))
        .toEqual([[3, 'exact', 1], [3, 'exact', 2]]);
    } finally {
      wrapper.unmount();
      get.mockRestore();
    }
  });
});
