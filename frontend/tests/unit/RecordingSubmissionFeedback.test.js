import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';

vi.mock('@/services/recordingDrafts', () => ({
  createRecordingDraftId: vi.fn(() => 'reserved-draft'),
  draftOwner: vi.fn(() => 'user:1'),
  saveRecordingDraft: vi.fn(),
  listRecordingDrafts: vi.fn(() => []),
  restoreRecordingDraft: vi.fn(),
  deleteRecordingDraft: vi.fn(),
}));
vi.mock('@/services/file', () => ({ uploadFile: vi.fn() }));
vi.mock('@/services/entryRecording', () => ({
  createRecording: vi.fn(),
  dialectLabel: vi.fn(),
  entryTitle: vi.fn(),
  getEntry: vi.fn(),
  listEntries: vi.fn(),
  pageResults: vi.fn(),
}));
vi.mock('@/services/feedback', () => ({
  confirm: vi.fn(), notify: vi.fn(), notifySuccess: vi.fn(),
}));
vi.mock('@/services/navigation', async (importOriginal) => ({
  ...await importOriginal(),
  goRecordingDetail: vi.fn(),
  goRecordingDrafts: vi.fn(),
}));
vi.mock('@/services/productAnalytics', () => ({
  PRODUCT_EVENTS: { RECORDING_SUBMIT: 'recording_submit' }, trackProductEvent: vi.fn(),
}));

const {
  createRecordingDraftId, draftOwner, listRecordingDrafts, saveRecordingDraft,
} = await import('@/services/recordingDrafts');
const { uploadFile } = await import('@/services/file');
const { createRecording } = await import('@/services/entryRecording');
const { notify, notifySuccess } = await import('@/services/feedback');
const { goRecordingDetail } = await import('@/services/navigation');
const RecordingCreate = (await import('@/pages/recordings/create.vue')).default;

function pageContext() {
  const page = {
    ...RecordingCreate.data(),
    ...RecordingCreate.methods,
    ownerScope: 'user:1',
    dialects: [{ id: 11 }],
    draftReady: true,
    dialects: [{ id: 11 }],
    $refs: { form: { validate: vi.fn(async () => true) } },
  };
  page.audio = { path: 'blob:recording', durationMs: 2300 };
  page.form.usage_dialect_id = 11;
  page.form.original_gloss = '测试录音';
  page.form.speaker_consent_source = 'speaker_oral';
  page.form.speaker_label = '家中长辈';
  return page;
}

beforeEach(() => {
  vi.resetAllMocks();
  createRecordingDraftId.mockReturnValue('reserved-draft');
  listRecordingDrafts.mockReturnValue([]);
  draftOwner.mockReturnValue('user:1');
  globalThis.uni = { getStorageSync: vi.fn(() => 1) };
  saveRecordingDraft.mockResolvedValue({ id: 'draft-1', audio: null, audioError: false });
  uploadFile.mockRejectedValue(new Error('音频格式不支持'));
});

describe('recording submission feedback', () => {
  it('requires a separate speaker dialect and consent for an elder without editing the operator profile', async () => {
    const page = pageContext();
    page.$nextTick = vi.fn(async () => {});
    page.primaryDialect = { id: 11 };
    page.dialects.push({ id: 12 });
    page.setSpeakerConsent('self');
    page.toggleElderRecording();
    page.applyDefaultDialect();
    expect(page.form).toMatchObject({
      record_for_elder: true, usage_dialect_id: '', speaker_consent_source: '', speaker_label: '',
    });
    expect(page.audio.path).toBe('blob:recording');
    expect(page.form.original_gloss).toBe('测试录音');
    page.onDialectChange({ value: 12 });
    await page.submit();
    expect(uploadFile).not.toHaveBeenCalled();
    expect(page.fieldErrors.speaker_consent_source).toBeTruthy();
    page.setSpeakerConsent('speaker_oral');
    page.updateFormField('speaker_label', '家中长辈');
    uploadFile.mockResolvedValue({ url: '/files/voice.mp3', duration_ms: 2300 });
    createRecording.mockResolvedValue({ id: 12, status: 'draft', visibility: false });
    await page.submit();
    const payload = createRecording.mock.calls[0][0];
    expect(payload).toMatchObject({
      publication_consent: 'public-display-v1', usage_dialect_id: 12,
      speaker_consent_source: 'speaker_oral', speaker_label: '家中长辈',
    });
    expect(payload).not.toHaveProperty('record_for_elder');
    expect(page.primaryDialect).toEqual({ id: 11 });
  });

  it('clears declarations and the prior accent on switching back without granting personal consent', () => {
    const page = pageContext();
    page.toggleElderRecording();
    page.onDialectChange({ value: 11 });
    page.setSpeakerConsent('speaker_written');
    page.updateFormField('speaker_label', '家中长辈');
    page.toggleElderRecording();
    expect(page.form).toMatchObject({
      record_for_elder: false, usage_dialect_id: '', speaker_consent_source: '', speaker_label: '',
    });
    expect(page.audio.path).toBe('blob:recording');
    expect(page.dialectChosen).toBe(true);
  });

  it('uses shared submission wording after the recording is created', async () => {
    uploadFile.mockResolvedValue({ url: '/files/voice.mp3', duration_ms: 2300 });
    createRecording.mockResolvedValue({ id: 12, status: 'draft', visibility: false });
    saveRecordingDraft.mockResolvedValue({
      id: 'draft-1', audio: { path: '/saved/recording.mp3', persisted: true }, audioError: false,
    });
    const page = pageContext();
    await page.submit();
    const requestOptions = expect.objectContaining({
      canPresent: expect.any(Function),
      loading: false,
    });
    expect(uploadFile).toHaveBeenCalledWith('/saved/recording.mp3', expect.objectContaining({
      canPresent: expect.any(Function),
      loading: false,
      formData: { purpose: 'recording' },
    }));
    expect(createRecording).toHaveBeenCalledWith(expect.objectContaining({
      publication_consent: 'public-display-v1',
      speaker_consent_source: 'speaker_oral',
      speaker_label: '家中长辈',
    }), requestOptions);
    expect(notifySuccess).toHaveBeenCalledWith('已提交，等待审核');
    expect(goRecordingDetail).toHaveBeenCalledWith(12, { replace: true });
    expect(page.submitted).toBe(true);
  });

  it('submits the original audio and speaker statement throughout validation and upload', async () => {
    const page = pageContext();
    page.$refs.form.validate.mockImplementation(async () => {
      page.onAudioChange({ path: '/other.wav' });
      page.setSpeakerConsent('self');
      page.updateFormField('speaker_label', '其他称呼');
      expect(page.audio.path).toBe('blob:recording');
      expect(page.form.speaker_consent_source).toBe('speaker_oral');
      expect(page.form.speaker_label).toBe('家中长辈');
      return true;
    });
    uploadFile.mockImplementation(async () => {
      // Even a late form update cannot change the statement attached to this upload.
      page.form.speaker_consent_source = 'self';
      page.form.speaker_label = '';
      return { url: '/files/voice.mp3', duration_ms: 2300 };
    });
    createRecording.mockResolvedValue({ id: 12 });
    await page.submit();
    expect(createRecording).toHaveBeenCalledWith(expect.objectContaining({
      speaker_consent_source: 'speaker_oral', speaker_label: '家中长辈',
    }), expect.objectContaining({ loading: false }));
  });

  it('clears the last speaker declaration when a contributor changes the audio', () => {
    const page = pageContext();
    page.onAudioChange({ path: '/next.wav' });
    expect(page.form.speaker_consent_source).toBe('');
    expect(page.form.speaker_label).toBe('');
  });

  it('retains the upload error while confirming a complete draft can be retried', async () => {
    const page = pageContext();
    await page.submit();
    expect(page.draftMessage).toContain('提交失败：音频格式不支持');
    expect(page.draftMessage).toContain('尚未加入个人贡献');
    expect(page.draftMessage).toContain('草稿已保存，可从草稿箱重试');
    expect(createRecording).not.toHaveBeenCalled();
    expect(notifySuccess).not.toHaveBeenCalled();
    expect(goRecordingDetail).not.toHaveBeenCalled();
    expect(page.submitting).toBe(false);
    expect(page.submitted).toBe(false);
  });

  it('keeps the upload error and warns when only text was saved', async () => {
    saveRecordingDraft.mockResolvedValue({ id: 'draft-1', audio: null, audioError: true });
    const page = pageContext();
    await page.submit();
    expect(page.draftMessage).toContain('提交失败：音频格式不支持');
    expect(page.draftMessage).toContain('音频保存失败');
    expect(page.draftMessage).toContain('请保留本页重试');
    expect(page.draftMessage).not.toContain('从草稿箱重试');
  });

  it('keeps quota failure visible without claiming the draft can be restored', async () => {
    saveRecordingDraft.mockRejectedValue(new Error('草稿箱已满，请清理后重试'));
    const page = pageContext();
    await page.submit();
    expect(page.draftMessage).toContain('提交失败：音频格式不支持');
    expect(page.draftMessage).toContain('草稿箱已满');
    expect(page.draftMessage).toContain('请保留本页重试');
    expect(page.draftMessage).not.toContain('从草稿箱重试');
    expect(notify).toHaveBeenLastCalledWith({ title: '提交失败，请查看页面说明', icon: 'none' });
  });

  it('does not promise restoration of edits made while saving', async () => {
    const page = pageContext();
    saveRecordingDraft.mockImplementation(async () => {
      page.form.original_gloss += '新修改';
      return { id: 'draft-1', audioError: false };
    });
    await page.submit();
    expect(page.draftMessage).toContain('新修改仍待保存');
    expect(page.draftMessage).not.toContain('从草稿箱重试');
  });

  it('shows one recovery instruction when audio persistence fails', async () => {
    saveRecordingDraft.mockResolvedValue({ id: 'draft-1', audio: null, audioError: true });
    const page = pageContext();
    await page.submit();
    expect(page.draftMessage.match(/请保留本页重试/g)).toHaveLength(1);
    expect(notify).toHaveBeenLastCalledWith({ title: '提交失败，请查看页面说明', icon: 'none' });
  });

  it('reports recording API failure after upload and retains recovery instructions', async () => {
    uploadFile.mockResolvedValue({ url: '/files/voice.mp3', duration_ms: 2300 });
    createRecording.mockRejectedValue(new Error('录音提交服务暂不可用'));
    const page = pageContext();
    await page.submit();
    expect(page.draftMessage).toContain('提交失败：录音提交服务暂不可用');
    expect(page.draftMessage).toContain('从草稿箱重试');
    expect(goRecordingDetail).not.toHaveBeenCalled();
    expect(notifySuccess).not.toHaveBeenCalled();
  });
});
