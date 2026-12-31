import { readFileSync } from 'node:fs';
import { resolve as resolvePath } from 'node:path';
import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';
import RecordingDetails from '@/components/details/RecordingDetailBody.vue';
import { createCurationAction, resubmitRecording } from '@/services/entryRecording';
import { notify } from '@/services/feedback';
import { chooseAudioFile, uploadFile } from '@/services/file';

vi.mock('@/services/entryRecording', async (original) => ({
  ...(await original()),
  createCurationAction: vi.fn(),
  resubmitRecording: vi.fn(),
}));
vi.mock('@/services/feedback', () => ({ confirm: vi.fn(), notify: vi.fn() }));
vi.mock('@/services/file', () => ({
  chooseAudioFile: vi.fn(),
  supportsAudioFileSelection: vi.fn(() => true),
  uploadFile: vi.fn(),
}));

const sessionToken = 'test-moderation-session';
function pageContext(refName, validate) {
  return {
    ...RecordingDetails.data(),
    ...RecordingDetails.methods,
    id: 42,
    recording: { updated_at: 'revision-before-review' },
    revision: { original_gloss: ' 修订含义 ', speaker_consent_source: 'self', speaker_label: '' },
    replacement: { path: '/replacement.wav' },
    takedown: { reason: ' 说明为何下架 ' },
    sessionToken,
    $refs: { [refName]: { validate } },
    load: vi.fn(),
  };
}

describe.each([
  ['resubmit', 'revisionForm', resubmitRecording],
  ['takeDown', 'takedownForm', createCurationAction],
])('%s moderation form', (method, refName, mutate) => {
  beforeEach(() => {
    vi.stubGlobal('uni', { getStorageSync: () => sessionToken });
    uploadFile.mockResolvedValue({ url: '/replacement-media' });
  });

  it('keeps edits and skips mutations when the shared form does not validate', async () => {
    const validate = vi.fn()
      .mockResolvedValueOnce({ invalid: true })
      .mockResolvedValueOnce(undefined);
    const page = pageContext(refName, validate);
    await page[method]();
    await page[method]();
    expect(validate).toHaveBeenCalledTimes(2);
    expect(uploadFile).not.toHaveBeenCalled();
    expect(mutate).not.toHaveBeenCalled();
    expect(page.load).not.toHaveBeenCalled();
    expect(page.busy).toBe(false);
  });

  it('awaits one validation across repeated submissions and preserves the request payload', async () => {
    let finish;
    const validate = vi.fn(() => new Promise((resolve) => { finish = resolve; }));
    const page = pageContext(refName, validate);
    const first = page[method]();
    await page[method]();
    expect(validate).toHaveBeenCalledOnce();
    expect(mutate).not.toHaveBeenCalled();
    expect(uploadFile).not.toHaveBeenCalled();
    finish(true);
    await first;
    expect(mutate).toHaveBeenCalledOnce();
    if (method === 'resubmit') {
      expect(resubmitRecording).toHaveBeenCalledWith(42, {
        original_gloss: '修订含义',
        publication_consent: 'public-display-v1',
        speaker_consent_source: 'self',
        speaker_label: '',
        audio_url: '/replacement-media',
      });
    } else {
      expect(createCurationAction).toHaveBeenCalledWith({
        target_type: 'recording',
        target_id: 42,
        action_type: 'review',
        changes: { status: 'rejected', revision: 'revision-before-review' },
        reason: '说明为何下架',
      });
    }
    expect(page.load).toHaveBeenCalledOnce();
    expect(page.busy).toBe(false);
  });

  it('discards a successful validation if the session changes while it is pending', async () => {
    const validate = vi.fn(async () => {
      vi.stubGlobal('uni', { getStorageSync: () => 'different-session' });
      return true;
    });
    const page = pageContext(refName, validate);
    await page[method]();
    expect(uploadFile).not.toHaveBeenCalled();
    expect(mutate).not.toHaveBeenCalled();
    expect(page.load).not.toHaveBeenCalled();
  });
});

it('distinguishes missing, unregistered and withdrawn consent only in the active owner detail', () => {
  const session = { token: sessionToken, id: 7 };
  vi.stubGlobal('uni', { getStorageSync: (key) => session[key] });
  try {
    const recording = { recorder: { id: 7 }, status: 'draft' };
    const page = {
      recording,
      sessionToken,
      sessionUserId: 7,
      discussionActive: true,
    };
    const message = () => RecordingDetails.computed.consentReceipt.call(page);
    expect(message()).toBe('');
    recording.publication_consent_version = null;
    expect(message()).toContain('没有登记');
    recording.publication_consent_version = 'other-version';
    expect(message()).toBe('');
    recording.publication_consent_version = 'public-display-v1';
    expect(message()).toContain('审核试听');
    recording.status = 'withdrawn';
    expect(message()).toContain('已撤回');
    page.fromShare = true;
    expect(message()).toBe('');
    page.fromShare = false;
    page.discussionActive = false;
    expect(message()).toBe('');
    page.discussionActive = true;
    session.id = 8;
    expect(message()).toBe('');
    session.id = 7;
    session.token = 'new-session';
    expect(message()).toBe('');
  } finally {
    vi.unstubAllGlobals();
  }
});

describe('resubmit inline microphone capture, compliance interlocks and lifecycle stops', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.stubGlobal('uni', { getStorageSync: () => sessionToken });
    uploadFile.mockResolvedValue({ url: '/uploaded-mic-audio' });
  });

  it('resets consent declaration and word reading_type on new audio, and falls back to text-only after clear', async () => {
    const stopActiveSession = vi.fn();
    const validate = vi.fn(async () => true);
    const page = {
      ...RecordingDetails.data(),
      ...RecordingDetails.methods,
      id: 58,
      recording: {
        id: 58,
        recording_type: 'word',
        reading_type: 'colloquial',
        updated_at: 'rev-1',
      },
      revision: {
        original_gloss: ' 补录后的新大意 ',
        speaker_consent_source: 'other_confirmed',
        speaker_label: '外婆',
        reading_type: 'colloquial',
      },
      sessionToken,
      $refs: {
        revisionForm: { validate },
        resubmitCapture: { stopActiveSession },
      },
      load: vi.fn(),
    };

    page.openResubmitCapture();
    expect(page.resubmitCaptureOpen).toBe(true);

    page.applyReplacementAudio({
      path: 'blob:http://localhost/new-clip',
      name: '刚录好的乡音',
      origin: 'record',
    });
    expect(page.replacement).toMatchObject({
      path: 'blob:http://localhost/new-clip',
      origin: 'record',
    });
    expect(page.revision.speaker_consent_source).toBe('');
    expect(page.revision.speaker_label).toBe('');
    expect(page.revision.reading_type).toBe('unknown');

    // Also verify file picker path triggers the same compliance reset
    page.chooseDeclaration('self');
    page.revision.reading_type = 'literary';
    chooseAudioFile.mockResolvedValueOnce({ path: '/picked.m4a', name: '本地重录.m4a' });
    await page.chooseReplacement();
    expect(page.replacement).toMatchObject({ path: '/picked.m4a' });
    expect(page.revision.speaker_consent_source).toBe('');
    expect(page.revision.reading_type).toBe('unknown');

    // Clear new audio -> fall back to text-only resubmission
    page.clearReplacementAudio();
    expect(stopActiveSession).toHaveBeenCalledTimes(1);
    expect(page.replacement).toBeNull();
    expect(page.resubmitCaptureOpen).toBe(false);

    page.chooseDeclaration('self');
    await page.resubmit();
    expect(uploadFile).not.toHaveBeenCalled();
    expect(resubmitRecording).toHaveBeenCalledWith(58, {
      original_gloss: '补录后的新大意',
      publication_consent: 'public-display-v1',
      speaker_consent_source: 'self',
      speaker_label: '',
      reading_type: 'unknown',
    });
  });

  it('stops active AudioCapture session on hideDetail, disposeDetail, recording switch and sessionToken change', () => {
    const stopActiveSession = vi.fn();
    const page = {
      ...RecordingDetails.data(),
      ...RecordingDetails.methods,
      id: 42,
      discussionActive: true,
      sessionToken,
      replacement: { path: '/temp-record.mp3', name: '刚录好的乡音' },
      resubmitCaptureOpen: true,
      tabState: { session: '', drafts: new Map(), feed: [] },
      $refs: {
        resubmitCapture: { stopActiveSession },
        player: { stopPlayback: vi.fn() },
      },
      closePoster: vi.fn(),
    };

    page.hideDetail();
    expect(stopActiveSession).toHaveBeenCalledTimes(1);
    expect(page.replacement).toBeNull();
    expect(page.resubmitCaptureOpen).toBe(false);

    page.replacement = { path: '/temp-2.mp3' };
    page.resubmitCaptureOpen = true;
    page.disposeDetail();
    expect(stopActiveSession).toHaveBeenCalledTimes(2);
    expect(page.replacement).toBeNull();

    page.replacement = { path: '/temp-3.mp3' };
    page.resubmitCaptureOpen = true;
    RecordingDetails.watch.id.call(page, 99, 42);
    expect(stopActiveSession).toHaveBeenCalledTimes(3);
    expect(page.replacement).toBeNull();

    page.replacement = { path: '/temp-4.mp3' };
    page.resubmitCaptureOpen = true;
    RecordingDetails.watch.sessionToken.call(page, 'another-token', sessionToken);
    expect(stopActiveSession).toHaveBeenCalledTimes(4);
    expect(page.replacement).toBeNull();
  });

  it('uses platform-neutral album permission copy instead of WeChat-only wording', () => {
    const detailPath = resolvePath(
      process.cwd(),
      'src/components/details/RecordingDetailBody.vue',
    );
    const sourceText = readFileSync(detailPath, 'utf8');
    expect(sourceText).not.toContain('微信相册权限');
    expect(sourceText).toContain('未保存，请检查系统相册权限后重试');
  });

  it('keeps capture panel mounted on AudioCapture @clear for re-recording and blocks resubmit while capture is active', async () => {
    const stopActiveSession = vi.fn();
    const captureInstance = {
      starting: false,
      recording: false,
      selectingFile: false,
      nativeBusy: false,
      stopActiveSession,
    };
    const validate = vi.fn(async () => true);
    const page = {
      ...RecordingDetails.data(),
      ...RecordingDetails.methods,
      id: 77,
      recording: {
        id: 77,
        recording_type: 'word',
        reading_type: 'literary',
        updated_at: 'rev-77',
      },
      revision: {
        original_gloss: '重新录制中',
        speaker_consent_source: 'self',
        speaker_label: '',
        reading_type: 'literary',
      },
      sessionToken,
      $refs: { revisionForm: { validate } },
      load: vi.fn(),
    };

    page.openResubmitCapture();
    page.setResubmitCaptureRef(captureInstance);
    page.applyReplacementAudio({
      path: 'blob:http://localhost/take-1',
      name: '第一遍录音',
      origin: 'record',
    });
    page.chooseDeclaration('self');
    expect(page.resubmitCaptureOpen).toBe(true);

    // Clicking AudioCapture's internal "重新录制" emits @clear before starting next take:
    // panel MUST stay open and stopActiveSession must NOT abort the impending restart!
    page.onResubmitCaptureClear();
    expect(page.replacement).toBeNull();
    expect(page.resubmitCaptureOpen).toBe(true);
    expect(page.revision.speaker_consent_source).toBe('');
    expect(stopActiveSession).not.toHaveBeenCalled();

    // While microphone is starting or actively recording, resubmit is blocked
    captureInstance.recording = true;
    page.chooseDeclaration('self');
    expect(page.isResubmitCaptureBusy()).toBe(true);
    await page.resubmit();
    expect(notify).toHaveBeenCalledWith({ title: '请先完成或停止当前录音后再提交' });
    expect(validate).not.toHaveBeenCalled();
    expect(resubmitRecording).not.toHaveBeenCalled();

    // Once recording stops, resubmit proceeds normally
    captureInstance.recording = false;
    expect(page.isResubmitCaptureBusy()).toBe(false);
    await page.resubmit();
    expect(resubmitRecording).toHaveBeenCalledTimes(1);
  });
});
