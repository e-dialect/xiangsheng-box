import { shallowMount } from '@vue/test-utils';
import { expect, it, vi } from 'vitest';
import Synthesizer from '@/pages/phonology/synthesizer.vue';

vi.mock('@/services/dialectCapabilities', () => ({
  useDialectCapabilities: () => ({ ready: true, hasCityTts: true, hasTtsVoices: true }),
}));

it('shows the complete reading and marks only literary choices while preserving disabled choices', async () => {
  const page = shallowMount(Synthesizer, {
    global: { renderStubDefaultSlot: true, stubs: { ReadingStratumBadge: false } },
  });
  const ipa = 'tɕʰiŋ³³'.repeat(7);
  await page.setData({
    expectedIpa: ipa,
    choices: [
      {
        ipa, spelling: 'gia2', supported: true, literary: true,
      },
      { ipa: 'ka11', supported: false, literary: false },
    ],
  });
  const [first, second] = page.findAllComponents('.speech-choice');
  expect(first.get('.speech-choice__reading').text()).toBe(`gia2 · ${ipa}`);
  expect(first.get('.reading-stratum').text()).toBe('文');
  expect(first.props('ariaLabel')).toBe(`gia2 · ${ipa} · 文读`);
  expect(first.attributes('aria-pressed')).toBe('true');
  expect(second.find('.reading-stratum').exists()).toBe(false);
  expect(second.props('disabled')).toBe(true);
  page.unmount();
});

it('distinguishes an attested connected word from character fallback', async () => {
  const page = shallowMount(Synthesizer, {
    global: { renderStubDefaultSlot: true },
  });
  await page.setData({
    result: { reading_strategy: 'whole_word', ipa: 'tua11 o13', count: 2 },
  });
  expect(page.text()).toContain('整词连读音标（IPA）');
  expect(page.text()).toContain('按本点整词连读记音合成');
  expect(page.text()).not.toContain('未收词片段按本点已核实的字音试读');
  page.unmount();
});
