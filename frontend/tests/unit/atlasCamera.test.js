import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import { mount } from '@vue/test-utils';
import DialectMap from '@/components/lexicon/DialectMap.vue';
import {
  atlasFrame, focusCamera, panCamera, resizeCamera, zoomCamera,
} from '@/utils/atlasCamera';
import { atlasMarkers, intersects } from '@/utils/atlasMarkers';
import { atlasChoiceLabel, atlasCommunityHint } from '@/utils/dialectAtlas';

const bounds = {
  north: 10, south: 0, east: 10, west: 0,
};
const points = [
  {
    code: 'a', name: '甲地', full_name: '示例区甲地', longitude: 5, latitude: 5,
  },
  {
    code: 'b', name: '乙地', full_name: '示例区乙地', longitude: 5.4, latitude: 5,
  },
];
const previews = {
  a: { pointId: 'a', uid: 'first', writing: '甲' },
  b: {
    pointId: 'b', uid: 'second', writing: '乙', recordingId: 44,
  },
};

function mapView(props = {}) {
  return mount(DialectMap, {
    props: {
      points, bounds, previews, ...props,
    },
    global: {
      stubs: {
        BaseButton: {
          props: ['text'], emits: ['click'], template: '<button @click="$emit(\'click\')">{{ text }}</button>',
        },
        InlinePhonetic: {
          props: { recordingId: Number, iconOnly: Boolean },
          template: '<button v-if="iconOnly" class="audio" @click.stop>{{ recordingId }}</button>',
        },
      },
    },
  });
}

beforeEach(() => vi.stubGlobal('uni', {}));
afterEach(() => vi.unstubAllGlobals());

describe('atlas projection and gesture camera', () => {
  it('fits the real aspect to a wide pane, preserves focus after resizing and allows 1× pan', () => {
    const wide = atlasFrame(1200, 500, 2);
    expect(focusCamera(wide)).toEqual({ tx: 100, ty: 0, scale: 1 });
    expect(panCamera(wide, 1, 9999, -9999)).toEqual({ tx: 400, ty: -125, scale: 1 });
    const narrow = atlasFrame(320, 380, 2);
    const focus = { x: 0.4, y: 0.6 };
    expect(resizeCamera(focusCamera(wide, focus, 2), wide, narrow))
      .toEqual(focusCamera(narrow, focus, 2));
  });

  it('holds the zoom anchor, moves with the pinch midpoint and clamps extreme scales', () => {
    const frame = atlasFrame(320, 320, 1);
    const camera = focusCamera(frame);
    const anchor = { x: 110, y: 140 };
    expect(zoomCamera(camera, frame, 2, anchor)).toEqual({ scale: 2, tx: -110, ty: -140 });
    expect(zoomCamera(camera, frame, 2, anchor, { x: 120, y: 160 }))
      .toEqual({ scale: 2, tx: -100, ty: -120 });
    expect(zoomCamera(camera, frame, 8, anchor).scale).toBe(4.5);
    expect(zoomCamera(camera, frame, 0.5, anchor).scale).toBe(1);
  });

  it('uses a non-passive wheel listener and separates a tap from a drag or pinch', async () => {
    const view = mapView({ points: [points[0]] });
    const viewport = view.get('.dialect-map__viewport');
    const wheel = new WheelEvent('wheel', {
      clientX: 120, clientY: 130, deltaY: -80, cancelable: true,
    });
    viewport.element.dispatchEvent(wheel);
    expect(wheel.defaultPrevented).toBe(true);
    expect(view.vm.camera.scale).toBeCloseTo(Math.exp(0.144));
    await viewport.trigger('keydown', { key: 'Home' });
    const touch = (...coords) => ({
      touches: coords.map(([clientX, clientY]) => ({ clientX, clientY })),
    });
    await viewport.trigger('touchstart', touch([100, 90]));
    await viewport.trigger('touchmove', touch([104, 91]));
    await viewport.trigger('touchend', touch());
    await view.get('.dialect-map__reading').trigger('click');
    expect(view.emitted('select')).toHaveLength(1);
    await viewport.trigger('touchstart', touch([100, 90]));
    await viewport.trigger('touchmove', touch([120, 105]));
    expect(view.vm.camera.tx).toBe(20);
    await viewport.trigger('touchstart', touch([80, 80], [160, 80]));
    await viewport.trigger('touchmove', touch([60, 80], [220, 80]));
    expect(view.vm.camera).toMatchObject({ scale: 2, tx: -60, isDragging: true });
    await viewport.trigger('touchend', touch([60, 80]));
    await viewport.trigger('touchmove', touch([65, 80]));
    expect(view.vm.camera.tx).toBe(-55);
    await viewport.trigger('touchend', touch());
    await view.get('.dialect-map__reading').trigger('click');
    expect(view.emitted('select')).toHaveLength(1);
    view.unmount();
    const after = new WheelEvent('wheel', { cancelable: true });
    viewport.element.dispatchEvent(after);
    expect(after.defaultPrevented).toBe(false);
  });

  it('keeps pins interactive when the image fails, retries it and updates the aspect', async () => {
    const view = mapView({
      basemap: { light: '/test.png' },
      administrative: { width: 800, height: 400, light: '/boundaries.png' },
    });
    expect(view.vm.aspect).toBe(2);
    expect(view.get('.dialect-map__image').attributes('mode')).toBe('aspectFit');
    await view.get('.dialect-map__image').trigger('error');
    expect(view.text()).toContain('底图加载失败');
    expect(view.find('.dialect-map__reading').exists()).toBe(true);
    await view.get('.dialect-map__basemap-status button').trigger('click');
    view.get('.dialect-map__image').element.dispatchEvent(
      new CustomEvent('load', { detail: { width: 1500, height: 1000 } }),
    );
    await view.vm.$nextTick();
    expect(view.vm.aspect).toBe(1.5);
    expect(view.vm.camera.scale).toBe(1);
    expect(view.find('.dialect-map__basemap-status').exists()).toBe(false);
    view.unmount();
  });
});

describe('semantic pins', () => {
  it('marks only an attested silent entry on a published accent point', () => {
    const point = {
      ...points[0],
      kind: 'dialect',
      entry_ids: [7, 8],
      community_entry_ids: [7],
      expressions: [{ entry_id: 8, recording_id: 45 }],
      recording_ids: [45],
      recorded_place: { name: '私人地点' },
    };
    const preview = { ...previews.a, entryId: 7 };
    const hint = '乡亲同读，待补录';
    expect(atlasCommunityHint(point, 'dialect', preview)).toBe(hint);
    expect(atlasChoiceLabel(point, 'dialect', false)).toContain(hint);
    expect(atlasChoiceLabel(point, 'recording', true)).not.toContain(hint);
    expect(atlasCommunityHint({ ...point, kind: 'recording' }, 'dialect')).toBe('');
    expect(atlasCommunityHint({ ...point, community_entry_ids: [9, -1, '7'] }, 'dialect')).toBe('');
    expect(atlasCommunityHint({ ...point, community_entry_ids: [8] }, 'dialect')).toBe('');
    expect(atlasCommunityHint(point, 'dialect', { ...preview, entryId: 8 })).toBe('');
    expect(atlasCommunityHint(point, 'dialect', { ...preview, recordingId: 44 })).toBe('');
    expect(atlasCommunityHint(point, 'dialect', { ...preview, disputed: true })).toBe('');
    const view = mapView({ points: [point], previews: { a: preview } });
    expect(view.get('.dialect-map__reading').attributes('aria-label')).toContain(hint);
    expect(view.get('.dialect-map__legend').text()).toContain(hint);
    expect(view.find('.audio').exists()).toBe(false);
    expect(view.html()).not.toContain('私人地点');
    view.unmount();
  });

  it('keeps the playable lead in a mixed cluster and reveals only the attested pin on zoom', async () => {
    const view = mapView({
      points: [{ ...points[0], entry_ids: [7], community_entry_ids: [7] }, points[1]],
      previews: { ...previews, a: { ...previews.a, entryId: 7 } },
    });
    expect(view.get('.audio').text()).toBe('44');
    expect(view.get('.dialect-map__count--community').text()).toBe('+1点');
    expect(view.find('.dialect-map__spot--community').exists()).toBe(false);
    await view.get('.dialect-map__reading').trigger('click');
    expect(view.findAll('.dialect-map__spot--community')).toHaveLength(1);
    expect(view.get('.dialect-map__spot--community').text()).toContain('甲');
    expect(view.get('.dialect-map__spot--community').find('.audio').exists()).toBe(false);
    expect(view.get('.audio').text()).toBe('44');
    await view.setProps({ layer: 'recording', previews: null });
    expect(view.find('.dialect-map__spot--community').exists()).toBe(false);
    expect(view.text()).not.toContain('乡亲同读');
    view.unmount();
  });

  it('pairs the representative writing and recording, with independent zoom and play targets', async () => {
    const view = mapView();
    expect(view.text()).toContain('底图暂不可用');
    expect(view.findAll('.dialect-map__reading')).toHaveLength(1);
    const pin = view.get('.dialect-map__reading');
    expect(pin.text()).toContain('乙');
    expect(pin.text()).toContain('+1点');
    expect(pin.text()).toContain('示例区');
    expect(view.get('.audio').text()).toBe('44');
    await view.get('.audio').trigger('click');
    expect(view.vm.camera.scale).toBe(1);
    expect(view.emitted('select')).toBeUndefined();
    await pin.trigger('keydown', { key: 'Enter' });
    expect(view.vm.camera.scale).toBe(2.2);
    expect(view.findAll('.dialect-map__reading')).toHaveLength(2);
    expect(view.findAll('.audio')).toHaveLength(1);
    await view.get('.dialect-map__reading').trigger('click');
    expect(view.emitted('select')[0][0]).toMatchObject({ code: 'a' });
    view.unmount();
  });

  it('keeps crowded point choices distinct and promotes the chosen recording at maximum zoom', async () => {
    const dense = Array.from({ length: 11 }, (_, i) => ({
      ...points[0], code: 'q' + i, name: '点' + i, full_name: '邻区' + i + '点' + i,
    }));
    const view = mapView({ points: dense, previews: null });
    await view.setData({ width: 320, height: 340 });
    view.vm.move(focusCamera(view.vm.frame, { x: 0.5, y: 0.5 }, 4.5));
    await view.vm.$nextTick();
    const { markers } = view.vm;
    expect(markers.flatMap((m) => m.points.map((p) => p.code)).sort())
      .toEqual(dense.map((p) => p.code).sort());
    markers.forEach((m, i) => {
      expect(markers.slice(i + 1).some((n) => intersects(m.box, n.box))).toBe(false);
    });
    const index = markers.findIndex((m) => m.packed);
    expect(index).toBeGreaterThanOrEqual(0);
    await view.findAll('.dialect-map__reading')[index].trigger('click');
    expect(view.vm.overlap).toEqual(markers[index].points);
    expect(view.vm.camera.scale).toBe(4.5);
    expect(view.find('.audio').exists()).toBe(false);
    const last = view.vm.overlap.at(-1);
    await view.findAll('.dialect-map__overlap button').at(-1).trigger('click');
    expect(view.emitted('select')[0][0].code).toBe(last.code);
    await view.setProps({
      selectedId: last.code,
      previews: { [last.code]: { ...previews.b, pointId: last.code } },
    });
    expect(view.vm.markers[0].preview.pointId).toBe(last.code);
    expect(view.get('.audio').text()).toBe('44');
    view.unmount();
  });

  it('separates close points in different districts and opens all points from 1.45×', () => {
    const settings = {
      previews,
      markerLabels: {},
      highlightedIds: [],
      layer: 'dialect',
      scale: 1,
      width: 360,
      height: 340,
    };
    const projected = points.map((point) => ({ point, x: 0.4, y: 0.4 }));
    const other = { ...points[1], full_name: '另一区乙地' };
    const separate = [projected[0], { ...projected[1], point: other }];
    expect(atlasMarkers(separate, settings)).toHaveLength(2);
    expect(atlasMarkers(projected, settings)).toHaveLength(1);
    const visible = atlasMarkers(projected, { ...settings, scale: 1.45 });
    expect(visible).toHaveLength(2);
    expect(visible[0].box.bottom).toBeLessThan(visible[1].box.top);
  });
});

it('keeps geographic and unlocated accents separate and never synthesizes a recording location', async () => {
  const local = { code: 'c', name: '丙' };
  const page = mapView({ points: [points[0], local] });
  expect(page.vm.projected.map(({ point }) => point.code)).toEqual(['a']);
  await page.setProps({ selectedId: 'c' });
  expect(page.vm.radial).toBe(true);
  expect(page.vm.projected.map(({ point }) => point.code)).toEqual(['a', 'c']);
  expect(page.text()).toContain('位置不代表地理方位');
  expect(local).toEqual({ code: 'c', name: '丙' });
  await page.setProps({ layer: 'recording', points: [local] });
  expect(page.vm.projected).toHaveLength(0);
  page.unmount();
});
