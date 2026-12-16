import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';

vi.mock('@/utils/rawRequest', () => ({
  default: { get: vi.fn(), post: vi.fn() },
}));

const rawRequest = (await import('@/utils/rawRequest')).default;
const exams = await import('@/services/exams');

function attempt(overrides = {}) {
  return {
    token: 'a'.repeat(43),
    expires_at: '2026-12-20T12:00:00Z',
    questions: Array.from({ length: 20 }, (_, index) => ({
      id: index + 1,
      question: `题目 ${index + 1}`,
      options: ['甲', '乙', '丙', '丁'],
      answer: 0,
      audio_url: '',
    })),
    ...overrides,
  };
}

describe('regional exam API and privacy boundary', () => {
  const storage = {};
  beforeEach(() => {
    vi.clearAllMocks();
    Object.keys(storage).forEach((key) => delete storage[key]);
    global.uni = {
      getStorageSync: vi.fn((key) => storage[key] ?? ''),
      setStorageSync: vi.fn((key, value) => { storage[key] = value; }),
      removeStorageSync: vi.fn((key) => { delete storage[key]; }),
    };
  });

  it('starts and resumes an exact 20-question attempt without credentials in a route', async () => {
    rawRequest.post.mockResolvedValueOnce(attempt()).mockResolvedValueOnce(attempt());
    const started = await exams.startExam();
    exams.saveExamToken(started.token);
    expect(exams.readExamToken()).toBe(started.token);
    await exams.resumeExam(started.token);
    expect(rawRequest.post).toHaveBeenNthCalledWith(1, '/exams/start/', {}, expect.objectContaining({ auth: false, visitor: false }));
    expect(rawRequest.post).toHaveBeenNthCalledWith(2, '/exams/resume/', { token: started.token }, expect.objectContaining({ auth: false }));
    expect(exams.examReportMessage('b'.repeat(32)).path).not.toContain(started.token);
  });

  it('shares only a bounded share id and projects reports to public score fields', async () => {
    rawRequest.post.mockResolvedValueOnce({ share_id: 's'.repeat(32) });
    expect(await exams.setExamSharing('a'.repeat(43), true)).toBe('s'.repeat(32));
    rawRequest.get.mockResolvedValueOnce({
      score: 85, level: '熟练', correct: 17, total: 20, name: 'private', token: 'secret',
    });
    expect(await exams.loadExamReport('s'.repeat(32))).toEqual({
      score: 85, level: '熟练', correct: 17, total: 20,
    });
    expect(rawRequest.get).toHaveBeenCalledWith(`/exams/reports/${'s'.repeat(32)}/`, null, expect.objectContaining({ auth: false }));
  });

  it('keeps certificate access fields explicit and resolves historical route aliases', async () => {
    rawRequest.get.mockResolvedValueOnce({
      id: 'PLPT0123456789ABCDEF0123',
      level: 2,
      status: 'revoked',
      issued_at: '2026-01-01',
      name_masked: '林**',
      name: '林某某',
      place: '莆田',
      grade: '合格',
      sequence: 2,
      scores: [20, 25, 25, 20],
      secret: 'hidden',
    });
    expect(await exams.loadExamCertificate('PLPT0123456789ABCDEF0123')).toEqual({
      id: 'PLPT0123456789ABCDEF0123',
      level: 2,
      status: 'revoked',
      issued_at: '2026-01-01',
      name_masked: '林**',
      name: '林某某',
      place: '莆田',
      grade: '合格',
      sequence: 2,
      scores: [20, 25, 25, 20],
    });
    expect(exams.legacyExamDestination('/PuxianExam')).toEqual({ route: '/pages/exams/index', params: { legacy: '1' } });
    expect(exams.legacyExamDestination('/users/certificate/PLPT0123456789ABCDEF0123')).toEqual({
      route: '/pages/exams/certificate', params: { id: 'PLPT0123456789ABCDEF0123', legacy: '1' },
    });
    expect(exams.legacyExamDestination('/users/certificate/PLPT1234567890')).toEqual({
      route: '/pages/exams/certificate',
      params: { id: 'PLPT1234567890', legacy: '1' },
    });
    expect(exams.legacyExamDestination('/users/certificate/not-a-cert')).toBeNull();
  });

  it('limits certificate QR contents to the current web origin, mount and public number', () => {
    const id = 'PLPT9012345678';
    expect(exams.examCertificateVerificationUrl(id, 'https://fixture.test', '/preview/'))
      .toBe(`https://fixture.test/preview/pages/exams/certificate?id=${id}`);
    expect(exams.examCertificateVerificationUrl(id, 'http://127.0.0.1:18682'))
      .toBe(`http://127.0.0.1:18682/pages/exams/certificate?id=${id}`);
    expect(exams.examCertificateVerificationUrl(`${id}&token=private`, 'https://fixture.test')).toBe('');
    expect(exams.examCertificateVerificationUrl(id, 'https://user:pass@example.invalid')).toBe('');
    expect(exams.examCertificateVerificationUrl(id, 'https://fixture.test', '//other.test')).toBe('');
  });
});
