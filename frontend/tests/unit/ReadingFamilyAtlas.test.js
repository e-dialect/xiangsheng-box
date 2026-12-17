import { flushPromises, mount } from '@vue/test-utils';
import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';
import ReadingFamilyAtlas from '@/components/lexicon/ReadingFamilyAtlas.vue';
import { getDialectAtlas } from '@/services/lexicon';

vi.mock('@/services/lexicon', () => ({ getDialectAtlas: vi.fn() }));

function sound(id, code, spelling) {
  const dialect = { id, qualified_code: code };
  return {
    key: `sound-${id}`,
    writing: '风',
    dialect,
    region: code,
    variant: {
      id: 100 + id, region: dialect, status: 'reviewed', romanization: spelling,
    },
  };
}
const root = sound(1, '示例', 'a1');
const north = sound(2, '示例.北', 'pa2');
const south = sound(3, '示例.南', 'pa3');
const east = sound(4, '示例.东', 'pa4');
function place(id, ...rows) {
  return {
    code: `p-${id}`,
    dialects: rows.map((item) => item.dialect),
    longitude: 119 + id / 20,
    latitude: 25,
    entries: [{ writing: '别组' }],
    recordings: [{ id: 9 }],
    recording_ids: [9],
  };
}
function atlas(points) {
  return {
    points,
    bounds: {
      west: 118, east: 120, north: 26, south: 24,
    },
    basemap: { light: 'map.png' },
    administrative: { light: 'lines.png' },
  };
}
function render(members = [north, south]) {
  return mount(ReadingFamilyAtlas, {
    props: {
      family: {
        key: 'wind',
        members,
        lead: north,
        selection: { inferred: true, dialect: east.dialect, spelling: 'ma4' },
      },
      activeKey: north.key,
    },
    global: {
      stubs: {
        BaseButton: {
          props: ['text'], emits: ['click'], template: '<button @click="$emit(\'click\')">{{ text }}</button>',
        },
        DialectMap: {
          name: 'DialectMap',
          props: ['points', 'previews', 'selectedId', 'administrative'],
          emits: ['select'],
          template: '<div />',
        },
      },
    },
  });
}
async function expand(page) {
  await page.get('button').trigger('click');
  await flushPromises();
}

describe('reading family accent map', () => {
  beforeEach(() => getDialectAtlas.mockReset());

  it('does not offer a map for a single point with parent, duplicate, or inferred records', () => {
    const page = render([root, north, north, { ...south, inferred: true }]);
    expect(page.find('button').exists()).toBe(false);
    expect(getDialectAtlas).not.toHaveBeenCalled();
  });

  it('maps only exact source accents and selects a member without exposing recording data', async () => {
    getDialectAtlas.mockResolvedValueOnce(atlas([
      place(1, root),
      place(2, north, east),
      place(3, south),
      place(4, east),
      place(5, { dialect: { ...south.dialect, id: 9 } }),
      { ...place(6, south), kind: 'recording' },
      { ...place(7, north), longitude: null },
    ]));
    const page = render([north, south, root]);
    expect(getDialectAtlas).not.toHaveBeenCalled();
    await expand(page);
    expect(getDialectAtlas).toHaveBeenCalledWith({ reference: true });
    const map = page.getComponent({ name: 'DialectMap' });
    expect(map.props('administrative').light).toBe('lines.png');
    expect(map.props('points').map((p) => p.code)).toEqual(['p-2', 'p-3']);
    expect(map.props('points')[0].accentLabels).toEqual(['示例.北']);
    expect(JSON.stringify(map.props())).not.toMatch(/recording|别组|ma4|示例.东/u);
    expect(map.props('previews')['p-2'].writing).toBe('pa2');
    expect(map.props('selectedId')).toBe('p-2');
    expect(page.text()).toContain('推读未标点');
    map.vm.$emit('select', place(4, east));
    expect(page.emitted('choose')).toBeUndefined();
    map.vm.$emit('select', place(3, south));
    expect(page.emitted('choose')).toEqual([[south]]);
    await page.setProps({ activeKey: south.key });
    expect(map.props('selectedId')).toBe('p-3');
    await page.setProps({ family: { key: 'second', members: [north, east] } });
    expect(page.findComponent({ name: 'DialectMap' }).exists()).toBe(false);
    await expand(page);
    expect(getDialectAtlas).toHaveBeenCalledTimes(1);
    expect(page.getComponent({ name: 'DialectMap' }).props('previews')['p-3']).toBeUndefined();
  });

  it('offers both records on a shared marker instead of picking an arbitrary one', async () => {
    getDialectAtlas.mockResolvedValueOnce(atlas([place(1, north), place(2, south, east)]));
    const page = render([north, south, east]);
    await expand(page);
    page.getComponent({ name: 'DialectMap' }).vm.$emit('select', place(2));
    await page.vm.$nextTick();
    expect(page.emitted('choose')).toBeUndefined();
    await page.findAll('button').find((b) => b.text().includes('pa4')).trigger('click');
    expect(page.emitted('choose')).toEqual([[east]]);
  });

  it('labels the accent and accepts only matched public primary audio', async () => {
    const clip = {
      id: 23,
      region: south.dialect,
      recording_type: 'word',
      link_role: 'primary',
      pronunciation: { source: 'legacy_recording', pinyin: 'pa3' },
    };
    const spoken = {
      ...south, variant: { ...south.variant, status: 'draft' }, recordings: [clip],
    };
    const points = [
      { ...place(2, north), name: '北街道' },
      { ...place(3, spoken), name: '南镇' },
    ];
    getDialectAtlas.mockResolvedValueOnce(atlas(points));
    const page = render([north, spoken]);
    await expand(page);
    const map = page.getComponent({ name: 'DialectMap' });
    const previews = map.props('previews');
    const labels = map.props('points').map((p) => [p.code, previews[p.code].accentTitle]);
    expect(labels).toEqual([
      ['p-2', '示例.北'], ['p-3', '示例.南'],
    ]);
    map.vm.$emit('select', points[1]);
    expect(page.emitted('choose')[0][0]).toEqual(spoken);
    [
      { visibility: false }, { link_role: 'example' }, { region: north.dialect },
      { pronunciation: null }, { pronunciation: { source: 'legacy_recording', pinyin: 'pa2' } },
      { recording_type: 'sentence' }, { status: 'pending' },
    ].forEach((patch) => {
      const row = { ...spoken, recordings: [{ ...clip, ...patch }] };
      expect(render([north, row]).find('button').exists()).toBe(false);
    });
    expect(render([north, { ...spoken, recordings: [] }]).find('button').exists()).toBe(false);
  });

  it.each([
    { points: [place(1, north), place(2, south)] },
    atlas([place(1, north), place(2, north)]),
    atlas([place(1, north), place(1, south)]),
  ])('omits the map without a basemap and two distinct mapped accents', async (data) => {
    getDialectAtlas.mockResolvedValueOnce(data);
    const page = render();
    await expand(page);
    expect(page.findComponent({ name: 'DialectMap' }).exists()).toBe(false);
    expect(page.find('button').exists()).toBe(false);
  });
});
