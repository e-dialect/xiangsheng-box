import { mount } from '@vue/test-utils';
import {
  afterEach, describe, expect, it, vi,
} from 'vitest';
import EntryPhoneticGroup from '@/components/lexicon/EntryPhoneticGroup.vue';
import PitchContourTrack from '@/components/lexicon/PitchContourTrack.vue';
import { groupEntryPhonetics } from '@/utils/entryPhoneticGrouper';
import { rubyColumns } from '@/utils/rubyTone';
import * as platform from '@/services/platform';

const columns = [
  {
    char: '甲',
    citationTone: [2, 4],
    surfaceTone: [4, 4],
    checked: false,
  },
  {
    char: '乙',
    citationTone: [4],
    surfaceTone: [2, 1],
    checked: true,
  },
];

describe('PitchContourTrack', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it('renders H5 SVG curves, 1/3/5 grid lines, stop dot, and full aria-label', () => {
    const view = mount(PitchContourTrack, { props: { columns } });
    expect(view.attributes('role')).toBe('img');
    expect(view.attributes('aria-label')).toBe('甲本调24 → 实读44，乙本调4 → 实读21');
    const svgs = view.findAll('svg');
    expect(svgs).toHaveLength(2);
    expect(svgs[0].findAll('line.pitch-track__grid').map((n) => n.attributes('y1'))).toEqual(['10', '30', '50']);
    expect(svgs[0].find('path.pitch-track__citation').exists()).toBe(true);
    expect(svgs[0].find('path.pitch-track__surface').exists()).toBe(true);
    expect(svgs[0].find('circle.pitch-track__dot').exists()).toBe(false);
    expect(svgs[1].find('circle.pitch-track__dot').attributes('cx')).toBe('54');
    view.unmount();

    const empty = mount(PitchContourTrack, {
      props: { columns: [{ char: '甲', citationTone: [], surfaceTone: [] }] },
    });
    expect(empty.find('.pitch-track').exists()).toBe(false);
    empty.unmount();
  });

  it('draws on a single hi-dpi Canvas 2D on WeChat Mini Program and updates on theme change', async () => {
    vi.spyOn(platform, 'isWechatMiniProgram').mockReturnValue(true);
    const ctx = {
      scale: vi.fn(),
      clearRect: vi.fn(),
      save: vi.fn(),
      restore: vi.fn(),
      beginPath: vi.fn(),
      moveTo: vi.fn(),
      lineTo: vi.fn(),
      bezierCurveTo: vi.fn(),
      arc: vi.fn(),
      stroke: vi.fn(),
      fill: vi.fn(),
      setLineDash: vi.fn(),
      strokeStyle: '',
      fillStyle: '',
    };
    const canvas = { getContext: () => ctx, width: 0, height: 0 };
    const handlers = {};
    const query = {
      in: vi.fn(() => query),
      select: vi.fn(() => query),
      fields: vi.fn((_opts, done) => {
        done({ node: canvas });
        return query;
      }),
      exec: vi.fn(),
    };
    vi.stubGlobal('uni', {
      createSelectorQuery: () => query,
      getWindowInfo: () => ({ pixelRatio: 2 }),
      getStorageSync: () => '',
      $on: (event, fn) => { handlers[event] = fn; },
      $off: vi.fn(),
    });

    const view = mount(PitchContourTrack, { props: { columns } });
    await view.vm.$nextTick();

    expect(view.find('canvas').exists()).toBe(true);
    expect(view.find('svg').exists()).toBe(false);
    expect(canvas.width).toBe(260);
    expect(canvas.height).toBe(72);
    expect(ctx.scale).toHaveBeenCalledWith(2, 2);
    expect(ctx.setLineDash).toHaveBeenCalledWith([4, 3]);
    expect(ctx.setLineDash).toHaveBeenCalledWith([]);
    expect(ctx.bezierCurveTo).toHaveBeenCalled();
    expect(ctx.arc).toHaveBeenCalled();

    handlers['theme-change']({ resolved: 'dark' });
    await view.vm.$nextTick();
    expect(ctx.clearRect).toHaveBeenCalledTimes(2);
    view.unmount();
  });

  it('mounts inside EntryPhoneticGroup only when non-compact and pitch exists', () => {
    const [withPitch] = groupEntryPhonetics({
      id: 30,
      display_writing: '甲',
      pronunciation_variants: [{
        id: 1,
        status: 'reviewed',
        plan_romanization: 'ka2',
        plan_note: '测试说明',
        syllables: [{ char: '甲', citation_tone: '24', surface_tone: '44' }],
      }],
    });
    const full = mount(EntryPhoneticGroup, {
      props: { group: withPitch },
      global: { stubs: { InlinePhonetic: true } },
    });
    expect(full.findComponent(PitchContourTrack).exists()).toBe(true);
    expect(full.find('.phonetic-group__reading').attributes('aria-expanded')).toBe('false');
    full.unmount();

    const stage = () => mount(EntryPhoneticGroup, {
      props: { group: withPitch, readingOnly: true },
      global: { stubs: { BreathingRubyBlock: true, PitchContourTrack: true } },
    });
    const browser = stage();
    expect(browser.findComponent(PitchContourTrack).exists()).toBe(false);
    browser.unmount();

    vi.spyOn(platform, 'isWechatMiniProgram').mockReturnValue(true);
    const mini = stage();
    expect(mini.getComponent(PitchContourTrack).props('columns')[0].citationTone).toEqual([2, 4]);
    mini.unmount();

    const compact = mount(EntryPhoneticGroup, {
      props: { group: withPitch, compact: true },
      global: { stubs: { InlinePhonetic: true } },
    });
    expect(compact.findComponent(PitchContourTrack).exists()).toBe(false);
    compact.unmount();

    const [withoutPitch] = groupEntryPhonetics({
      id: 31,
      display_writing: '甲',
      pronunciation_variants: [{
        id: 2,
        status: 'reviewed',
        plan_romanization: 'ka2',
      }],
    });
    const plain = mount(EntryPhoneticGroup, {
      props: { group: withoutPitch },
      global: { stubs: { InlinePhonetic: true } },
    });
    expect(plain.findComponent(PitchContourTrack).exists()).toBe(false);
    plain.unmount();
  });

  it('draws checked-tone short width and endpoint dot for citation-only stop-final IPA', () => {
    const checkedColumns = rubyColumns({
      entry: { display_writing: '甲' },
      writing: '甲',
      spelling: 'kaʔ21',
      marks: [],
      reading: {
        id: 22,
        status: 'reviewed',
        ipa: '/kaʔ²¹/',
        ipa_context: 'citation',
      },
    });
    const view = mount(PitchContourTrack, { props: { columns: checkedColumns } });
    expect(view.attributes('aria-label')).toBe('甲本调21');
    const citationPath = view.get('path.pitch-track__citation').attributes('d');
    expect(citationPath).toMatch(/\s54 50$/u);
    const dot = view.get('circle.pitch-track__dot');
    expect(dot.attributes('cx')).toBe('54');
    expect(dot.attributes('cy')).toBe('50');
    view.unmount();
  });
});
