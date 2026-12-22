import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import planDraftCleanup from '@/services/draftMaintenance';
import {
  draftOwner, endGuestDraftSession, listRecordingDrafts, saveRecordingDraft,
  restoreRecordingDraft, deleteRecordingDraft, discardLegacyRecordingDrafts,
} from '@/services/recordingDrafts';
import { SAVED_FILE_KEY } from '@/services/recordingDraftAudio';

let storage;
const day = 86400000;
const index = (scope) => `recording_drafts:v2:${scope}`;
const text = '仅上次访问可读';
const voice = { path: 'wxfile://temporary' };
const save = (audio = null) => saveRecordingDraft({ form: { original_gloss: text }, audio });
beforeEach(() => {
  storage = new Map();
  vi.useFakeTimers();
  vi.stubGlobal('uni', {
    getSystemInfoSync: () => ({ uniPlatform: 'mp-weixin' }),
    $emit: vi.fn(),
    getStorageSync: (name) => storage.get(name) || '',
    getStorageInfoSync: () => ({ keys: [...storage.keys()] }),
    setStorageSync: (name, value) => storage.set(name, value),
    removeStorageSync: (name) => storage.delete(name),
    saveFile: vi.fn(({ success }) => success({ savedFilePath: 'wxfile://saved' })),
    removeSavedFile: vi.fn(({ success }) => success({})),
  });
});
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

it('seals the old guest after one day; refuses even an explicit stale scope', async () => {
  const scope = draftOwner();
  const draft = await save(voice);
  expect(draftOwner()).toBe(scope);
  vi.advanceTimersByTime(day);
  expect(draftOwner()).not.toBe(scope);
  expect(listRecordingDrafts(scope)).toEqual([]);
  await expect(restoreRecordingDraft(draft.id, scope)).rejects.toThrow();
  const { summary, clean } = await planDraftCleanup(draftOwner());
  expect(summary).toMatchObject({ sessions: 1, drafts: 1, files: 0 });
  expect(JSON.stringify(summary)).not.toContain(text);
  expect(storage.has(index(scope))).toBe(true);
  expect(await clean()).toBe(0);
  expect(storage.has(index(scope))).toBe(false);
  expect(uni.removeSavedFile).toHaveBeenCalledOnce();
});

it('refuses stale confirmation on account change and does not revive an id without token', async () => {
  const old = await save();
  endGuestDraftSession();
  expect(uni.$emit).toHaveBeenCalledWith('guest-visit-ended');
  const plan = await planDraftCleanup(draftOwner());
  storage.set('id', 7);
  expect(draftOwner()).toMatch(/^guest:/);
  storage.set('token', 'authenticated');
  await expect(plan.clean()).rejects.toThrow('身份已变更');
  expect(storage.has(index(old.owner))).toBe(true);
  expect(listRecordingDrafts()).toEqual([]);
});

it('keeps newer edits, existing account audio and unrelated files across cleanup', async () => {
  const old = await save(voice);
  endGuestDraftSession();
  const active = draftOwner();
  storage.set(index('user:7'), JSON.stringify([{ ...old, owner: 'user:7' }]));
  const plan = await planDraftCleanup(active);
  const raw = storage.get(index(old.owner));
  storage.set(index(old.owner), '[]');
  await expect(plan.clean()).rejects.toThrow('草稿已变化');
  storage.set(index(old.owner), raw);
  await (await planDraftCleanup(active)).clean();
  expect(uni.removeSavedFile).not.toHaveBeenCalled();
  expect(storage.has(index('user:7'))).toBe(true);
});

it('retries a failed native deletion but protects fresh saves, other accounts and unknown data', async () => {
  const old = await save(voice);
  endGuestDraftSession();
  uni.removeSavedFile.mockImplementationOnce(({ fail }) => fail(new Error('busy')));
  const owner = draftOwner();
  expect(await (await planDraftCleanup(owner)).clean()).toBe(1);
  expect((await planDraftCleanup(owner)).summary.files).toBe(0);
  storage.set(`${SAVED_FILE_KEY}user:4:d:${Date.now()}`, 'wxfile://private');
  storage.set('can_drafts', '{bad');
  vi.advanceTimersByTime(day);
  const next = draftOwner();
  expect((await planDraftCleanup(next)).summary).toMatchObject({ files: 0, blocked: true });
  discardLegacyRecordingDrafts({ includeUnscoped: true });
  expect(storage.get('can_drafts')).toBe('{bad');
  storage.delete('can_drafts');
  const plan = await planDraftCleanup(next);
  expect(plan.summary.files).toBe(1);
  expect(await plan.clean()).toBe(0);
  expect(storage.has(SAVED_FILE_KEY + old.audio.mediaId)).toBe(false);
  expect(uni.removeSavedFile).toHaveBeenLastCalledWith(expect.objectContaining({ filePath: 'wxfile://saved' }));
});

it('reserves recovery space before moving native audio', async () => {
  const owner = draftOwner();
  const set = uni.setStorageSync;
  uni.setStorageSync = (name, value) => {
    if (name === index(owner)) throw new Error('quota');
    set(name, value);
  };
  await expect(save(voice)).rejects.toMatchObject({ persistedAudio: { path: 'wxfile://saved' } });
  expect([...storage.keys()].some((name) => name.startsWith(SAVED_FILE_KEY))).toBe(true);
  vi.advanceTimersByTime(day);
  const plan = await planDraftCleanup(draftOwner());
  expect(plan.summary.files).toBe(1);
  await plan.clean();
  expect(uni.removeSavedFile).toHaveBeenCalledOnce();
});

it('does not delete a newer version on late success of the previous submission', async () => {
  const first = await save();
  const latest = await saveRecordingDraft({ id: first.id, form: { original_gloss: '刚修改' } });
  expect(await deleteRecordingDraft(first.id, first.owner, first.revision)).toBe(false);
  expect(listRecordingDrafts()[0]).toEqual(latest);
  expect(await deleteRecordingDraft(first.id, first.owner, latest.revision)).toBe(true);
});

it('leaves future schemas untouched and rejects replay of a cleanup action', async () => {
  const old = await save();
  endGuestDraftSession();
  const next = draftOwner();
  storage.set(index(old.owner), JSON.stringify([{ ...old, formatVersion: 3 }]));
  const plan = await planDraftCleanup(next);
  expect(plan.summary).toMatchObject({ sessions: 0, blocked: true });
  await plan.clean();
  expect(storage.has(index(old.owner))).toBe(true);
  await expect(plan.clean()).rejects.toThrow('请重新检查');
});
