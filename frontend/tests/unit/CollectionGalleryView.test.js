import { flushPromises, mount } from '@vue/test-utils';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import CollectionBoxView from '@/components/collections/CollectionBoxView.vue';
import CollectionGalleryGrid from '@/components/collections/CollectionGalleryGrid.vue';
import CollectionDetails from '@/components/details/CollectionDetailBody.vue';
import DialectTreeFilterBar from '@/components/DialectTreeFilterBar.vue';
import EmptyState from '@/components/EmptyState.vue';
import CulturalMediaFigure from '@/components/lexicon/CulturalMediaFigure.vue';
import InlinePhonetic from '@/components/lexicon/InlinePhonetic.vue';
import RubyWordBlock from '@/components/lexicon/RubyWordBlock.vue';
import {
  officialCollectionShareMessage,
  openQQSharedContent,
  publicPageShareMessage,
} from '@/services/contentShare';
import { layoutState } from '@/services/layoutState';
import { getLexiconTopic, listExpressions } from '@/services/lexicon';
import { loadLocalMaterials } from '@/services/localTools';
import { ROUTES } from '@/services/navigation';
import kinshipFixture from '../fixtures/kinship';

vi.mock('@/services/lexicon', async (importOriginal) => ({
  ...await importOriginal(),
  getLexiconTopic: vi.fn(),
  listExpressions: vi.fn(),
}));
vi.mock('@/services/localTools', async (importOriginal) => ({
  ...await importOriginal(),
  loadLocalMaterials: vi.fn(),
}));
vi.mock('@/services/authGuard', () => ({
  requireAuth: vi.fn(() => true),
}));

const sampleMedia = {
  url: 'https://media.example.test/files/assets/44444444-4444-4444-4444-444444444444/',
  thumb_url: 'https://media.example.test/files/assets/44444444-4444-4444-4444-444444444444/?variant=thumb',
  alt: '红团礼饼木印',
  credit: '乡土摄',
  license: 'cc-by-4.0',
  license_label: 'CC BY 4.0',
  license_note: '署名共享',
};

const cityDialect = {
  id: 11,
  name: '莆田城里',
  qualified_code: '闽.莆仙.莆田.城里',
};
const xianyouDialect = {
  id: 12,
  name: '仙游城关',
  qualified_code: '闽.莆仙.仙游.城关',
};

const foodTopic = {
  id: 21,
  slug: 'official-food',
  title: '传统食俗',
  description: '节庆糕点与日常吃食',
  concept_count: 3,
  recorded_concept_count: 2,
};

const conceptWithMedia = {
  id: 101,
  code: 'hongtuan',
  label: '红团',
  definition: '莆仙年节蒸制的红色糯米印糕',
  media: sampleMedia,
  preview_variants: [
    {
      place_label: '莆田城里',
      headword: '红团',
      pinyin: 'hong2 tuan2',
      ipa: 'høŋ24 tʰuaŋ24',
      featured_recording_id: 501,
      dialect: cityDialect,
    },
    {
      place_label: '仙游城关',
      headword: '红团仔',
      pinyin: 'ang2 tuan2 a3',
      ipa: 'aŋ24 tʰuaŋ24 a42',
      featured_recording_id: 502,
      dialect: xianyouDialect,
    },
  ],
};

const conceptWithoutMedia = {
  id: 102,
  code: 'mianxian',
  label: '索面',
  definition: '传统手工细长发酵寿面',
  preview_variants: [
    {
      place_label: '仙游城关',
      headword: '面线',
      pinyin: 'mi5 sua5',
      ipa: 'mi21 ɬua21',
      featured_recording_id: 503,
      dialect: xianyouDialect,
    },
  ],
};

const silentConcept = {
  id: 103,
  code: 'baiguo',
  label: '白粿',
  definition: '粳米舂捣而成的年节米糕',
  preview_variants: [],
};

const buttonStub = {
  name: 'BaseButton',
  props: ['text', 'variant', 'loading', 'disabled', 'ariaPressed', 'ariaLabel'],
  emits: ['click'],
  template: '<button type="button" :disabled="disabled" :data-variant="variant" :aria-pressed="ariaPressed" :aria-label="ariaLabel" @click="!disabled && $emit(\'click\')"><slot>{{ text }}</slot></button>',
};

const popupStub = {
  props: ['visible', 'placement'],
  emits: ['visible-change'],
  template: '<div v-if="visible" class="popup-stub"><slot /></div>',
};

const iconStub = {
  props: ['name', 'ariaHidden'],
  template: '<i class="t-icon-stub" :data-name="name" :aria-hidden="String(ariaHidden)" />',
};

const phoneticStub = {
  name: 'InlinePhonetic',
  props: {
    recordingId: { type: [Number, String], default: null },
    shared: Boolean,
    size: { type: String, default: 'md' },
    iconOnly: Boolean,
    label: { type: String, default: '' },
  },
  setup() {
    const stopPlayback = vi.fn();
    return { stopPlayback };
  },
  template: '<div class="phonetic-stub" :data-recording-id="recordingId" :data-size="size" :data-shared="String(shared)" :data-icon-only="String(iconOnly)"><slot /></div>',
};

const savedLayout = {
  isSplitView: layoutState.isSplitView,
  width: layoutState.width,
};

function findButton(root, label) {
  return root.findAll('button, [role="button"]').find(
    (node) => node.text().trim() === label || node.attributes('aria-label') === label,
  );
}

describe('图文集盒图鉴画廊点播视图', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    Object.assign(layoutState, { isSplitView: false, width: 390 });
    globalThis.uni = {
      navigateTo: vi.fn(),
      reLaunch: vi.fn(),
      previewImage: vi.fn(),
      showToast: vi.fn(),
      getStorageSync: vi.fn(() => ''),
    };
  });

  afterEach(() => {
    Object.assign(layoutState, savedLayout);
    vi.unstubAllGlobals();
  });

  it('supports CulturalMediaFigure cover variant with credit capsule and isolated dialog click', async () => {
    const cardClick = vi.fn();
    const wrapper = mount({
      components: { CulturalMediaFigure },
      data: () => ({ media: sampleMedia }),
      methods: { cardClick },
      template: '<div @click="cardClick"><CulturalMediaFigure :media="media" variant="cover" /></div>',
    }, {
      global: {
        stubs: {
          TPopup: popupStub,
          BaseButton: buttonStub,
        },
      },
    });

    const figure = wrapper.getComponent(CulturalMediaFigure);
    expect(figure.classes()).toContain('cultural-media--cover');
    expect(figure.get('.cultural-media__pill').text()).toBe('乡土摄 · CC BY 4.0');
    expect(figure.find('.cultural-media__meta').exists()).toBe(false);

    await figure.get('.cultural-media__trigger').trigger('click');
    expect(cardClick).not.toHaveBeenCalled();

    const dialog = figure.get('[role="dialog"]');
    expect(dialog.text()).toContain('红团礼饼木印');
    expect(dialog.text()).toContain('来源：乡土摄');
    expect(dialog.text()).toContain('许可：CC BY 4.0');
    wrapper.unmount();
  });

  it('preserves default activeMode and switches TOPIC_MODES to gallery view', async () => {
    getLexiconTopic.mockResolvedValue({
      topic: foodTopic,
      results: [conceptWithMedia, conceptWithoutMedia, silentConcept],
      next: null,
    });

    const view = mount(CollectionBoxView, {
      props: { topicId: 21, mode: '' },
      global: {
        stubs: {
          BaseButton: buttonStub,
          BaseField: true,
          BaseLoading: true,
          TIcon: iconStub,
          TPopup: popupStub,
          InlinePhonetic: phoneticStub,
        },
      },
    });
    await flushPromises();

    expect(view.vm.activeMode).toBe('comparison');
    expect(view.findComponent(CollectionGalleryGrid).exists()).toBe(false);
    expect(findButton(view, '跨地概念')).toBeDefined();
    expect(findButton(view, '词条发音卡')).toBeDefined();
    const galleryBtn = findButton(view, '图鉴画廊');
    expect(galleryBtn).toBeDefined();

    await galleryBtn.trigger('click');
    expect(view.emitted('update:mode')?.[0]).toEqual(['gallery']);

    await view.setProps({ mode: 'gallery' });
    await flushPromises();

    expect(view.vm.activeMode).toBe('gallery');
    expect(view.classes()).toContain('collection-box--gallery');
    expect(view.findComponent(CollectionGalleryGrid).exists()).toBe(true);
    expect(view.emitted('metadata')?.at(-1)?.[0]).toMatchObject({
      title: '传统食俗',
      mode: 'gallery',
      kinship: false,
    });
    view.unmount();
  });

  it('renders cover image, themed xuan-paper fallback, RubyWordBlock, InlinePhonetic and EmptyState', async () => {
    const empty = mount(CollectionGalleryGrid, {
      props: { concepts: [], emptyTitle: '这个集盒暂未收录概念' },
      global: {
        stubs: {
          BaseButton: buttonStub,
          TIcon: iconStub,
        },
      },
    });
    expect(empty.getComponent(EmptyState).props('title')).toBe('这个集盒暂未收录概念');
    empty.unmount();

    const grid = mount(CollectionGalleryGrid, {
      props: {
        topic: foodTopic,
        concepts: [conceptWithMedia, conceptWithoutMedia, silentConcept],
      },
      global: {
        stubs: {
          BaseButton: buttonStub,
          TIcon: iconStub,
          TPopup: popupStub,
          InlinePhonetic: phoneticStub,
        },
      },
    });

    expect(grid.classes()).toContain('gallery-grid--themed');
    expect(grid.classes()).toContain('gallery-grid--tone-food');

    const cards = grid.findAll('.gallery-card');
    expect(cards).toHaveLength(3);

    // Card 1: cover media + lead RubyWordBlock + lead & secondary InlinePhonetic
    const coverFigure = cards[0].getComponent(CulturalMediaFigure);
    expect(coverFigure.props('variant')).toBe('cover');
    expect(cards[0].find('.gallery-card__poster').exists()).toBe(false);
    const leadRuby = cards[0].getComponent(RubyWordBlock);
    expect(leadRuby.props('writing')).toBe('红团');
    expect(leadRuby.props('spelling')).toBe('hong2 tuan2');
    expect(cards[0].get('.gallery-card__place').text()).toBe('莆田城里');
    expect(cards[0].get('.gallery-card__ipa').text()).toBe('[høŋ24 tʰuaŋ24]');
    expect(cards[0].text()).toContain('莆仙年节蒸制的红色糯米印糕');

    const card1Players = cards[0].findAllComponents(InlinePhonetic);
    expect(card1Players).toHaveLength(2);
    expect(card1Players[0].props()).toMatchObject({
      recordingId: 501,
      shared: true,
      size: 'md',
    });
    expect(card1Players[1].props()).toMatchObject({
      recordingId: 502,
      shared: true,
      size: 'sm',
      iconOnly: true,
    });
    expect(cards[0].get('.gallery-card__more').text()).toContain('仙游城关');
    expect(cards[0].get('.gallery-card__more').text()).toContain('红团仔');

    // Card 1 image load failure falls back cleanly to themed xuan-paper poster
    await coverFigure.get('image.cultural-media__image').trigger('error');
    expect(cards[0].find('.gallery-card__poster').exists()).toBe(true);

    // Card 2: themed xuan-paper fallback header when media is absent
    expect(cards[1].findComponent(CulturalMediaFigure).exists()).toBe(false);
    const poster = cards[1].get('.gallery-card__poster');
    expect(poster.get('.gallery-card__poster-glyph').text()).toBe('面线');
    expect(poster.get('.t-icon-stub').attributes('data-name')).toBe('noodle');
    expect(cards[1].getComponent(RubyWordBlock).props('writing')).toBe('面线');

    // Card 3: concept without preview_variants renders headline and definition cleanly
    expect(cards[2].findComponent(RubyWordBlock).exists()).toBe(false);
    expect(cards[2].findComponent(InlinePhonetic).exists()).toBe(false);
    expect(cards[2].get('.gallery-card__headline').text()).toBe('白粿');
    expect(cards[2].text()).toContain('粳米舂捣而成的年节米糕');

    grid.unmount();
  });

  it('filters gallery cards by dialect tree prefix and stops active audio playback', async () => {
    getLexiconTopic.mockResolvedValue({
      topic: foodTopic,
      results: [conceptWithMedia, conceptWithoutMedia, silentConcept],
      next: null,
    });

    const view = mount(CollectionBoxView, {
      props: { topicId: 21, mode: 'gallery' },
      global: {
        stubs: {
          BaseButton: buttonStub,
          BaseField: true,
          BaseLoading: true,
          TIcon: iconStub,
          TPopup: popupStub,
          InlinePhonetic: phoneticStub,
        },
      },
    });
    await flushPromises();

    const grid = view.getComponent(CollectionGalleryGrid);
    expect(grid.findAll('.gallery-card')).toHaveLength(3);
    const firstPlayer = grid.findAllComponents(InlinePhonetic)[0];

    const filterBar = view.getComponent(DialectTreeFilterBar);
    filterBar.vm.$emit('update:modelValue', '闽.莆仙.仙游');
    await flushPromises();

    expect(firstPlayer.vm.stopPlayback).toHaveBeenCalled();
    const filteredCards = grid.findAll('.gallery-card');
    expect(filteredCards).toHaveLength(2);
    expect(filteredCards[0].getComponent(RubyWordBlock).props('writing')).toBe('红团仔');
    expect(filteredCards[0].get('.gallery-card__place').text()).toBe('仙游城关');
    expect(filteredCards[1].getComponent(RubyWordBlock).props('writing')).toBe('面线');
    view.unmount();
  });

  it('handles 各地说法 navigation and 我来录 expression lookup, cache reuse, and concept fallback', async () => {
    getLexiconTopic.mockResolvedValue({
      topic: foodTopic,
      results: [conceptWithMedia, silentConcept],
      next: null,
    });
    listExpressions
      .mockResolvedValueOnce({
        results: [
          {
            id: 11,
            entry_id: 308,
            writing: '红团',
            status: 'reviewed',
            region: cityDialect,
            pronunciations: [
              {
                id: 41,
                region: cityDialect,
                plan_version: 'pxm-1',
                plan_romanization: 'hong2 tuan2',
                status: 'reviewed',
              },
            ],
            recordings: [{ id: 501, region: cityDialect }],
          },
        ],
        next: null,
      })
      .mockResolvedValueOnce({
        results: [],
        next: null,
      });

    const view = mount(CollectionBoxView, {
      props: { topicId: 21, mode: 'gallery' },
      global: {
        stubs: {
          BaseButton: buttonStub,
          BaseField: true,
          BaseLoading: true,
          TIcon: iconStub,
          TPopup: popupStub,
          InlinePhonetic: phoneticStub,
        },
      },
    });
    await flushPromises();

    const cards = view.findAll('.gallery-card');
    await findButton(cards[0], '各地说法').trigger('click');
    expect(globalThis.uni.navigateTo).toHaveBeenCalledWith({
      url: '/pages/concepts/details?code=hongtuan',
    });

    await findButton(cards[0], '我来录').trigger('click');
    await flushPromises();
    expect(listExpressions).toHaveBeenCalledTimes(1);
    expect(listExpressions).toHaveBeenCalledWith(101, 1);
    expect(view.emitted('record')?.[0]).toEqual([308]);

    // Second tap reuses cached expressions without another API request
    await findButton(cards[0], '我来录').trigger('click');
    await flushPromises();
    expect(listExpressions).toHaveBeenCalledTimes(1);
    expect(view.emitted('record')).toHaveLength(2);

    // Concept without reviewed entries falls back to opening the concept detail page
    globalThis.uni.navigateTo.mockClear();
    await findButton(cards[1], '我来录').trigger('click');
    await flushPromises();
    expect(listExpressions).toHaveBeenCalledWith(103, 1);
    expect(globalThis.uni.navigateTo).toHaveBeenCalledWith({
      url: '/pages/concepts/details?code=baiguo',
    });
    view.unmount();
  });

  it('resolves the exact second-page clip and rejects mismatched or ambiguous targets', async () => {
    const row = {
      entry_id: 42,
      writing: '红团',
      region: cityDialect,
      recordings: [{ id: 501, region: cityDialect }],
    };
    const other = { ...row, entry_id: 21, recordings: [{ id: 502, region: xianyouDialect }] };
    const grid = mount(CollectionGalleryGrid, {
      props: { concepts: [conceptWithMedia], expressions: { 101: { rows: [other], next: '?page=2' } } },
      global: { stubs: { BaseButton: buttonStub, InlinePhonetic: true, TIcon: iconStub } },
    });
    listExpressions.mockResolvedValueOnce({ results: [other], next: '?page=2' })
      .mockResolvedValueOnce({ results: [row], next: null });
    const record = () => findButton(grid.get('.gallery-card'), '我来录').trigger('click');
    await record();
    await flushPromises();
    expect(listExpressions).toHaveBeenCalledWith(101, 2);
    expect(grid.emitted('record')).toEqual([[42]]);
    await grid.setProps({ activePrefix: xianyouDialect.qualified_code });
    await record();
    expect(grid.emitted('open-concept')).toHaveLength(1);
    await grid.setProps({ activePrefix: '', expressions: { 101: { rows: [row, { ...row, entry_id: 43 }] } } });
    await record();
    await grid.setProps({ expressions: { 101: { rows: [other] } } });
    await record();
    expect(grid.emitted('open-concept')).toHaveLength(3);
    expect(grid.emitted('record')).toHaveLength(1);
    grid.unmount();
  });

  it('discards a late response after changing filters', async () => {
    let finish;
    listExpressions.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    const grid = mount(CollectionGalleryGrid, {
      props: { concepts: [conceptWithMedia] },
      global: { stubs: { BaseButton: buttonStub, InlinePhonetic: true, TIcon: iconStub } },
    });
    await findButton(grid.get('.gallery-card'), '我来录').trigger('click');
    await grid.setProps({ activePrefix: xianyouDialect.qualified_code });
    finish({ results: [] });
    await flushPromises();
    expect(grid.emitted('open-concept')).toBeUndefined();
    expect(grid.emitted('record')).toBeUndefined();
    grid.unmount();
  });

  it('wires options.mode=gallery in CollectionDetailBody and generates mode=gallery share links', async () => {
    getLexiconTopic.mockResolvedValue({
      topic: foodTopic,
      results: [conceptWithMedia],
      next: null,
    });
    listExpressions.mockResolvedValueOnce({
      results: [{
        id: 1,
        entry_id: 308,
        writing: '红团',
        region: cityDialect,
        recordings: [{ id: 501, region: cityDialect }],
      }],
      next: null,
    });

    const detail = mount(CollectionDetails, {
      props: {
        routeParams: {
          topic_id: '21',
          mode: 'gallery',
          dialect: '闽.莆仙',
        },
        routeActive: true,
      },
      global: {
        stubs: {
          PageShell: { template: '<main><slot /></main>' },
          BaseButton: buttonStub,
          BaseField: true,
          BaseLoading: true,
          TIcon: iconStub,
          TPopup: popupStub,
          InlinePhonetic: phoneticStub,
        },
      },
    });
    await flushPromises();

    expect(detail.vm.officialMode).toBe('gallery');
    const boxView = detail.getComponent(CollectionBoxView);
    expect(boxView.props('mode')).toBe('gallery');
    expect(detail.findComponent(CollectionGalleryGrid).exists()).toBe(true);

    expect(detail.vm.shareMessage).toMatchObject({
      path: '/pages/collections/details?mode=gallery&topic_id=21&dialect=%E9%97%BD.%E8%8E%86%E4%BB%99',
    });

    expect(officialCollectionShareMessage({
      topicId: 21,
      title: '传统食俗',
      mode: 'gallery',
      dialect: '闽.莆仙',
    })).toMatchObject({
      path: '/pages/collections/details?mode=gallery&topic_id=21&dialect=%E9%97%BD.%E8%8E%86%E4%BB%99',
      query: 'mode=gallery&topic_id=21&dialect=%E9%97%BD.%E8%8E%86%E4%BB%99',
    });

    expect(publicPageShareMessage(ROUTES.collectionDetail, {}, {
      official: true,
      topicId: 21,
      officialMetadata: { title: '传统食俗', mode: 'gallery' },
    }).path).toBe('/pages/collections/details?mode=gallery&topic_id=21');

    vi.stubGlobal('getCurrentPages', () => []);
    openQQSharedContent({
      box_share: 'collection',
      topic_id: '21',
      mode: 'gallery',
    });
    expect(globalThis.uni.reLaunch).toHaveBeenCalledWith({
      url: '/pages/collections/details?mode=gallery&topic_id=21',
    });

    await findButton(detail.get('.gallery-card'), '我来录').trigger('click');
    await flushPromises();
    expect(globalThis.uni.navigateTo).toHaveBeenCalledWith({
      url: '/pages/recordings/create?entry_id=308',
    });
    detail.unmount();
  });

  it('supports gallery pagination and reuses CollectionBoxView expanded expressions without split restoration', async () => {
    Object.assign(layoutState, { isSplitView: true, width: 960 });
    getLexiconTopic
      .mockResolvedValueOnce({
        topic: foodTopic,
        results: [conceptWithMedia],
        next: 2,
      })
      .mockResolvedValueOnce({
        topic: foodTopic,
        results: [conceptWithoutMedia],
        next: null,
      });

    const view = mount(CollectionBoxView, {
      props: {
        topicId: 21,
        mode: 'gallery',
        initialConcept: 'mianxian',
      },
      global: {
        stubs: {
          BaseButton: buttonStub,
          BaseField: true,
          BaseLoading: true,
          TIcon: iconStub,
          TPopup: popupStub,
          InlinePhonetic: phoneticStub,
        },
      },
    });
    await flushPromises();

    expect(view.vm.wideList).toBe(false);
    expect(view.vm.restoring).toBe(false);
    expect(view.findAll('.gallery-card')).toHaveLength(1);

    // Pre-populate CollectionBoxView expanded cache and verify reuse without listExpressions call
    view.vm.expanded[101] = {
      loading: false,
      error: false,
      rows: [{
        id: 1,
        entry_id: 409,
        writing: '红团',
        region: cityDialect,
        recordings: [{ id: 501, region: cityDialect }],
      }],
    };
    await view.vm.$nextTick();
    await findButton(view.get('.gallery-card'), '我来录').trigger('click');
    await flushPromises();
    expect(listExpressions).not.toHaveBeenCalled();
    expect(view.emitted('record')?.[0]).toEqual([409]);

    // Load more pagination in gallery mode
    await findButton(view, '加载更多').trigger('click');
    await flushPromises();
    expect(view.findAll('.gallery-card')).toHaveLength(2);
    expect(findButton(view, '加载更多')).toBeUndefined();
    view.unmount();
  });

  it('offers 录下我们村的叫法 in kinship calculator for bound, missingWord, and rolePending results', async () => {
    const content = kinshipFixture();
    const father = content.nodes.find(({ id }) => id === 'father');
    father.terms = [{ text: '郎罢', status: 'bound', entry_id: 612 }];
    const son = content.nodes.find(({ id }) => id === 'son');
    son.terms = [{ text: '囝', status: 'missingWord' }];
    const daughter = content.nodes.find(({ id }) => id === 'daughter');
    daughter.terms = [{ status: 'rolePending' }];

    loadLocalMaterials.mockResolvedValue({
      dialect: xianyouDialect,
      packs: {
        kinship: {
          title: '莆仙亲属称谓',
          version: 'fixture-v1',
          content,
        },
      },
    });

    const view = mount(CollectionBoxView, {
      props: {
        preset: 'kinship',
        mode: 'calculator',
        dialect: xianyouDialect.qualified_code,
      },
      global: {
        stubs: {
          BaseButton: buttonStub,
          BaseField: true,
          BaseLoading: true,
          TIcon: iconStub,
          TPopup: popupStub,
          InlinePhonetic: phoneticStub,
        },
      },
    });
    await flushPromises();

    // No recording CTA before calculating a relation
    expect(findButton(view, '录下我们村的叫法')).toBeUndefined();

    // 1. Bound entry result carries entry_id + dialect_id to ROUTES.record
    await findButton(view, '父亲').trigger('click');
    expect(view.emitted('result-change')?.at(-1)).toEqual([{ code: 'kin-father', label: '父亲' }]);
    const recordBtn = findButton(view, '录下我们村的叫法');
    expect(recordBtn).toBeDefined();
    await recordBtn.trigger('click');
    expect(globalThis.uni.navigateTo).toHaveBeenLastCalledWith({
      url: '/pages/recordings/create?entry_id=612&dialect_id=12',
    });

    // 2. missingWord result jumps to free recording at ROUTES.record
    await findButton(view, '清空关系').trigger('click');
    expect(findButton(view, '录下我们村的叫法')).toBeUndefined();
    globalThis.uni.navigateTo.mockClear();

    await findButton(view, '儿子').trigger('click');
    expect(view.text()).toContain('暂缺关联词条录音');
    await findButton(view, '录下我们村的叫法').trigger('click');
    expect(globalThis.uni.navigateTo).toHaveBeenLastCalledWith({
      url: '/pages/recordings/create',
    });

    // 3. rolePending result also jumps to free recording at ROUTES.record
    await findButton(view, '清空关系').trigger('click');
    globalThis.uni.navigateTo.mockClear();

    await findButton(view, '女儿').trigger('click');
    expect(view.text()).toContain('当地称谓待核定');
    await findButton(view, '录下我们村的叫法').trigger('click');
    expect(globalThis.uni.navigateTo).toHaveBeenLastCalledWith({
      url: '/pages/recordings/create',
    });
    view.unmount();
  });
});
