import { shallowMount } from '@vue/test-utils';
import {
  afterEach, beforeEach, expect, it, vi,
} from 'vitest';
import BaseButton from '@/components/BaseButton.vue';
import InlinePhonetic from '@/components/lexicon/InlinePhonetic.vue';
import EntryRecordingCard from '@/components/EntryRecordingCard.vue';
import RubyWordBlock from '@/components/lexicon/RubyWordBlock.vue';
import RecordingContext from '@/components/RecordingContext.vue';
import recordingAudio from '@/services/recordingMedia';
import { playManaged } from '@/utils/audio';

vi.mock('station-materials.json', () => import('../fixtures/stationExample'));


vi.mock('@/utils/audio', () => ({
  onExternalStop: vi.fn(() => vi.fn()),
  playManaged: vi.fn(),
  stopManagedAudio: vi.fn(),
}));
vi.mock('@/services/recordingMedia', () => ({ default: vi.fn() }));

function mountCard(audioUrl) {
  return shallowMount(EntryRecordingCard, {
    props: {
      recording: { id: 1, audio_url: audioUrl, original_gloss: '示例乡音' },
      detailLink: false,
    },
  });
}

beforeEach(() => {
  vi.clearAllMocks();
});

afterEach(() => vi.unstubAllGlobals());

it('keeps playback failure next to the recording and clears it when retrying', async () => {
  playManaged.mockReturnValue({ src: '/sample.mp3' });
  const card = mountCard('/sample.mp3');
  const button = card.getComponent(BaseButton);
  button.vm.$emit('click');
  await card.vm.$nextTick();
  playManaged.mock.calls[0][1].onError();
  await card.vm.$nextTick();
  expect(card.get('[role="status"]').text()).toContain('录音暂时无法播放');
  expect(button.props()).toMatchObject({ text: '', icon: 'refresh' });

  button.vm.$emit('click');
  await card.vm.$nextTick();
  expect(playManaged).toHaveBeenCalledTimes(2);
  expect(card.get('[role="status"]').text()).toBe('');
  card.unmount();
});

it('retains the missing audio status without a playback control', () => {
  const card = mountCard('');
  expect(card.findComponent(BaseButton).exists()).toBe(false);
  expect(card.get('[role="status"]').text()).toContain('暂无可播放的录音');
  expect(playManaged).not.toHaveBeenCalled();
  card.unmount();
});

it('uses a distinct accessible reading description for each instance of the same clip', () => {
  const props = {
    listenFeed: true,
    recording: {
      id: 11,
      original_writing: '巴适',
      pronunciation: { source: 'entry', pinyin: 'ba1shi4' },
    },
  };
  const cards = [shallowMount(EntryRecordingCard, { props }), shallowMount(EntryRecordingCard, { props })];
  try {
    const ids = cards.map((card) => {
      const link = card.get('[aria-label="查看录音详情 巴适"]');
      const id = link.attributes('aria-describedby');
      expect(id).toBeTruthy();
      expect(link.find(`#${id}`).exists()).toBe(true);
      return id;
    });
    expect(new Set(ids).size).toBe(2);
  } finally {
    cards.forEach((card) => card.unmount());
  }
});

it('preserves the primary play control and the single author-row detail link', () => {
  const card = shallowMount(EntryRecordingCard, {
    props: { recording: { id: 1, audio_url: '/sample.mp3', duration_ms: 2500 } },
  });
  const play = card.get('.recording-card__actions').getComponent(BaseButton);
  expect(play.props()).toMatchObject({ size: 'medium', icon: 'voice-human', disabled: false });
  expect(card.get('.recording-card__duration').text()).toBe('3 秒');
  expect(card.findAllComponents(BaseButton).filter((button) => button.props('text') === '录音详情')).toHaveLength(1);
  expect(card.get('.recording-card__author').getComponent(BaseButton).props('text')).toBe('录音详情');
  const actions = card.get('.recording-card__actions').element;
  expect(actions.nextElementSibling.getAttribute('role')).toBe('status');
  card.unmount();
});

it.each([true, false])('uses the controlled playback API when visibility=%s', async (visibility) => {
  vi.stubGlobal('uni', { getStorageSync: vi.fn(() => 'fixture-token') });
  const id = '7686022a-0f46-4ca0-be76-b5b580f97476';
  const release = vi.fn();
  recordingAudio.mockResolvedValue({ source: 'blob:controlled-audio', release });
  playManaged.mockReturnValue({ src: 'blob:controlled-audio' });
  const card = shallowMount(EntryRecordingCard, {
    props: {
      recording: {
        id: 1, media_id: id, visibility, audio_url: 'https://fixture.invalid/original',
      },
    },
  });
  await card.vm.toggleAudio();
  expect(recordingAudio).toHaveBeenCalledWith(id, { requireLogin: !visibility });
  expect(playManaged).toHaveBeenCalledWith('blob:controlled-audio', expect.any(Object));
  card.unmount();
  expect(release).toHaveBeenCalledOnce();
});

function mountCircleRow(overrides = {}) {
  return shallowMount(EntryRecordingCard, {
    props: {
      circleRow: true,
      conciseContext: true,
      recording: {
        id: 2,
        status: 'published',
        visibility: true,
        recording_type: 'word',
        audio_url: '/clip.mp3',
        original_gloss: '短释义',
        recorder: { nickname: '示例讲者' },
        usage_dialect: { id: 9, name: '城里', qualified_code: '闽.莆仙.莆田.城里' },
        entry_links: [{ entry: { id: 14, display_writing: '示例词' } }],
        ...overrides,
      },
    },
    global: { stubs: { RecordingContext: false } },
  });
}

it('keeps local accent, gloss and playback visible, and opens the attached entry directly', async () => {
  const card = mountCircleRow();
  const buttons = card.findAllComponents(BaseButton);
  expect(buttons.map((button) => button.props('text'))).toEqual(['', '看词条', '更多']);
  expect(card.get('.recording-card__dialect').text()).toBe('荔城微片');
  expect(card.get('.recording-card__title').text()).toBe('示例词');
  expect(card.get('.recording-card__gloss').text()).toBe('短释义');
  expect(card.get('.recording-card__byline').text()).toContain('示例讲者');
  expect(card.text()).not.toMatch(/原始大意|公开|暂未补充/);
  playManaged.mockReturnValue({ src: '/clip.mp3' });
  buttons[0].vm.$emit('click');
  await card.vm.$nextTick();
  expect(buttons[0].props('icon')).toBe('stop-circle');
  expect(buttons[0].props('ariaLabel')).toContain('停止真人录音');
  buttons[1].vm.$emit('click');
  expect(card.emitted('open-entry')).toEqual([[14]]);
  card.unmount();
});

it('opens recording details from the card or keyboard without hijacking action clicks', async () => {
  const navigateTo = vi.fn();
  vi.stubGlobal('uni', { navigateTo });
  const card = mountCircleRow();
  await card.get('.recording-card__actions').trigger('click');
  expect(navigateTo).not.toHaveBeenCalled();
  await card.get('.recording-card__gloss').trigger('click');
  expect(navigateTo).toHaveBeenCalledWith({ url: '/pages/recordings/details?id=2' });
  await card.get('.recording-card__title').trigger('keydown', { key: 'Enter' });
  expect(navigateTo).toHaveBeenCalledTimes(2);
  await card.setProps({ detailLink: false });
  await card.trigger('click');
  expect(navigateTo).toHaveBeenCalledTimes(2);
  card.unmount();
});

it('retains the stated rights and reveals detail and contribution actions on demand', async () => {
  const card = mountCircleRow({ rights_statement: '引用时请署名', speaker_role: 'other' });
  const button = (label) => card.findAllComponents(BaseButton).find((item) => item.props('text') === label);
  expect(card.getComponent(RecordingContext).text()).toContain('引用时请署名');
  expect(card.get('.recording-card__byline').text()).toBe('示例讲者 代录');
  button('更多').vm.$emit('click');
  await card.vm.$nextTick();
  expect(button('录音详情')).toBeDefined();
  button('我这里也这么说').vm.$emit('click');
  button('录下我这边的说法').vm.$emit('click');
  expect(card.emitted('attest')).toEqual([[{ entryId: 14, dialectId: 9 }]]);
  expect(card.emitted('continue')).toEqual([[14]]);
  button('收起').vm.$emit('click');
  await card.vm.$nextTick();
  expect(button('我这里也这么说')).toBeUndefined();
  card.unmount();
});

it('keeps the full regional label outside Puxian and supports audio without a linked entry', () => {
  const card = mountCircleRow({
    usage_dialect: { name: '地点甲', qualified_code: '语系乙.地区甲.地点甲' },
    recording_place: '另一处录制地点',
    entry_links: [],
  });
  expect(card.get('.recording-card__dialect').text()).toBe('语系乙 · 地区甲 · 地点甲');
  expect(card.findAllComponents(BaseButton).map((item) => item.props('text'))).toEqual(['', '更多']);
  card.unmount();
});

it('uses only the verified clip reading and restores the listen control on stop', async () => {
  const recording = {
    id: 3,
    visibility: true,
    status: 'published',
    audio_url: '/sample.mp3',
    pronunciation: { pinyin: 'pa', ipa: 'pa⁵' },
    recording_type: 'word',
  };
  const card = shallowMount(EntryRecordingCard, {
    props: { listenFeed: true, conciseContext: true, recording },
  });
  const clip = card.getComponent(InlinePhonetic);
  expect(clip.props()).toMatchObject({ recordingId: 3, iconOnly: true, romanization: '', ipa: '' });
  expect(card.getComponent(RubyWordBlock).props('spelling')).toBe('pa');
  expect(card.get('.recording-card__ipa').text()).toBe('/pa⁵/');
  expect(card.find('.recording-card__pronunciation').exists()).toBe(false);
  clip.vm.$emit('play');
  await card.vm.$nextTick();
  expect(card.classes()).toContain('recording-card--playing');
  clip.vm.$emit('stop');
  await card.vm.$nextTick();
  expect(card.classes()).not.toContain('recording-card--playing');
  await card.setProps({ recording: { ...recording, pronunciation: null } });
  expect(clip.props()).toMatchObject({ iconOnly: true, romanization: '' });
  await card.setProps({ recording: { ...recording, visibility: false } });
  expect(card.findComponent(InlinePhonetic).exists()).toBe(false);
  card.unmount();
});

it('uses the city convention only for verified historical recordings', () => {
  const area = { id: 9, name: '莆田', qualified_code: '闽.莆仙.莆田' };
  const clip = mountCircleRow({
    usage_dialect: area,
    pronunciation: { source: 'legacy_recording', pinyin: 'gia2', ipa: 'kia13' },
  });
  expect(clip.get('.recording-card__dialect').text()).toBe('荔城微片');
  const recent = mountCircleRow({ usage_dialect: area });
  expect(recent.get('.recording-card__dialect').text()).not.toBe('荔城微片');
  clip.unmount();
  recent.unmount();
});

it('links the confirmed headword and keeps its local recording labels intact', async () => {
  const card = mountCircleRow({
    entry_links: [
      {
        role: 'primary', status: 'suggested', is_current: true, entry: { id: 19, display_writing: '别词' },
      },
      {
        role: 'primary', status: 'accepted', is_current: true, entry: { id: 23, display_writing: '行' },
      },
    ],
    pronunciation: { source: 'legacy_recording', pinyin: 'gia2', ipa: 'kia13' },
  });
  const title = card.get('.recording-card__title');
  expect(title.attributes('aria-label')).toBe('查看词条 行');
  await title.trigger('click');
  await title.trigger('keydown', { key: 'Enter' });
  expect(card.emitted('open-entry')).toEqual([[23], [23]]);
  expect(card.text()).toMatch(/逐字拼音.*gia2.*\/kia13\//u);
  expect(card.text()).not.toContain('IPA');
  expect(card.text()).not.toMatch(/待核|别词|未确定|词条音/u);
  await card.setProps({ listenFeed: true });
  expect(card.getComponent(InlinePhonetic).props()).toMatchObject({ iconOnly: true, ipa: '' });
  expect(card.getComponent(RubyWordBlock).props('spelling')).toBe('gia2');
  expect(card.get('.recording-card__ipa').text()).toBe('/kia¹³/');
  expect(card.text()).not.toMatch(/逐字拼音|实际 IPA|词条音/u);
  card.unmount();
});

it('separates entry references from the audio and respects a submitted title', () => {
  const card = shallowMount(EntryRecordingCard, {
    props: {
      listenFeed: true,
      recording: {
        id: 8,
        status: 'published',
        visibility: true,
        audio_url: '/clip.mp3',
        original_writing: '投稿原词',
        pronunciation: { source: 'entry', pinyin: 'pa1' },
      },
    },
  });
  expect(card.getComponent(RubyWordBlock).props()).toMatchObject({ writing: '投稿原词', spelling: 'pa1' });
  expect(card.text()).not.toContain('词条音');
  expect(card.getComponent(InlinePhonetic).props()).toMatchObject({ romanization: '', iconOnly: true });
  card.unmount();
});

it('keeps an unbound headword reading off the recording card', async () => {
  const recording = {
    id: 3,
    entry_links: [{
      role: 'primary',
      entry: {
        display_writing: '字',
        pronunciation_variants: [
          { id: 7, plan_romanization: 'first1' }, { id: 8, plan_romanization: 'bound2' },
        ],
      },
    }],
  };
  const card = shallowMount(EntryRecordingCard, { props: { recording } });
  expect(card.find('.recording-card__pronunciation').exists()).toBe(false);
  await card.setProps({ recording: { ...recording, pronunciation_variant_id: 8 } });
  expect(card.get('.recording-card__pronunciation').text()).toBe('bound2');
  await card.setProps({ recording: { ...recording, pronunciation: { pinyin: 'verified3' } } });
  expect(card.get('.recording-card__pronunciation').text()).toBe('verified3');
});

it.each(['ma˥', '/ma˥/', '[ma˥]'])('renders %s in one slash pair and copies the original', async (ipa) => {
  const setClipboardData = vi.fn();
  const navigateTo = vi.fn();
  vi.stubGlobal('uni', { setClipboardData, navigateTo });
  const card = shallowMount(EntryRecordingCard, {
    props: {
      listenFeed: true,
      recording: { id: 21, pronunciation: { ipa }, original_writing: '甲' },
    },
  });
  const label = card.get('.recording-card__ipa');
  expect(label.text()).toBe('/ma˥/');
  expect(card.text()).not.toContain('IPA');
  expect(label.attributes('aria-label')).toBe('复制音标 /ma˥/');
  await label.trigger('click');
  expect(setClipboardData).toHaveBeenCalledWith(expect.objectContaining({ data: ipa }));
  expect(navigateTo).not.toHaveBeenCalled();
  expect(playManaged).not.toHaveBeenCalled();
  card.unmount();
});

it('shows exact register units or a single word mark without inferring missing character readings', async () => {
  const recording = {
    id: 48, visibility: true, status: 'published', recording_type: 'word',
    original_writing: '甲乙', reading_type: 'literary', recorder: { nickname: '乡友 499' },
    pronunciation: {
      source: 'entry', pinyin: 'tsiu1ling2', ipa: 'tsiu21liŋ533',
      register_annotation: {
        writing: '甲乙',
        units: [{ character: '甲', stratum: 'colloquial' }, { character: '乙', stratum: null }],
      },
    },
  };
  const card = shallowMount(EntryRecordingCard, {
    props: { listenFeed: true, recording },
    global: { stubs: { RubyWordBlock: false, ReadingStratumBadge: false } },
  });
  const marks = () => card.findAll('.reading-stratum').map((node) => node.text());
  expect(marks()).toEqual(['白']);
  expect(card.get('.headword__pair .reading-stratum').attributes('aria-label')).toBe('白读');
  expect(card.get('.recording-card__headline .recording-card__ipa').text()).toBe('/tsiu²¹ liŋ⁵³³/');
  expect(card.find('.recording-card__console .recording-card__ipa').exists()).toBe(false);
  expect(card.get('.recording-card__credit').text()).toBe('乡友 499 ›');
  expect(card.text()).not.toMatch(/词语实录|单字实录|投稿|授权未注明/u);
  const legacy = {
    ...recording,
    rights_statement: '公开引用需另外征得同意',
    pronunciation: { ...recording.pronunciation, source: 'legacy_recording' },
  };
  await card.setProps({ recording: legacy });
  expect(marks()).toEqual(['文']);
  expect(card.find('.headword__pair .reading-stratum').exists()).toBe(false);
  expect(card.get('.recording-card__reading .reading-stratum').attributes('aria-label')).toBe('文读');
  expect(card.get('.recording-card__rights').attributes('title')).toBe(legacy.rights_statement);
  await card.setProps({ recording: { ...legacy, reading_type: 'unknown' } });
  expect(marks()).toEqual([]);
  card.unmount();
});

it('keeps the time slider and only shows validated peaks during the active playback', async () => {
  const card = shallowMount(EntryRecordingCard, {
    props: {
      listenFeed: true,
      recording: { id: 12, status: 'published', visibility: true, audio_url: '/fixture.wav' },
    },
    global: { stubs: { RecordingTimeline: false } },
  });
  const player = card.getComponent(InlinePhonetic);
  player.vm.$emit('availability', true);
  player.vm.$emit('play');
  const update = (peaks) => player.vm.$emit('progress', {
    duration: 2, currentTime: 1, waveform_peaks: peaks,
  });
  const peaks = Array.from({ length: 48 }, (_, index) => 2 * index);
  update([...peaks.slice(0, 47), 200]);
  await card.vm.$nextTick();
  expect(card.get('.recording-timeline__line')).toBeTruthy();
  update(peaks);
  await card.vm.$nextTick();
  expect(card.findAll('.recording-timeline__bar')).toHaveLength(48);
  expect(card.findAll('.recording-timeline__bar--played')).toHaveLength(24);
  expect(card.get('[role="slider"]').attributes('aria-valuenow')).toBe('1');
  player.vm.$emit('stop');
  update(peaks);
  await card.vm.$nextTick();
  expect(card.findAll('.recording-timeline__bar')).toHaveLength(0);
  expect(card.get('[role="slider"]').attributes('aria-valuenow')).toBe('0');
  card.unmount();
});
