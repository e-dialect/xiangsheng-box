import { mount, flushPromises } from '@vue/test-utils';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import audioPlayer from '@/services/audioPlayer';
import { canPlayRecording } from '@/services/playbackAvailability';
import { lookupCharacterReadings } from '@/services/entryRecording';
import AccentToneFlow from '@/pages/phonology/components/AccentToneFlow.vue';
import { surveyMetrics, toneFlows } from '@/pages/phonology/services/toneCorrespondence';

vi.mock('@/services/audioPlayer', () => ({
  default: { subscribe: vi.fn(), playQueue: vi.fn() },
}));
vi.mock('@/services/playbackAvailability', () => ({
  canPlayRecording: vi.fn(), forgetUnavailable: vi.fn(),
}));
vi.mock('@/services/entryRecording', () => ({ lookupCharacterReadings: vi.fn() }));

const points = ['甲地', '乙地'].map((label, i) => ({ id: 1 + i, code: '示例.' + label, label }));
const [left, right] = points;
const catalog = {
  dialects: points,
  phonology: {
    points: points.map(({ code, label }, i) => ({ code, sample: label, key: String(i) })),
    pairs: [{ a: '0', b: '1', common: 4, segmental: 2, identical: 1 }],
  },
};
function example(character = '甲', plans = ['ka2', 'ki3'], ids = [11, 12]) {
  const rows = points.map(({ id, code }, i) => ({
    dialect: { id, qualified_code: code }, ipa_context: 'citation',
    plan_romanization: plans[i], reading_type: 'colloquial',
  }));
  return {
    character,
    character_readings: rows,
    entries: [{
      status: 'reviewed', writings: [character],
      readings: rows.map((item) => ({ ...item, status: 'reviewed' })),
      recordings: rows.map(({ dialect, reading_type }, i) => ({
        id: ids[i], dialect, reading_type, recording_type: 'word', link_role: 'primary',
      })),
    }],
  };
}

let view;
const cancel = vi.fn();
beforeEach(() => {
  canPlayRecording.mockResolvedValue(true);
  audioPlayer.playQueue.mockReturnValue(cancel);
});
afterEach(() => { view?.unmount(); view = null; });
function render(rows) {
  view = mount(AccentToneFlow, {
    props: { catalog, left, right, rows, names: ['甲地', '乙地'], active: true },
    global: {
      stubs: {
        BaseButton: { props: ['text'], template: '<div>{{ text }}</div>' },
        BaseField: true,
      },
    },
  });
}

it('keeps the exact survey denominator independent from characters being compared', () => {
  const [row] = surveyMetrics(catalog, right.code, left.code);
  expect(row.common).toEqual(4);
  expect(row.metrics.map((m) => m.percent)).toEqual(['50.0%', '25.0%']);
  expect(surveyMetrics({ ...catalog, dialects: [left] }, left.code, right.code)).toEqual([]);
  expect(toneFlows([example(), example()], left, right)[0].examples).toHaveLength(1);
  expect(toneFlows([example()], right, left)[0].label).toEqual('3 → 2');
});

it('counts a character once when an incomplete row precedes a valid pair', () => {
  const valid = example();
  const partial = { ...valid, character_readings: valid.character_readings.slice(0, 1) };
  expect(toneFlows([partial, valid, valid], left, right)).toEqual(toneFlows([valid], left, right));
});

it('does not infer scheme numbers from an IPA, a neighboring site or an ambiguous reading', () => {
  const sample = example();
  const [a, b] = sample.character_readings;
  for (const pair of [
    [a], [a, a, b], [a, { ...b, ipa_context: 'connected' }],
    [a, { ...b, reading_type: 'literary' }], [a, { ...b, ipa: 'i³⁴', plan_romanization: '' }],
    [a, { ...b, dialect: { ...b.dialect, id: 88 } }], [a, { ...b, inferred: true }],
  ]) expect(toneFlows([{ ...sample, character_readings: pair }], left, right)).toEqual([]);
});

it('preserves examples but suppresses playback for ineligible or ambiguous matches', () => {
  for (const change of [
    (entry) => { entry.recordings[0].visibility = false; },
    (entry) => { entry.recordings[1].status = 'withdrawn'; },
    (entry) => { entry.recordings[0].reading_type = 'literary'; },
    (entry) => { delete entry.recordings[0].recording_type; },
    (entry) => { delete entry.recordings[1].link_role; },
    (entry) => { entry.recordings[0].recording_type = 'example'; },
    (entry) => { entry.recordings[1].recording_type = 'phrase'; },
    (entry) => { entry.recordings[0].link_role = 'mention'; },
    (entry) => { entry.recordings[1].link_role = ''; },
    (entry) => { entry.status = 'disputed'; },
    (entry) => { entry.readings[0].plan_romanization = 'to1'; },
    (entry) => { entry.writings = ['乙']; },
  ]) {
    const row = example();
    change(row.entries[0]);
    expect(toneFlows([row], left, right)[0].examples[0].recordings).toEqual([]);
  }
});

it('plays checked pairs left to right only on selection and cancels on hide', async () => {
  render([example(), example('乙', ['tu2', 'tu3'], [21, 22])]);
  await flushPromises();
  expect(audioPlayer.playQueue).not.toHaveBeenCalled();
  await view.get('.flow-link').trigger('click');
  expect(audioPlayer.playQueue.mock.calls[0][0].map((clip) => clip.recordingId))
    .toEqual([11, 12, 21, 22]);
  await view.setProps({ active: false });
  expect(cancel).toHaveBeenCalledOnce();
});

it('waits for both playback checks and ignores stale lookups after reset', async () => {
  canPlayRecording.mockImplementation(async (id) => id !== 12);
  render([example()]);
  await flushPromises();
  await view.get('.flow-link').trigger('click');
  expect(audioPlayer.playQueue).not.toHaveBeenCalled();
  let resolve;
  lookupCharacterReadings.mockReturnValueOnce(new Promise((done) => { resolve = done; }));
  await view.setData({ input: '乙乙' });
  const pending = view.vm.lookup();
  expect(lookupCharacterReadings).toHaveBeenCalledWith('乙');
  view.vm.reset();
  resolve([example('乙')]);
  await pending;
  expect(view.vm.selected.examples[0].char).toBe('甲');
});
