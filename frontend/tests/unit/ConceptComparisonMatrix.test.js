import { flushPromises, shallowMount } from '@vue/test-utils';
import { expect, it, vi } from 'vitest';
import ConceptComparisonMatrix from '@/components/lexicon/ConceptComparisonMatrix.vue';
import audioPlayer from '@/services/audioPlayer';
import { openWrittenForm } from '@/services/lexicon';
import { canPlayRecording } from '@/services/playbackAvailability';
import { primaryAccent } from '@/utils/readingPreference';

vi.mock('@/services/audioPlayer', () => ({
  default: {
    subscribe: (receive) => {
      receive({ uid: '', queue: false, phase: 'idle' });
      return () => {};
    },
    playQueue: vi.fn(),
    stop: vi.fn(),
  },
}));
vi.mock('@/services/lexicon', () => ({ openWrittenForm: vi.fn() }));
vi.mock('@/services/playbackAvailability', () => ({ canPlayRecording: vi.fn() }));
vi.mock('@/utils/readingPreference', async (loadModule) => ({
  ...await loadModule(),
  primaryAccent: vi.fn(),
}));

const firstRegion = { id: 31, name: '城厢', qualified_code: '闽.莆仙.城厢', sort_order: 1 };
const localRegion = { id: 32, name: '仙游', qualified_code: '闽.莆仙.仙游', sort_order: 2 };
const entry = (id, region, romanization, ipa) => ({
  id, entry_id: id, writing: '月娘', region,
  pronunciations: [{ id: id + 40, romanization, ipa, region, status: 'reviewed' }],
  recordings: [{
    id: id + 70,
    region,
    status: 'published',
    visibility: true,
    recording_type: 'word',
    pronunciation_id: id + 40,
    link_role: 'primary',
  }],
});
const first = entry(1, firstRegion, 'goeh8 niu2', 'ɡœʔ˥ niu˧');
const local = entry(2, localRegion, 'gueh8 niu5', 'ɡuɛʔ˥ niu˥');
const localAlternative = entry(3, localRegion, 'gueh8 niau5', 'ɡuɛʔ˥ niau˥');

it('prioritizes the saved accent and plays each distinct confirmed reading once', async () => {
  primaryAccent.mockReturnValue(localRegion);
  canPlayRecording.mockImplementation(async (id) => id !== 71);
  const matrix = shallowMount(ConceptComparisonMatrix, {
    global: { stubs: { UniversalLexiconRow: false } },
    props: {
      conceptId: 31,
      expressions: [first, local, { ...local, id: 4 }, localAlternative],
    },
  });
  await flushPromises();
  expect(matrix.vm.visibleRows.map((row) => [row.variantId, row.place])).toEqual([
    [42, '32'], [43, '32'], [41, '31'],
  ]);
  expect(matrix.findAll('inline-phonetic-stub')).toHaveLength(2);
  matrix.vm.toggleTour();
  expect(audioPlayer.playQueue.mock.calls[0][0].map((row) => row.recordingId)).toEqual([72, 73]);

  matrix.vm.selectPrefix(firstRegion.qualified_code);
  await matrix.vm.$nextTick();
  expect(matrix.findAll('.matrix__row')).toHaveLength(1);
  await matrix.get('.matrix__word').trigger('keydown', { key: 'Enter' });
  expect(openWrittenForm).toHaveBeenCalledWith('月娘', expect.objectContaining({
    entry: 1, reading: 41, point: 31,
  }));
  matrix.unmount();
});

it('collapses complete attested peers, retains every clip and never guesses from partial rows', async () => {
  canPlayRecording.mockResolvedValue(true);
  primaryAccent.mockReturnValue(null);
  const examples = [firstRegion, localRegion].map((region, index) => {
    const value = entry(index + 1, region, 'ga1 niu2', 'ka˥ niu˩');
    value.pronunciations[0].ipa_context = 'connected';
    return value;
  });
  const matrix = shallowMount(ConceptComparisonMatrix, {
    global: { stubs: { UniversalLexiconRow: false } },
    props: { conceptId: 22, expressions: examples, more: true },
  });
  await flushPromises();
  expect(matrix.findAll('.matrix__row')).toHaveLength(2);
  await matrix.setProps({ more: false });
  expect(matrix.vm.displayGroups.map((item) => item.kind)).toEqual(['homophones']);
  expect(matrix.findAll('.matrix__row')).toHaveLength(0);
  expect(matrix.vm.queue.map((row) => row.recordingId).sort()).toEqual([71, 72]);
  await matrix.get('.matrix__summary').trigger('click');
  expect(matrix.findAll('.matrix__row')).toHaveLength(2);
  for (const change of [
    { inferred: true }, { status: 'disputed' }, { questionable: true }, { ipa_context: '' },
    { ipa_context: 'citation' }, { plan_note: '待核' }, { status: 'pending' },
  ]) {
    const revised = { ...examples[1], pronunciations: [{ ...examples[1].pronunciations[0], ...change }] };
    await matrix.setProps({ expressions: [examples[0], revised] });
    expect(matrix.vm.displayGroups.map((item) => item.kind)).toEqual(['row', 'row']);
  }
  matrix.unmount();
});
