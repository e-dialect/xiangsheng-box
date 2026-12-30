import { mount, flushPromises } from '@vue/test-utils';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { onHide } from '@dcloudio/uni-app';
import ListenChallenge from '@/components/home/ListenChallenge.vue';
import { productProfile } from '@/services/productProfile';
import { getDialectCapabilities, selectBrowsingDialect } from '@/services/dialectCapabilities';
import { request } from '@/utils/httpClient';
import rawRequest from '@/utils/rawRequest';
import * as nav from '@/services/navigation';
import { playManaged } from '@/utils/audio';
import { recordAnswer, readNotebook, loadCachedAccentCatalog } from '@/services/challengeProgress';

vi.mock('@dcloudio/uni-app', () => ({ onHide: vi.fn() }));
vi.mock('@/services/productProfile', () => ({
  productProfile: { key: 'pxm', default_dialect: '闽.莆仙' },
}));
vi.mock('@/services/navigation', () => ({
  goAccents: vi.fn(), goExams: vi.fn(), goRecord: vi.fn(), goRecordingDetail: vi.fn(),
  openPage: vi.fn(), ROUTES: { entryDetail: 'entry', examCertificate: 'certificate', search: 'search' },
}));
vi.mock('@/services/capabilities', () => ({
  observeStationActions: vi.fn(), stationActionEnabled: () => true,
}));
vi.mock('@/utils/httpClient', () => ({ request: vi.fn() }));
vi.mock('@/services/guestVisit', () => ({
  markActivity: () => { throw new Error('no activity writes'); },
}));
vi.mock('@/utils/rawRequest', () => ({ default: {
  get: vi.fn(), post: vi.fn(), put: vi.fn(), patch: vi.fn(), del: vi.fn(),
} }));
vi.mock('@/utils/audio', () => ({
  playManaged: vi.fn(() => ({})), stopManagedAudio: vi.fn(),
  onExternalStop: vi.fn(), reservePlayback: () => () => {},
}));
vi.mock('station-materials.json', async () => {
  const { default: base } = await import('../fixtures/stationExample');
  return { default: {
    ...base,
    questions: [{ key: 'pig', title: '听猪的嘴形', options: [
      { key: 'yu', label: '圆唇' }, { key: 'i', label: '展唇' },
    ] }],
    pointOptions: { '莆田.城里': { pig: 'yu' }, '仙游.枫亭': { pig: 'i' } },
    samples: { pig: '猪' },
  } };
});

const catalog = {
  dialects: ['莆田.城里', '仙游.枫亭', '莆田.江口', '仙游.城关'].map((label, i) => ({
    label, code: '闽.莆仙.' + label, id: i + 1, sample_recording_ids: [11 + i],
  })),
  branches: [], places: [],
};
const store = new Map();
let wrapper;
beforeEach(() => {
  productProfile.key = 'pxm';
  store.clear();
  request.mockResolvedValue({ hasAccents: true, hasSelfTest: true, hasHeritage: true });
  vi.stubGlobal('uni', {
    getStorageSync: (key) => store.get(key), removeStorageSync: (key) => store.delete(key),
    setStorageSync: (key, value) => store.set(key, structuredClone(value)),
    setClipboardData: vi.fn(),
  });
  vi.stubGlobal('URL', { createObjectURL: () => 'blob:edge', revokeObjectURL: vi.fn() });
  rawRequest.get.mockImplementation(async (path) => (path.includes('accents') ? catalog : {
    id: 11, status: 'published', visibility: true, audio_url: '/sample.wav',
  }));
  vi.spyOn(Math, 'random').mockReturnValue(0);
});
afterEach(() => {
  wrapper?.unmount();
  wrapper = null;
  selectBrowsingDialect(null);
  for (const method of ['post', 'put', 'patch', 'del']) expect(rawRequest[method]).not.toHaveBeenCalled();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

async function click(text) {
  const button = wrapper.findAll('button').find((b) => b.text() === text);
  expect(button, text + ' in ' + wrapper.text()).toBeTruthy();
  await button.trigger('click');
  await flushPromises();
}

async function openChallenge() {
  wrapper = mount(ListenChallenge, { global: { stubs: {
    BaseButton: { props: ['text', 'ariaLabel', 'disabled'], template: '<button :disabled="disabled">{{text || ariaLabel}}</button>' },
  } } });
  await vi.waitFor(() => expect(wrapper.text()).toContain('空耳乌龙'), { timeout: 4000 });
}

it('plays on demand, reveals evidence, collects cards and opens existing routes', async () => {
  await openChallenge();
  expect(rawRequest.get).toHaveBeenCalledTimes(1);
  expect(wrapper.text()).not.toContain('翻开线索');
  await click('听这段乡音');
  expect(rawRequest.get).toHaveBeenCalledWith('/recordings/11/', null,
    { auth: false, visitor: false, loading: false });
  await click('翻开线索 1');
  expect(wrapper.text()).toContain('圆唇');
  await click('参考试音（端侧合成）');
  expect(playManaged).toHaveBeenLastCalledWith('blob:edge', expect.anything());
  await click('收起线索 1');
  await click('莆田.城里');
  expect(wrapper.text()).toContain('循音破案');
  await click('手账 (1)');
  expect(wrapper.text()).toContain('乡音破译手账');
  expect(wrapper.text()).not.toContain('去视觉词典看词条');
  await click('顺手录我们村读法');
  expect(nav.goRecord).toHaveBeenCalledWith({ dialect_id: 1 });
  await click('完整录音');
  expect(nav.goRecordingDetail).toHaveBeenCalledWith(11);
  await click('比较两地口音');
  await click('20 题水平自测');
  await click('查验证书');
  expect(nav.goAccents).toHaveBeenCalled();
  expect(nav.goExams).toHaveBeenCalled();
  expect(nav.openPage).toHaveBeenCalledWith('certificate');
  await click('老乡（邻镇）');
  await click('空耳乌龙');
  const game = wrapper.vm.rows;
  for (const [i, row] of game.entries()) {
    await click('参考试音（端侧合成）');
    await click(row.answer);
    expect(wrapper.text()).toContain(row.explanation);
    await click('查这个词');
    expect(nav.openPage).toHaveBeenCalledWith('search', { q: row.headword, keywords: row.headword });
    if (i < 2) await click('下一题');
  }
  expect(wrapper.text()).toContain('3/3');
  await click('复制战绩');
  const share = uni.setClipboardData.mock.calls[0][0];
  expect(share.data).toContain('3/3');
  expect(share.data).not.toMatch(/https?:|[?&=]/);
  expect(share.url).toBeUndefined();
  await click('再玩一局');
  expect(readNotebook().solvedMishearings).toHaveLength(3);
  await click('清空本地手账记录');
  expect(readNotebook().stats.roundsPlayed).toBe(0);
  await click('听音辨镇');
  await wrapper.setProps({ active: false });
  expect(wrapper.text()).not.toContain('空耳乌龙');
  expect(rawRequest.get).toHaveBeenCalledTimes(2);
});

it('isolates stations, restores fresh data, and falls back only to same-station stale data', async () => {
  productProfile.key = 'next';
  const key = 'xsb_accent_catalog_cache_v1';
  const item = { stationKey: 'next', at: Date.now(), catalog };
  store.set(key, item);
  expect(await loadCachedAccentCatalog()).toEqual(catalog);
  expect(rawRequest.get).not.toHaveBeenCalled();
  item.at -= 900001;
  rawRequest.get.mockRejectedValue(new Error('offline'));
  expect(await loadCachedAccentCatalog()).toEqual(catalog);
  productProfile.key = 'other';
  await expect(loadCachedAccentCatalog()).rejects.toThrow('offline');
});

it('evicts the oldest discovery across both lists under 8192 UTF-8 bytes', () => {
  recordAnswer({ correct: true, clues: ['first'], zeroClue: true });
  for (let i = 0; i < 100; i += 1) {
    recordAnswer({ correct: true, solved: '题'.repeat(60) + i });
  }
  const data = [...store.values()][0];
  console.info('notebook bytes', Buffer.byteLength(JSON.stringify(data)));
  expect(Buffer.byteLength(JSON.stringify(data))).toBeLessThanOrEqual(8192);
  expect(data.unlockedClues).toEqual([]);
  expect(data.solvedMishearings.at(-1)).toMatch(/99$/);
  expect(data.stats.zeroClueWins).toBe(1);
  productProfile.key = 'other';
  expect(readNotebook().stats.roundsPlayed).toBe(0);
});

it('keeps the answer locked until playback, allows skipping failure and cleans up on hide', async () => {
  productProfile.key = 'other-test';
  await openChallenge();
  rawRequest.get.mockRejectedValueOnce(new Error('withdrawn'));
  await click('听这段乡音');
  expect(wrapper.text()).toContain('可以跳过');
  expect(wrapper.text()).not.toContain('揭晓');
  expect(wrapper.text()).not.toContain('完整录音');
  await click('跳过');
  rawRequest.get.mockResolvedValueOnce({
    id: 12, visibility: true, status: 'published', audio_url: '/sample.wav',
  });
  await click('听这段乡音');
  await click('仙游.枫亭');
  expect(wrapper.text()).toContain('一耳识乡音');
  expect(readNotebook().stats.zeroClueWins).toBe(1);
  await click('空耳乌龙');
  await click('参考试音（端侧合成）');
  onHide.mock.calls[0][0]();
  expect(URL.revokeObjectURL).toHaveBeenCalledOnce();
  await click('参考试音（端侧合成）');
  await wrapper.setProps({ active: false });
  expect(URL.revokeObjectURL).toHaveBeenCalledTimes(2);
});

it('keeps local play available when only the catalog request fails', async () => {
  productProfile.key = 'offline';
  rawRequest.get.mockRejectedValue(new Error('offline'));
  await openChallenge();
  await click('空耳乌龙');
  await click(wrapper.vm.rows[0].answer);
  expect(wrapper.text()).toContain(wrapper.vm.rows[0].explanation);
  expect(rawRequest.get).toHaveBeenCalledTimes(1);
});

it('reveals the public linked word only after the matching recording and navigates by ID', async () => {
  productProfile.key = 'linked';
  const point = { ...catalog.dialects[0], sample_clips: [
    { recording_id: 11, entry_id: 41, headword: '例词', gloss: '示例释义' },
  ] };
  rawRequest.get.mockResolvedValueOnce({ ...catalog, dialects: [point, ...catalog.dialects.slice(1)] });
  await openChallenge();
  await click('听这段乡音');
  expect(wrapper.text()).not.toContain('例词');
  await click('揭晓');
  expect(wrapper.text()).toContain('例词');
  expect(wrapper.text()).toContain('示例释义');
  await click('去视觉词典看词条');
  expect(nav.openPage).toHaveBeenCalledWith('entry', { id: 41 });
  await click('下一题');
  expect(wrapper.text()).not.toContain('例词');
  expect(rawRequest.get).toHaveBeenCalledTimes(2);
});

it('retains the warmed challenge on offline re-entry past 30s only for the same dialect', async () => {
  const online = vi.spyOn(navigator, 'onLine', 'get').mockReturnValue(true);
  const now = Date.now() - 32000;
  const clock = vi.spyOn(Date, 'now').mockReturnValue(now);
  const home = await getDialectCapabilities(undefined, { force: true });
  request.mockClear().mockRejectedValue(new Error('offline'));
  online.mockReturnValue(false);
  clock.mockReturnValue(now + 32000);
  wrapper = mount(ListenChallenge);
  await flushPromises();
  expect(request).not.toHaveBeenCalled();
  expect(home.hasAccents).toBe(true);
  await vi.waitFor(() => expect(wrapper.text()).toContain('空耳乌龙'));
  selectBrowsingDialect({ qualified_code: '其他.口音' });
  await flushPromises();
  expect(wrapper.text()).not.toContain('空耳乌龙');
  expect(wrapper.vm.features.hasAccents).toBe(false);
  wrapper.unmount();
  wrapper = null;
  selectBrowsingDialect(null);
  online.mockReturnValue(true);
  request.mockClear().mockResolvedValue({ hasAccents: true, hasSelfTest: true, hasHeritage: true });
  wrapper = mount(ListenChallenge);
  await flushPromises();
  expect(request).toHaveBeenCalledOnce();
  expect(home.ready).toBe(true);
});

it('opens only local play and the same-station notebook after a cold capability failure', async () => {
  productProfile.key = 'cold';
  recordAnswer({ correct: true, solved: 'city-pig', clues: ['pig'] });
  store.set('xsb_accent_catalog_cache_v1', { stationKey: 'cold', at: Date.now(), catalog });
  request.mockRejectedValue(new Error('offline'));
  const home = await getDialectCapabilities(undefined, { force: true });
  expect(request).toHaveBeenCalledWith('GET', '/lexicon/capabilities/',
    { dialect: '闽.莆仙' }, expect.anything());
  expect(home).toMatchObject({ ready: false, failed: true, hasAccents: false });
  await openChallenge();
  expect(wrapper.vm.collection.points).toHaveLength(4);
  expect(wrapper.text()).not.toMatch(/听音辨镇|比较两地口音|水平自测|查验证书|顺手录/);
  await click('手账 (2)');
  expect(wrapper.text()).toContain('已答 1 题');
  expect(wrapper.text()).toContain('听猪的嘴形');
  await click('参考试音（端侧合成）');
  await click(wrapper.vm.rows[0].answer);
  expect(readNotebook().stats.roundsPlayed).toBe(2);
  expect(rawRequest.get).not.toHaveBeenCalled();
  wrapper.unmount();
  wrapper = null;
  productProfile.key = 'other-cold';
  await openChallenge();
  expect(wrapper.vm.collection.points).toHaveLength(0);
  await click('手账 (0)');
  expect(wrapper.text()).toContain('已答 0 题');
  expect(rawRequest.get).not.toHaveBeenCalled();
  request.mockResolvedValue({ hasAccents: false });
  await getDialectCapabilities(undefined, { force: true });
  await flushPromises();
  expect(wrapper.text()).not.toMatch(/空耳乌龙|手账/);
  request.mockResolvedValue({ hasAccents: true, hasSelfTest: true, hasHeritage: true });
  await getDialectCapabilities(undefined, { force: true });
});
