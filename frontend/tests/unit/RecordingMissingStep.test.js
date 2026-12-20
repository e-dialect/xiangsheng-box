import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';

vi.mock('@/services/feedback', () => ({
  notify: vi.fn(), notifySuccess: vi.fn(), confirm: vi.fn(),
}));
const { notify } = await import('@/services/feedback');
const RecordingCreate = (await import('@/pages/recordings/create.vue')).default;

function pageContext(audio = {}, fields = {}) {
  return {
    ...RecordingCreate.methods,
    dialects: [{ id: 2 }],
    audio,
    dialects: [{ id: 2 }],
    form: fields,
    fieldErrors: {},
    validationTarget: '',
    $refs: { form: { validate: vi.fn(async () => true) } },
    $nextTick: vi.fn(async () => {}),
  };
}

describe('first missing recording step', () => {
  beforeEach(() => vi.clearAllMocks());
  it.each([
    [{}, {}, 'record-required-audio', '请先录音或选择一段音频'],
    [{ path: 'blob:expired', invalid: true }, { usage_dialect_id: 2, original_gloss: '已有大意' }, 'record-required-audio', '请先录音或选择一段音频'],
    [{ path: 'blob:audio' }, {}, 'record-required-dialect', '请选择这段话的使用地区'],
    [{ path: 'blob:audio' }, { usage_dialect_id: 2 }, 'record-required-gloss', '请用自己的话简单说明意思'],
    [{ path: 'blob:audio' }, { usage_dialect_id: 2, original_gloss: '大意' }, 'record-speaker-consent', '请选择发声人及其同意方式'],
  ])('gives the first missing action and its section', async (audio, fields, target, message) => {
    const page = pageContext(audio, fields);
    expect(await page.validateForm()).toBe(false);
    expect(page.validationTarget).toBe(target);
    expect(Object.values(page.fieldErrors)[0]).toBe(message);
    expect(notify).not.toHaveBeenCalled();
  });

  it('preserves a draft from another catalogue and asks for a valid local choice before submission', async () => {
    const fields = { usage_dialect_id: 9, original_gloss: '草稿里的意思', speaker_consent_source: 'self' };
    const page = pageContext({ path: 'blob:audio' }, fields);
    expect(await page.validateForm()).toBe(false);
    expect(page.validationTarget).toBe('record-required-dialect');
    expect(page.form.usage_dialect_id).toBe(9);
    expect(RecordingCreate.computed.selectedDialectLabel.call(page)).toBe('原口音不可用');
  });

  it('keeps a generic notice for an unexpected base-form validation failure', async () => {
    const page = pageContext({ path: 'blob:audio' }, { usage_dialect_id: 2, original_gloss: '大意', speaker_consent_source: 'self' });
    page.$refs.form.validate.mockResolvedValue(false);
    expect(await page.validateForm()).toBe(false);
    expect(notify).toHaveBeenCalledWith({ title: '请检查填写内容', icon: 'none' });
    expect(page.validationTarget).toBe('');
  });

  it('repeats navigation to the same missing section on another submit', async () => {
    const page = pageContext();
    await page.validateForm();
    page.$nextTick.mockImplementation(async () => {
      expect(page.validationTarget).toBe('');
    });
    await page.validateForm();
    expect(page.validationTarget).toBe('record-required-audio');
  });

  it('does not redirect a complete form or change draft contents', async () => {
    const form = {
      usage_dialect_id: 2, original_gloss: '大意', rights_statement: '原授权', speaker_consent_source: 'self',
    };
    const page = pageContext({ path: 'blob:audio' }, form);
    expect(await page.validateForm()).toBe(true);
    expect(page.validationTarget).toBe('');
    expect(page.form).toEqual(form);
    expect(page.$nextTick).not.toHaveBeenCalled();
  });
});
