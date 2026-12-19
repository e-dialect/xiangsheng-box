import {
  afterEach, expect, it, vi,
} from 'vitest';
import {
  markRecordingSubmitted, recordingSubmissionStamp, takeRecordingSubmission,
} from '@/services/recordingSubmissionFeedback';

afterEach(() => {
  takeRecordingSubmission(null);
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it('marks only the matching recording in the same session and consumes it once', () => {
  let token = 'owner-A';
  vi.stubGlobal('uni', { getStorageSync: () => token });
  markRecordingSubmitted(17);
  expect(takeRecordingSubmission('17')).toBe(true);
  expect(takeRecordingSubmission(17)).toBe(false);
  markRecordingSubmitted(17);
  expect(takeRecordingSubmission(18)).toBe(false);
  expect(takeRecordingSubmission(17)).toBe(false);
  markRecordingSubmitted(17);
  token = 'owner-B';
  expect(takeRecordingSubmission(17)).toBe(false);
});

it('does not reuse an expired submission marker', () => {
  const clock = vi.spyOn(Date, 'now').mockReturnValue(100);
  markRecordingSubmitted(17);
  clock.mockReturnValue(16_000);
  expect(takeRecordingSubmission(17)).toBe(false);
});

it('takes the dialect and calendar date only from the authorized recording response', () => {
  const detail = {
    usage_dialect: { name: '合成方言' },
    recorder: { id: 7 },
    status: 'draft',
    created_at: '2026-12-19T23:50:00+08:00',
    recorded_place: { name: '私人录音地点' },
    private_location: { local_place: '隐私夹具' },
    updated_at: '2026-12-20T01:15:20+08:00',
  };
  expect(recordingSubmissionStamp(detail, '7')).toEqual({
    dialect: '合成方言',
    date: '2026-12-19',
  });
  expect(recordingSubmissionStamp(detail, '8')).toBeNull();
  expect(recordingSubmissionStamp({ ...detail, status: 'withdrawn' }, '7')).toBeNull();
  expect(recordingSubmissionStamp({ ...detail, status: 'rejected' }, '7')).toBeNull();
  expect(recordingSubmissionStamp({ ...detail, created_at: 'missing' }, '7')).toEqual({
    dialect: '合成方言', date: '',
  });
  expect(recordingSubmissionStamp({
    ...detail, created_at: undefined, usage_dialect: null,
  }, '7')).toBeNull();
});
