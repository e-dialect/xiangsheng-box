import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';

vi.mock('@/services/authGuard', () => ({
  requireAuth: vi.fn(() => true),
  registerAuthEditor: vi.fn(() => () => {}),
  takeResumedEditor: vi.fn(() => null),
}));
vi.mock('@/services/capabilities', () => ({
  CAPABILITIES: { RECORDING: 'recording' },
  ensureCapability: vi.fn(() => true),
}));
vi.mock('@/services/recordingDrafts', () => ({
  createRecordingDraftId: vi.fn(() => 'reserved-draft'),
  draftOwner: vi.fn(() => 'user:1'),
  listRecordingDrafts: vi.fn(() => []),
  restoreRecordingDraft: vi.fn(),
  saveRecordingDraft: vi.fn(),
  deleteRecordingDraft: vi.fn(),
}));
vi.mock('@/services/entryRecording', () => ({
  createRecording: vi.fn(),
  dialectLabel: vi.fn(),
  entryTitle: vi.fn(),
  getEntry: vi.fn(),
  listEntries: vi.fn(),
  pageResults: vi.fn(),
}));
vi.mock('@/services/file', () => ({ uploadFile: vi.fn() }));
vi.mock('@/services/feedback', () => ({
  confirm: vi.fn(), notify: vi.fn(), notifySuccess: vi.fn(),
}));
vi.mock('@/services/guantou', () => ({ listAllDialects: vi.fn(async () => []) }));
vi.mock('@/services/navigation', async (importOriginal) => ({ ...await importOriginal(), goRecordingDetail: vi.fn(), goRecordingDrafts: vi.fn() }));
vi.mock('@/services/recordingDraftAudio', () => ({ releaseDraftAudioUrl: vi.fn() }));
vi.mock('@/services/productAnalytics', () => ({
  PRODUCT_EVENTS: { RECORDING_SUBMIT: 'recording_submit' }, trackProductEvent: vi.fn(),
}));

const {
  listRecordingDrafts, restoreRecordingDraft, draftOwner, saveRecordingDraft,
} = await import('@/services/recordingDrafts');
const { getEntry, createRecording } = await import('@/services/entryRecording');
const { uploadFile } = await import('@/services/file');
const { takeResumedEditor } = await import('@/services/authGuard');
const { notify } = await import('@/services/feedback');
const { listAllDialects } = await import('@/services/guantou');
const RecordingCreate = (await import('@/pages/recordings/create.vue')).default;

function pageContext() {
  return {
    ...RecordingCreate.data(),
    ...RecordingCreate.methods,
    ownerScope: 'user:1',
  };
}

beforeEach(() => {
  vi.clearAllMocks();
  draftOwner.mockReturnValue('user:1');
  listRecordingDrafts.mockReturnValue([]);
  getEntry.mockResolvedValue({ id: 17, title: '已有词条' });
  saveRecordingDraft.mockReset();
});

describe('recording page draft reuse by entry', () => {
  it.each([true, false])('preserves a search clue as context only (login resume=%s)', async (resume) => {
    const page = pageContext();
    listAllDialects.mockResolvedValueOnce([{ id: 3 }, { id: 8 }]);
    page.primaryDialect = { id: 8 };
    if (resume) takeResumedEditor.mockReturnValueOnce({ clue: '示例', clueDialect: '3' });
    await RecordingCreate.onLoad.call(page, resume ? {} : { clue: '示例', clue_dialect: '3' });
    expect(page.entryKeyword).toBe('示例');
    expect(page.clueDialectId).toBe('3');
    expect(page.form).toMatchObject({ usage_dialect_id: '', original_gloss: '', original_writing: '' });
    expect(page.optionalSections).toContain('optional');
    page.onDialectChange({ value: 8 });
    expect(page.form.usage_dialect_id).toBe(8);
  });

  it('keeps the elder draft’s dialect and audio but asks for consent again on reopening', async () => {
    listAllDialects.mockResolvedValueOnce([{ id: 3 }, { id: 4 }]);
    restoreRecordingDraft.mockResolvedValueOnce({
      id: 'elder', audio: { path: 'blob:elder' },
      form: {
        record_for_elder: true, usage_dialect_id: 4, original_gloss: '长辈的词',
        speaker_consent_source: 'speaker_written', speaker_label: '家中长辈',
      },
    });
    const page = pageContext();
    page.primaryDialect = { id: 3 };
    await RecordingCreate.onLoad.call(page, { draft_id: 'elder' });
    expect(page.form).toMatchObject({
      record_for_elder: true, usage_dialect_id: 4, speaker_consent_source: '', speaker_label: '家中长辈',
    });
    expect(page.audio.path).toBe('blob:elder');
    page.checkEditorOwner('user:2');
    expect(page.form.record_for_elder).toBeFalsy();
    expect(page.form.speaker_label).toBe('');
    expect(page.form.usage_dialect_id).toBe('');
    expect(page.audio.path).toBe('');
    const next = pageContext();
    expect(next.form.record_for_elder).toBe(false);
    expect(next.form.speaker_consent_source).toBe('');
  });

  it('keeps the circle dialect and ignores a previous draft belonging to a different area', async () => {
    listAllDialects.mockResolvedValueOnce([{ id: '3' }]);
    listRecordingDrafts.mockReturnValue([
      { id: 'other-area', entryId: 17, form: { usage_dialect_id: 2 } },
    ]);
    const page = pageContext();
    await RecordingCreate.onLoad.call(page, { entry_id: '17', dialect_id: '3' });
    expect(page.form.usage_dialect_id).toBe('3');
    expect(page.linkedEntryId).toBe('17');
    expect(restoreRecordingDraft).not.toHaveBeenCalled();
    expect(createRecording).not.toHaveBeenCalled();
  });

  it('recovers the requested region after an offline start and an automatic save', async () => {
    const page = pageContext();
    page.primaryDialect = { id: 3 };
    listAllDialects.mockRejectedValueOnce(new Error('offline'))
      .mockResolvedValueOnce([{ id: 3 }, { id: 8 }]);
    saveRecordingDraft.mockImplementationOnce(async (draft) => draft);

    await RecordingCreate.onLoad.call(page, { dialect_id: '8' });
    expect(page.dialectsError).toContain('请重试');
    page.form.original_gloss = '已填的大意';
    page.audio = { path: 'blob:recording' };
    await page.persistDirtyDraft();
    expect(page.draftId).toBe('reserved-draft');
    expect(page.form.usage_dialect_id).toBe('');

    await page.loadDialects();
    expect(page.form.usage_dialect_id).toBe(8);
    expect(page.form.original_gloss).toBe('已填的大意');
    expect(page.audio.path).toBe('blob:recording');
    expect(uploadFile).not.toHaveBeenCalled();
  });

  it('reopens the exact private draft captured on expiry without uploading', async () => {
    takeResumedEditor.mockReturnValueOnce({ draftId: 'interrupted', entryId: 17, dialectId: 3 });
    restoreRecordingDraft.mockResolvedValueOnce({
      id: 'interrupted',
      entryId: 17,
      form: { usage_dialect_id: 3, original_gloss: '仅属于本人' },
      audio: null,
    });
    const page = pageContext();
    await RecordingCreate.onLoad.call(page, { entry_id: '17' });
    expect(restoreRecordingDraft).toHaveBeenCalledWith('interrupted', 'user:1');
    expect(page.form.original_gloss).toBe('仅属于本人');
    expect(uploadFile).not.toHaveBeenCalled();
    expect(createRecording).not.toHaveBeenCalled();
  });
  it('restores the newest draft for the selected entry instead of opening a duplicate', async () => {
    listAllDialects.mockResolvedValueOnce([{ id: 3 }]);
    listRecordingDrafts.mockReturnValue([
      { id: 'older', entryId: 17, updatedAt: 10 },
      { id: 'newest', entryId: '17', updatedAt: 20 },
      { id: 'other-entry', entryId: 18, updatedAt: 30 },
    ]);
    restoreRecordingDraft.mockResolvedValue({
      id: 'newest',
      entryId: 17,
      form: { original_gloss: '已写的大意' },
      audio: { path: 'blob:saved', invalid: false },
    });
    const page = pageContext();
    page.primaryDialect = { id: 3 };

    await RecordingCreate.onLoad.call(page, { entry_id: '17' });

    expect(restoreRecordingDraft).toHaveBeenCalledWith('newest', 'user:1');
    expect(page.draftId).toBe('newest');
    expect(page.form.usage_dialect_id).toBe('');
    expect(page.form.original_gloss).toBe('已写的大意');
    expect(page.audio.path).toBe('blob:saved');
    expect(page.selectedEntry).toEqual({ id: 17, title: '已有词条' });
    expect(getEntry).toHaveBeenCalledWith(17);
  });

  it.each([
    [{ dialect_id: '8' }, 8],
    [{ dialect_id: '8', entry_id: '17' }, 8],
    [{ dialect_id: '999' }, ''],
    [{ dialect_id: '-8' }, ''],
    [{ dialect_id: '' }, ''],
    [{ dialect_id: 'choose', entry_id: '17' }, ''],
    [{}, 3],
  ])('uses the specified region when available and only defaults on an unscoped route for %j', async (options, expected) => {
    const page = pageContext();
    page.primaryDialect = { id: 3 };
    listAllDialects.mockResolvedValueOnce([{ id: 3 }, { id: 8 }]);
    listRecordingDrafts.mockReturnValue([{ id: 'other', entryId: 17, form: { usage_dialect_id: 3 } }]);
    await RecordingCreate.onLoad.call(page, options);
    expect(page.form.usage_dialect_id).toBe(expected);
    expect(restoreRecordingDraft).not.toHaveBeenCalled();
    expect(page.draftId).toBe('');
  });

  it.each([
    ['different and available', 5, 5],
    ['empty', '', 8],
    ['no longer available', 99, 8],
  ])('restores an explicit draft with a %s dialect without applying link or profile defaults', async (_case, saved, expected) => {
    const page = pageContext();
    page.primaryDialect = { id: 3 };
    page.$refs = { form: { validate: vi.fn(async () => true) } };
    page.$nextTick = vi.fn(async () => {});
    listAllDialects.mockResolvedValue([{ id: 3 }, { id: 5 }, { id: 8 }]);
    restoreRecordingDraft.mockResolvedValueOnce({
      id: 'explicit', entryId: 17, audio: { path: 'blob:synthetic', durationMs: 550 },
      form: { usage_dialect_id: saved, original_gloss: '合成大意', speaker_consent_source: 'self' },
    });
    saveRecordingDraft.mockImplementationOnce(async (draft) => draft);
    uploadFile.mockResolvedValueOnce({ url: '/synthetic.wav' });
    createRecording.mockResolvedValueOnce({ id: 27 });

    await RecordingCreate.onLoad.call(page, { draft_id: 'explicit', entry_id: '17', dialect_id: '8' });
    await page.loadDialects();

    expect(restoreRecordingDraft).toHaveBeenCalledWith('explicit', 'user:1');
    expect(page.form.usage_dialect_id).toBe(saved);
    expect(page.audio.path).toBe('blob:synthetic');
    if (saved !== expected) {
      await page.submit();
      expect(page.fieldErrors.usage_dialect_id).toBe('请选择这段话的使用地区');
      expect(page.validationTarget).toBe('record-required-dialect');
      expect(uploadFile).not.toHaveBeenCalled();
      expect(createRecording).not.toHaveBeenCalled();
      page.onDialectChange({ value: expected });
    }

    await page.submit();
    expect(uploadFile).toHaveBeenCalledTimes(1);
    expect(createRecording).toHaveBeenCalledTimes(1);
    expect(createRecording).toHaveBeenCalledWith(expect.objectContaining({
      usage_dialect_id: expected, primary_entry_id: 17, original_gloss: '合成大意',
    }), expect.any(Object));
  });

  it('loads the selected entry normally when it has no matching draft', async () => {
    const page = pageContext();

    await RecordingCreate.onLoad.call(page, { entry_id: '17' });

    expect(restoreRecordingDraft).not.toHaveBeenCalled();
    expect(getEntry).toHaveBeenCalledWith('17');
    expect(page.selectedEntry).toEqual({ id: 17, title: '已有词条' });
  });

  it('keeps automatic quota failures in the page status without repeating toast notices', async () => {
    saveRecordingDraft.mockRejectedValue(new Error('草稿箱已满，请清理后重试'));
    const page = pageContext();
    page.audio = { path: 'blob:recording' };

    await page.performSaveDraft({ silent: true });
    await page.performSaveDraft({ silent: true });

    expect(page.draftMessage).toBe('草稿箱已满，请清理后重试');
    expect(notify).not.toHaveBeenCalled();

    await page.performSaveDraft();
    expect(notify).toHaveBeenCalledTimes(1);
    expect(notify).toHaveBeenCalledWith({ title: '草稿箱已满，请清理后重试' });
  });
});

describe('recording entry association survives unavailable metadata', () => {
  beforeEach(() => {
    listAllDialects.mockResolvedValue([{ id: 11 }]);
    getEntry.mockRejectedValue(new Error('offline'));
    restoreRecordingDraft.mockResolvedValue({
      id: 'existing',
      entryId: 17,
      form: { original_gloss: '原大意', usage_dialect_id: 11 },
      audio: { path: 'blob:saved', invalid: false },
    });
    saveRecordingDraft.mockResolvedValue({ id: 'existing', audioError: false });
  });

  it('keeps the restored association when editing and saving, then submitting', async () => {
    listAllDialects.mockResolvedValueOnce([{ id: 11 }]);
    const page = pageContext();
    await RecordingCreate.onLoad.call(page, { draft_id: 'existing' });
    expect(page.selectedEntry).toBeNull();
    expect(page.linkedEntryId).toBe(17);
    expect(page.form.speaker_consent_source).toBe('');
    page.setSpeakerConsent('speaker_oral');
    page.form.original_gloss = '修改的大意';
    await page.persistDirtyDraft();
    expect(saveRecordingDraft).toHaveBeenLastCalledWith(
      expect.objectContaining({ entryId: 17, form: expect.objectContaining({ original_gloss: '修改的大意' }) }),
      'user:1',
    );
    page.$refs = { form: { validate: vi.fn(async () => true) } };
    uploadFile.mockResolvedValue({ url: '/recording.wav' });
    createRecording.mockResolvedValue({ id: 90 });
    await page.submit();
    expect(createRecording).toHaveBeenCalledWith(
      expect.objectContaining({ primary_entry_id: 17, speaker_consent_source: 'speaker_oral' }),
      expect.any(Object),
    );
  });

  it('keeps an entry route association and restores a matching draft even if lookup fails', async () => {
    const page = pageContext();
    await RecordingCreate.onLoad.call(page, { entry_id: '17' });
    expect(page.linkedEntryId).toBe('17');
    await page.saveDraft();
    expect(saveRecordingDraft).toHaveBeenLastCalledWith(expect.objectContaining({ entryId: '17' }), 'user:1');
    listRecordingDrafts.mockReturnValue([{ id: 'existing', entryId: 17, updatedAt: 1 }]);
    const restored = pageContext();
    await RecordingCreate.onLoad.call(restored, { entry_id: '17' });
    expect(restored.draftId).toBe('existing');
    expect(restored.linkedEntryId).toBe(17);
  });

  it('retries metadata without changing the draft signature or restored fields', async () => {
    const page = pageContext();
    await page.restoreDraft('existing');
    const signature = page.draftSignature();
    getEntry.mockResolvedValue({ id: 17, summary: '已恢复词条信息' });
    await page.loadEntry(page.linkedEntryId);
    expect(page.selectedEntry.summary).toBe('已恢复词条信息');
    expect(page.draftSignature()).toBe(signature);
  });

  it('only removes the association on explicit unlink and ignores a late lookup', async () => {
    const page = pageContext();
    let resolveEntry;
    getEntry.mockImplementation(() => new Promise((resolve) => { resolveEntry = resolve; }));
    const loading = page.loadEntry(17);
    page.clearEntry();
    resolveEntry({ id: 17 });
    await loading;
    await page.saveDraft();
    expect(page.selectedEntry).toBeNull();
    expect(page.linkedEntryId).toBeNull();
    expect(page.entryLoading).toBe(false);
    expect(saveRecordingDraft).toHaveBeenLastCalledWith(expect.objectContaining({ entryId: null }), 'user:1');
  });

  it('does not overwrite an explicit replacement with an older lookup', async () => {
    const page = pageContext();
    let resolveEntry;
    getEntry.mockImplementation(() => new Promise((resolve) => { resolveEntry = resolve; }));
    const loading = page.loadEntry(17);
    page.selectEntry({ id: 18, summary: '替换词条' });
    resolveEntry({ id: 17 });
    await loading;
    await page.saveDraft();
    expect(page.selectedEntry.id).toBe(18);
    expect(saveRecordingDraft).toHaveBeenLastCalledWith(expect.objectContaining({ entryId: 18 }), 'user:1');
  });
});

describe('pending entry lookup does not block draft persistence', () => {
  it('saves explicit unlink on unload before metadata resolves', async () => {
    let resolveEntry;
    getEntry.mockImplementation(() => new Promise((resolve) => { resolveEntry = resolve; }));
    restoreRecordingDraft.mockResolvedValue({
      id: 'existing', entryId: 17, form: {}, audio: null,
    });
    saveRecordingDraft.mockResolvedValue({ id: 'existing', audioError: false });
    const page = pageContext();
    await RecordingCreate.onLoad.call(page, { draft_id: 'existing' });
    expect(page.draftReady).toBe(true);
    page.clearEntry();
    RecordingCreate.onUnload.call(page);
    await page.draftSavePromise;
    expect(saveRecordingDraft).toHaveBeenLastCalledWith(expect.objectContaining({ entryId: null }), 'user:1');
    resolveEntry({ id: 17 });
    await Promise.resolve();
    expect(page.selectedEntry).toBeNull();
    const [savedDraft] = saveRecordingDraft.mock.calls.at(-1);
    restoreRecordingDraft.mockResolvedValue(savedDraft);
    const reopened = pageContext();
    await RecordingCreate.onLoad.call(reopened, { draft_id: 'existing' });
    expect(reopened.linkedEntryId).toBeNull();
    expect(reopened.selectedEntry).toBeNull();
  });
});

describe('recording page continues initialization after a region load failure', () => {
  it.each([
    [{ draft_id: 'saved' }, false],
    [{ draft_id: 'saved', dialect_id: '8' }, false],
    [{ entry_id: '17' }, true],
  ])('restores the draft and its selected region for %j', async (options, matchingEntry) => {
    listAllDialects.mockRejectedValueOnce(new Error('offline'));
    if (matchingEntry) listRecordingDrafts.mockReturnValue([{ id: 'saved', entryId: 17 }]);
    restoreRecordingDraft.mockResolvedValue({
      id: 'saved',
      entryId: 17,
      form: { usage_dialect_id: 3, original_gloss: '草稿大意' },
      audio: { path: 'blob:saved' },
    });
    const page = pageContext();
    await RecordingCreate.onLoad.call(page, options);
    expect(page.draftReady).toBe(true);
    expect(page.dialectsError).toContain('请重试');
    expect(page.audio.path).toBe('blob:saved');
    expect(page.form.usage_dialect_id).toBe(3);
    listAllDialects.mockResolvedValueOnce([{ id: 3, name: '城里' }]);
    await page.loadDialects();
    expect(page.form.usage_dialect_id).toBe(3);
    expect(page.form.original_gloss).toBe('草稿大意');
    expect(page.selectedEntry.id).toBe(17);
  });

  it('initializes a new contribution even when the region catalog is unavailable', async () => {
    listAllDialects.mockRejectedValueOnce(new Error('offline'));
    const page = pageContext();
    await RecordingCreate.onLoad.call(page, {});
    expect(page.draftReady).toBe(true);
    expect(page.dialectsError).toContain('请重试');
    expect(page.form.usage_dialect_id).toBe('');
  });
});
