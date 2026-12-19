import { shallowMount } from '@vue/test-utils';
import {
  afterEach, expect, it, vi,
} from 'vitest';
import MediaPage from '@/pages/media/index.vue';
import { downloadMediaPreview } from '@/services/media';

vi.mock('@/services/media', async (original) => ({
  ...await original(), downloadMediaPreview: vi.fn(),
}));

afterEach(() => vi.unstubAllGlobals());

it('switches only between eligible files of one kind and releases stale previews', async () => {
  const destroy = vi.fn();
  const audio = {
    destroy, play: vi.fn(), onPlay: vi.fn(), onPause: vi.fn(), onEnded: vi.fn(), onError: vi.fn(),
  };
  vi.stubGlobal('uni', { getStorageSync: () => 'owner', createInnerAudioContext: () => audio });
  const page = shallowMount(MediaPage);
  const file = { kind: 'audio', state: 'attached', id: 'first' };
  const next = { ...file, id: 'next' };
  const hidden = { ...file, id: 'hidden', state: 'quarantined' };
  const image = { ...file, kind: 'image', id: 'image' };
  await page.setData({ files: [file, next, hidden, image] });
  const first = { source: 'blob:first', release: vi.fn() };
  const late = { source: 'blob:late', release: vi.fn() };
  let resolve;
  downloadMediaPreview.mockResolvedValueOnce(first)
    .mockReturnValueOnce(new Promise((done) => { resolve = done; }))
    .mockResolvedValueOnce({ source: 'blob:current', release: vi.fn() });
  await page.vm.openPreview(file);
  expect(page.vm.previewChoices.map((row) => row.id)).toEqual(['first', 'next']);
  page.vm.toggleAudio();
  await page.vm.openPreview(hidden);
  await page.vm.openPreview(image);
  expect(downloadMediaPreview).toHaveBeenCalledTimes(1);
  const waiting = page.vm.openPreview(next);
  expect(destroy).toHaveBeenCalledOnce();
  expect(first.release).toHaveBeenCalledOnce();
  await page.vm.openPreview(file);
  resolve(late);
  await waiting;
  expect(late.release).toHaveBeenCalledOnce();
  expect(page.vm.previewSource).toBe('blob:current');
  page.vm.closePreview();
  page.unmount();
});
