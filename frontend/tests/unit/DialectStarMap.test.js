import { flushPromises, shallowMount } from '@vue/test-utils';
import {
  describe, expect, it, vi,
} from 'vitest';
import DialectStarMap from '@/components/atlas/DialectStarMap.vue';
import { starEntryClips, starNodes } from '@/components/atlas/starGraph';
import { listExpressions, listRecommendations } from '@/services/lexicon';
import audioPlayer from '@/services/audioPlayer';

vi.mock('@/services/audioPlayer', () => ({
  default: { stop: vi.fn(), togglePlay: vi.fn() },
}));
vi.mock('@/services/playbackAvailability', () => ({
  canPlayRecording: vi.fn(async () => true), forgetUnavailable: vi.fn(),
}));
vi.mock('@/services/lexicon', () => ({
  listExpressions: vi.fn(), listRecommendations: vi.fn(),
}));

const region = { id: 32, name: '甲', qualified_code: '示例.甲' };
const expression = {
  id: 1, entry_id: 2, writing: '风', region,
  pronunciations: [{ id: 3, region, romanization: 'a2', status: 'reviewed' }],
  recordings: [{
    id: 5,
    region,
    status: 'published',
    visibility: true,
    recording_type: 'word',
    pronunciation_id: 3,
    link_role: 'primary',
  }],
};

describe('star of public neighbours', () => {
  it('only matches confirmed clips to their own public variant and never merges homographs', () => {
    const items = starNodes([
      expression,
      { ...expression, entry_id: 3, recordings: [{ ...expression.recordings[0], visibility: false }] },
      { ...expression, entry_id: 4, pronunciations: [{ id: 3, region, status: 'draft' }] },
      { ...expression, entry_id: 5, questionable: true },
    ], []);
    expect(items.map((node) => [node.id, node.ids])).toEqual([[2, [5]], [3, []]]);
  });

  it('does not imply that a limited concept preview covers all recordings', async () => {
    listExpressions.mockResolvedValueOnce({ results: [], next: 'more' });
    const page = shallowMount(DialectStarMap, {
      props: { label: '例', expanded: true, concepts: [{ concept: { id: 1, label: '风' } }] },
    });
    await page.vm.visit(page.vm.chart.nodes[0]);
    expect(page.vm.note).toBe('本次预览未找到可试听的实录');
    expect(page.vm.canRecord).toBe(false);
    page.unmount();
  });

  it('caps nodes including the center at 24 and discards stale audio after switching pages', async () => {
    let finish;
    listExpressions.mockImplementationOnce(() => new Promise((resolve) => { finish = resolve; }));
    const page = shallowMount(DialectStarMap, {
      props: {
        label: '例',
        expanded: true,
        concepts: Array.from({ length: 24 }, (_, i) => ({ concept: { id: i + 1, label: String(i) } })),
      },
    });
    const chart = page.vm.chart;
    expect(chart.nodes).toHaveLength(23);
    expect(chart.nodes.every(({ x, y }) => x > 0 && x < 1 && y > 0 && y < 1)).toBe(true);
    page.vm.visit(chart.nodes[0]);
    page.vm.next();
    finish({ results: [expression] });
    await flushPromises();
    expect(page.vm.chart.nodes).toHaveLength(1);
    expect(audioPlayer.togglePlay).not.toHaveBeenCalled();
    listExpressions.mockResolvedValue({ results: [expression] });
    listRecommendations.mockResolvedValue({ results: [] });
    await page.vm.move(page.vm.chart.nodes[0]);
    expect(page.vm.center.label).toBe('23');
    await page.vm.visit(page.vm.chart.nodes[0]);
    expect(audioPlayer.togglePlay).toHaveBeenCalledWith(
      page.vm.uid, { recordingId: 5 }, expect.any(Function), { shared: true },
    );
    page.unmount();
  });
});

it('rechecks exact anonymous entry, reading and dialect before attaching a sense-edge clip', () => {
  const [node] = starNodes([{ ...expression, recordings: [] }], []);
  const entry = {
    id: 2, visibility: true, status: 'reviewed', display_writing: '风',
    pronunciation_variants: [{ ...expression.pronunciations[0], dialect: region }],
    public_recordings: [{
      id: 15,
      usage_dialect: { id: 32 },
      entry_links: [{ entry_id: 2, role: 'primary', status: 'accepted', is_current: true }],
    }],
  };
  expect(starEntryClips(node, entry)).toEqual([15]);
  expect(starEntryClips(node, { ...entry, visibility: false })).toEqual([]);
  expect(starEntryClips({ ...node, variantId: 4 }, entry)).toEqual([]);
  expect(starEntryClips({ ...node, dialect: { id: 31 } }, entry)).toEqual([]);
});
