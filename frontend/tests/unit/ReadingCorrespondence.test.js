import { mount } from '@vue/test-utils';
import { describe, expect, it, vi } from 'vitest';

vi.mock('station-materials.json', () => import('../fixtures/stationExample'));

import { wordReadings } from '@/components/lexicon/wordPresentation';
import ReadingIndex from '@/pages/search/components/ReadingIndex.vue';
import { readingPlace } from '@/utils/readingContext';
import { readingFamilies, readingNavigator } from '@/utils/readingFamilies';
import { readingRoot, selectionPriority } from '@/utils/regionalReadings';

const point = (id, code) => ({ id, qualified_code: code, name: code.split('.').at(-1) });
const home = point(1, '闽.莆仙');
const city = point(2, '闽.莆仙.莆田.城里');
const other = point(3, '闽.闽东.示例.北街');
const south = point(4, '闽.闽南.示例.南街');
const idA = 'a'.repeat(64);
const idB = 'b'.repeat(64);
function row(id, region, spelling, correspondence = {}, settings = {}) {
  return {
    id,
    entry_id: id,
    writing: '行',
    gloss: `第${id}义`,
    region,
    reading_correspondence: {
      variant_id: id, group: idA, approved: true, ...correspondence,
    },
    pronunciations: [{
      id, region, base_romanization: spelling, status: 'reviewed', ...settings,
    }],
  };
}

function navigate(rows, local, selected) {
  const sounds = wordReadings(rows, {}, local);
  const key = sounds.find((r) => r.variant.id === selected)?.key;
  return readingNavigator(readingFamilies(sounds, local), local, key);
}

describe('one reading index per language', () => {
  it('hides only the surrounding root and keeps meaningful paths and explicit foreign roots', () => {
    expect(readingPlace(home, '莆仙话', city)).toBe('');
    expect(readingPlace(city, '', home)).toBe('洋面 · 城里');
    expect(readingPlace(home, '', other)).toBe('莆仙话');
    expect(readingPlace(city, '', other)).toBe('莆仙话 · 洋面 · 城里');
    expect(readingPlace(other, '', other)).toBe('示例 · 北街');
    expect(readingRoot(south)).not.toBe(readingRoot(other));
    expect(selectionPriority({ dialect: south }, other)).toBe(0);
  });

  it('switches directly to the local confirmed peer, never copies its register, and keeps the index bounded', async () => {
    const rows = [
      row(1, home, 'gia2', { mandarin: 'xíng' }, { reading_type: 'colloquial' }),
      row(2, other, 'q1', { group: idB }),
      row(3, other, 'q2'),
      ...Array.from({ length: 20 }, (_, i) => row(4 + i, south, `m${i}`)),
    ];
    const start = navigate(rows, city);
    expect(start.families).toHaveLength(1);
    expect(start.current.mandarin).toBe('xíng');
    expect(start.choices[1].paired).toBe(true);
    expect(start.choices[1].sound.variant.id).toBe(3);
    expect(start.choices[1].sound.variant.display_register).toBeUndefined();
    expect(start.choices[2].paired).toBe(false);
    const local = navigate(rows, other);
    expect(local.root).toBe('闽.闽东');
    expect(local.families).toHaveLength(2);
    const wrapper = mount(ReadingIndex, {
      props: { local: city, sounds: wordReadings(rows, {}, city) },
    });
    expect(wrapper.findAll('.reading-index__row')).toHaveLength(1);
    expect(wrapper.get('.reading-index__row').text()).not.toContain('莆仙话');
    const tabs = wrapper.findAll('[role="tab"]');
    expect(tabs).toHaveLength(3);
    expect(tabs[0].attributes('aria-selected')).toBe('true');
    expect(tabs[1].text()).toContain('q2');
    expect(tabs[2].text()).not.toContain('m0');
    await tabs[1].trigger('click');
    expect(tabs[1].attributes('aria-selected')).toBe('true');
    expect(wrapper.findAll('.reading-index__row')).toHaveLength(2);
    expect(wrapper.emitted('switch-language')[0][0].variant.id).toBe(3);
    expect(wrapper.emitted('choose')).toBeUndefined();
    wrapper.unmount();
  });

  it('suppresses conflicting Mandarin notes and requires matching approvals on both sides', () => {
    const a = row(1, home, 'hang2', { mandarin: 'háng' });
    const b = row(2, home, 'hang2', { group: idB, mandarin: 'xíng' });
    const c = row(3, other, 'q2');
    const result = navigate([a, b, c], city);
    expect(result.families).toHaveLength(1);
    expect(result.current.mandarin).toBeFalsy();
    expect(result.choices[1].paired).toBe(false);
    const denied = [
      [row(1, home, 'a1', { approved: false }), c],
      [a, row(3, other, 'q2', { approved: false })],
      [a, row(3, other, 'q2', { variant_id: 4 })],
      [a, row(3, other, 'q2', {}, { inferred: true })],
      [a, row(3, other, 'q2', {}, { status: 'disputed' })],
      [a, row(3, other, 'q2', { group: idB })],
      [a, row(4, home, 'z2'), c],
    ];
    denied.forEach((rows) => expect(navigate(rows, city).choices[1].paired).toBe(false));
  });
});
