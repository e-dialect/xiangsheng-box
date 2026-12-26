import { flushPromises, mount } from '@vue/test-utils';
import {
  describe, expect, it, vi,
} from 'vitest';
import * as playback from '@/services/playbackAvailability';
import CharacterReadings from '@/pages/phonology/characters.vue';
import { requestAnnotation } from '@/services/characterLookup';
import { lookupCharacterReadings } from '@/services/entryRecording';
import { getAccentVoices } from '@/services/citySpeech';
import { goRecord, openPage, ROUTES } from '@/services/navigation';

vi.mock('station-materials.json', () => import('../fixtures/stationExample'));

vi.mock('@/services/entryRecording', () => ({ lookupCharacterReadings: vi.fn() }));
vi.mock('@/services/citySpeech', async () => ({
  ...await vi.importActual('@/services/citySpeech'), getAccentVoices: vi.fn().mockResolvedValue({ sites: [] }),
}));
vi.mock('@/services/dialectCapabilities', () => ({
  useDialectCapabilities: () => ({ hasAccentTts: true, hasCityTts: true, hasTtsVoices: true }),
}));
vi.mock('@/services/navigation', async () => ({
  ...await vi.importActual('@/services/navigation'), openPage: vi.fn(), goRecord: vi.fn(),
}));

function page() {
  return mount(CharacterReadings, {
    global: {
      stubs: {
        PageShell: { template: '<div><slot /></div>' },
        BaseForm: { template: '<div><slot /></div>', methods: { validate: () => true } },
        BaseField: true,
        BaseButton: true,
        BaseLoading: true,
        EmptyState: true,
      },
    },
  });
}

describe('逐字查音', () => {
  it('marks a preferred-point projection and keeps an explicit point on actual evidence', async () => {
    const target = { id: 31, name: '江口', qualified_code: '闽.莆仙.莆田.江口' };
    const source = { id: 32, name: '城里', qualified_code: '闽.莆仙.莆田.城里' };
    vi.stubGlobal('uni', { getStorageSync: (key) => ({ id: 7, token: 'session' }[key]) });
    vi.stubGlobal('getApp', () => ({ globalData: { userInfo: { id: 7, primary_dialect: target } } }));
    const wrapper = page();
    try {
      await wrapper.setData({
        rows: [{
          character: '行',
          entries: [{
            id: 1,
            status: 'reviewed',
            writings: ['行'],
            readings: [{
              id: 5,
              dialect: source,
              status: 'reviewed',
              plan_version: 'test',
              plan_romanization: 'gia2',
              ipa: 'gia13',
            }],
            recordings: [],
          }],
        }],
      });
      const inferred = wrapper.get('.reading__inferred');
      expect(inferred.text()).toContain('gie2');
      expect(inferred.text()).toContain('推');
      expect(inferred.text()).not.toContain('gia13');
      await wrapper.setData({ requestedAccent: target.qualified_code });
      expect(wrapper.find('.reading__inferred').exists()).toBe(false);
      expect(wrapper.text()).toContain('暂无词条读音');
    } finally {
      wrapper.unmount();
      vi.unstubAllGlobals();
    }
  });

  it('switches language groups without repeating the root beside each reading', async () => {
    const puxian = {
      name: '莆仙话', qualified_code: '闽.莆仙', path_names: ['闽语', '莆仙话'],
    };
    const canton = {
      name: '广州', qualified_code: '粤.广州', path_names: ['粤语', '广州'],
    };
    const reading = (id, dialect, spelling) => ({
      id, dialect, plan_romanization: spelling, ipa: spelling, status: 'reviewed',
    });
    const local = reading(1, puxian, 'gia2');
    const other = reading(2, canton, 'haang4');
    const wrapper = page();
    await wrapper.setData({
      rows: [{
        character: '行',
        character_readings: [local, other],
        entries: [{
          id: 11,
          summary: '本地词义',
          status: 'reviewed',
          writings: ['行'],
          readings: [local],
          recordings: [],
        }, {
          id: 12,
          summary: '广州词义',
          status: 'reviewed',
          writings: ['行'],
          readings: [other],
          recordings: [],
        }],
      }],
    });
    const tabs = wrapper.get('[aria-label=字音所属方言]').findAll('[role=tab]');
    expect(tabs.map((tab) => tab.text())).toEqual(['莆仙话', '粤语']);
    expect(wrapper.get('.citation').text()).toContain('gia2');
    expect(wrapper.get('.citation').text()).not.toContain('莆仙话');
    expect(wrapper.text()).toContain('本地词义');
    expect(wrapper.text()).not.toContain('广州词义');
    await tabs[1].trigger('click');
    expect(wrapper.get('.citation').text()).toContain('广州');
    expect(wrapper.get('.citation').text()).not.toContain('粤语');
    expect(wrapper.text()).toContain('广州词义');
    expect(wrapper.text()).not.toContain('本地词义');

    await wrapper.setData({ requestedAccent: puxian.qualified_code });
    expect(wrapper.find('[aria-label=字音所属方言]').exists()).toBe(false);
    expect(wrapper.vm.readingAccentLabel).toBe('莆仙话');
    expect(wrapper.get('.citation').text()).toContain('gia2');
    expect(wrapper.get('.citation').text()).not.toContain('haang4');
    wrapper.unmount();
  });

  it('looks up a pair from the accent exercise once, when the form is ready', async () => {
    const wrapper = page();
    lookupCharacterReadings.mockClear().mockResolvedValueOnce([
      { character: '猪', entries: [] }, { character: '知', entries: [] },
    ]);
    CharacterReadings.onLoad.call(wrapper.vm, { text: '猪知' });
    expect(lookupCharacterReadings).not.toHaveBeenCalled();
    await CharacterReadings.onReady.call(wrapper.vm);
    await CharacterReadings.onReady.call(wrapper.vm);
    expect(lookupCharacterReadings).toHaveBeenCalledTimes(1);
    expect(lookupCharacterReadings).toHaveBeenCalledWith('猪知');
    expect(wrapper.vm.rows).toHaveLength(2);
    wrapper.unmount();
  });

  it('annotates a long search with punctuation once and never splits a supplementary character', async () => {
    const text = `${'字'.repeat(31)}𠀀，月亮`;
    const wrapper = page();
    lookupCharacterReadings.mockClear().mockImplementation(async (chunk) => (
      Array.from(chunk, (character) => ({ character, entries: [] }))
    ));
    requestAnnotation(text);
    CharacterReadings.onLoad.call(wrapper.vm, { text });
    await CharacterReadings.onReady.call(wrapper.vm);
    expect(lookupCharacterReadings.mock.calls).toEqual([[`${'字'.repeat(31)}𠀀`], ['，月亮']]);
    expect(wrapper.vm.rows.map((row) => row.character).join('')).toBe(text);
    CharacterReadings.onLoad.call(wrapper.vm, { text });
    await CharacterReadings.onReady.call(wrapper.vm);
    expect(lookupCharacterReadings).toHaveBeenCalledTimes(2);
    wrapper.unmount();
  });

  it('keeps non-character links, oversized inputs and edits local until submitted', async () => {
    lookupCharacterReadings.mockClear();
    const inputs = ['a123', '字。', '字'.repeat(33), ['猪知'], '风'];
    await Promise.all(inputs.map(async (text) => {
      const wrapper = page();
      CharacterReadings.onLoad.call(wrapper.vm, { text });
      if (text === '风') wrapper.vm.form.text = '月';
      await CharacterReadings.onReady.call(wrapper.vm);
      wrapper.unmount();
    }));
    expect(lookupCharacterReadings).not.toHaveBeenCalled();
  });

  it('only sends the lexical variant id as a city book reference', () => {
    const wrapper = page();
    const reading = {
      id: 17,
      dialect: { qualified_code: '闽.莆仙.莆田.城里' },
      status: 'reviewed',
      plan_version: 'pxm-jmch-repair-v1',
      plan_romanization: 'ba5',
      ipa: 'pa21',
      ipa_context: 'citation',
    };
    const entry = { exactWriting: true };
    expect(wrapper.vm.citation('甲', reading).reference).toBeUndefined();
    expect(wrapper.vm.citation('甲', reading, entry).reference)
      .toEqual({ writing: '甲', variant_id: 17, spelling: 'ba5' });
    expect(wrapper.vm.citation('甲', { ...reading, plan_note: '待核' }, entry)).toBeNull();
    wrapper.unmount();
  });

  it('opens a reply for the character entry without presuming the contributor’s reading', () => {
    const wrapper = page();
    wrapper.vm.recordCharacter(42);
    expect(goRecord).toHaveBeenCalledWith({ entry_id: 42 });
    expect(wrapper.vm.recordingCaption({ reading_type: 'colloquial' })).toContain('投稿标注 白读');
    expect(wrapper.vm.recordingCaption({ reading_type: 'unknown' })).not.toContain('投稿标注');
    wrapper.unmount();
  });
  it('ranks exact citation readings and forwards an explicit single-character audition', async () => {
    const local = { id: 11, name: '城关', qualified_code: '闽.莆仙.仙游.城关' };
    const other = { id: 12, name: '城里', qualified_code: '闽.莆仙.莆田.城里' };
    vi.stubGlobal('uni', { getStorageSync: (key) => ({ token: 'test-token', id: 7 }[key] ?? '') });
    vi.stubGlobal('getApp', () => ({ globalData: { userInfo: { id: 7, primary_dialect: local } } }));
    const site = {
      dialect_code: local.qualified_code, id: 'v1', styles: ['citation', 'connected'], notations: ['text'],
    };
    getAccentVoices.mockResolvedValueOnce({ sites: [site] });
    const wrapper = page();
    try {
      const localReading = {
        dialect: local,
        ipa: 'li¹³',
        ipa_context: 'citation',
        plan_romanization: 'li2',
        reading_type: 'literary',
        reading_type_evidence: '测试字书标注',
      };
      await wrapper.setData({
        rows: [{
          character: '字',
          kind: 'han',
          entries: [],
          character_readings: [{ dialect: other, ipa: 'li²⁴' }, localReading],
        }],
      });
      expect(wrapper.text()).toContain('单字表 · 本调');
      expect(wrapper.text()).toContain('仙溪 · 城关');
      expect(wrapper.text()).not.toContain('洋面 · 城里');
      await wrapper.setData({ showOtherAccents: true });
      expect(wrapper.text()).toContain('洋面 · 城里');
      expect(wrapper.vm.accentRows(wrapper.vm.rows[0].character_readings)[0]).toEqual(localReading);
      const disclosure = wrapper.get('.citation__display[role="button"]');
      expect([...disclosure.element.children].slice(0, 3).map((node) => node.textContent.trim()))
        .toEqual(['li2', '字', '文']);
      expect(wrapper.text()).not.toContain('测试字书标注');
      await disclosure.trigger('keydown.enter');
      expect(disclosure.attributes('aria-expanded')).toBe('true');
      expect(wrapper.text()).toContain('测试字书标注');
      const preview = wrapper.getComponent({ name: 'InlinePhonetic' });
      expect(preview.props('iconOnly')).toBe(true);
      expect(disclosure.element.contains(preview.element)).toBe(false);
      expect(preview.props('ttsPayload')).toEqual({
        text: '字', dialect: local.qualified_code, site, ipa: localReading.ipa, style: 'citation',
      });
      expect(wrapper.vm.citation('字', { ...localReading, status: 'disputed' })).toBeNull();
      expect(wrapper.vm.citation('字', { ...localReading, ipa_context: 'connected' })).toBeNull();
      await wrapper.setData({ form: { text: '字音' } });
      await wrapper.setData({ rows: [{ character: '字', entries: [] }] });
      expect(wrapper.vm.sentenceCode).toBe(local.qualified_code);
      await wrapper.setData({ previewOpen: true });
      expect(wrapper.getComponent({ name: 'SpeechSynthesizerSheet' }).props('visible')).toBe(true);
    } finally {
      wrapper.unmount();
      vi.unstubAllGlobals();
    }
  });

  it('invalidates stale responses when input changes, including clearing the field', async () => {
    const wrapper = page();
    await wrapper.setData({ form: { text: '字' } });
    let finish;
    lookupCharacterReadings.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    const request = wrapper.vm.lookup();
    await Promise.resolve();
    await wrapper.setData({ form: { text: '' } });
    finish([{ character: '字' }]);
    await request;
    expect(wrapper.vm.rows).toEqual([]);
    expect(wrapper.vm.loading).toBe(false);
  });

  it('retains input on failure, retries, and opens the source of the selected entry', async () => {
    const wrapper = page();
    await wrapper.setData({ form: { text: '字' } });
    lookupCharacterReadings.mockRejectedValueOnce(new Error('unavailable'));
    await wrapper.vm.lookup();
    expect(wrapper.vm.error).toBe(true);
    expect(wrapper.vm.form.text).toBe('字');
    const row = { character: '字', kind: 'han', entries: [] };
    lookupCharacterReadings.mockResolvedValueOnce([row]);
    await wrapper.vm.lookup();
    expect(lookupCharacterReadings).toHaveBeenLastCalledWith('字');
    expect(wrapper.vm.error).toBe(false);
    expect(wrapper.text()).toContain('尚无这个字的公开词条');
    const missingRecordBtn = wrapper.findAllComponents({ name: 'BaseButton' })
      .find((btn) => btn.attributes('text') === '去录这个字的乡音' || btn.props?.('text') === '去录这个字的乡音');
    expect(missingRecordBtn).toBeDefined();
    goRecord.mockClear();
    missingRecordBtn.vm.$emit('click');
    expect(goRecord).toHaveBeenCalledWith();

    await wrapper.setData({
      rows: [
        { character: '，', kind: 'separator', entries: [] },
        { character: '9', kind: 'other', entries: [] },
      ],
    });
    const nonHanRecordBtn = wrapper.findAllComponents({ name: 'BaseButton' })
      .find((btn) => btn.attributes('text') === '去录这个字的乡音' || btn.props?.('text') === '去录这个字的乡音');
    expect(nonHanRecordBtn).toBeUndefined();

    wrapper.vm.openSources(42);
    expect(openPage).toHaveBeenCalledWith(ROUTES.entryReview, { entry_id: 42 });
    wrapper.unmount();
  });
});

it('retains the contributor attribution and full spoken label on a character recording', async () => {
  const probe = vi.spyOn(playback, 'canPlayRecording').mockResolvedValue(true);
  const wrapper = page();
  try {
    await wrapper.setData({
      rows: [{
        character: '行',
        entries: [{
          id: 1,
          status: 'reviewed',
          writings: ['行'],
          readings: [],
          recordings: [{ id: 3, reading_type: 'colloquial' }],
        }],
      }],
    });
    await flushPromises();
    expect(wrapper.get('.phonetic__text').text()).toContain('投稿标注');
    expect(wrapper.get('.reading-stratum').text()).toBe('白');
    expect(wrapper.get('.phonetic__icon').attributes('aria-label')).toContain('投稿标注 白读');
    probe.mockResolvedValue(false);
    wrapper.vm.rows[0].entries[0].recordings[0].id = 4;
    await flushPromises();
    expect(wrapper.get('.reading-stratum').text()).toBe('白');
    expect(wrapper.find('.phonetic__icon').exists()).toBe(false);
  } finally {
    wrapper.unmount();
    probe.mockRestore();
  }
});
