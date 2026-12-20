import { flushPromises, mount } from '@vue/test-utils';
import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';

vi.mock('@/services/exams', () => ({
  clearExamAttempt: vi.fn(),
  examCertificateVerificationUrl: vi.fn(),
  examReportMessage: vi.fn((id) => (id ? {
    title: '成绩',
    path: `/pages/exams/report?id=${id}`,
    query: `id=${id}`,
  } : null)),
  loadExamCertificate: vi.fn(),
  loadExamReport: vi.fn().mockResolvedValue({
    score: 85, level: '熟练', correct: 17, total: 20,
  }),
  readExamAnswers: vi.fn(() => ({})),
  readExamToken: vi.fn(() => ''),
  resumeExam: vi.fn(),
  saveExamAnswers: vi.fn(),
  saveExamToken: vi.fn(),
  setExamSharing: vi.fn(),
  startExam: vi.fn(),
  submitExam: vi.fn(),
}));
vi.mock('@/services/navigation', () => ({
  ROUTES: {
    exams: '/pages/exams/index',
    examCertificate: '/pages/exams/certificate',
    examReport: '/pages/exams/report',
  },
  openPage: vi.fn(),
}));
vi.mock('@/services/platform', () => ({
  isH5Runtime: vi.fn(() => false),
  isWechatMiniProgram: () => false,
}));
vi.mock('@/services/pageShare', () => ({
  WECHAT_SHARE_IMAGE: '/static/share-cover.png',
  sharePage: vi.fn(),
  showWechatShareMenu: vi.fn(),
}));

const examApi = await import('@/services/exams');
const { openPage } = await import('@/services/navigation');
const { isH5Runtime } = await import('@/services/platform');
const { default: ExamPage } = await import('@/pages/exams/index.vue');
const { default: ReportPage } = await import('@/pages/exams/report.vue');
const { default: CertificatePage } = await import('@/pages/exams/certificate.vue');

const token = 'a'.repeat(43);
const shareId = 's'.repeat(32);
const questions = Array.from({ length: 20 }, (_, index) => ({
  id: index + 1, question: `题目 ${index + 1}`, options: ['甲', '乙', '丙', '丁'], audio_url: '',
}));

function mountPage(Page) {
  return mount(Page, {
    global: {
      stubs: {
        PageShell: { template: '<main><slot /></main>' },
        BaseLoading: true,
        TQrcode: { data: () => ({ canvasReady: true }), template: '<div />' },
        BaseForm: { template: '<form><slot /></form>' },
        BaseField: { props: ['label', 'placeholder'], template: '<label>{{ label }}<input :placeholder="placeholder" /></label>' },
        EmptyState: {
          props: ['title', 'description', 'actionText'],
          emits: ['action'],
          template: '<section><p>{{ title }} {{ description }}</p><button @click="$emit(\'action\')">{{ actionText }}</button></section>',
        },
        BaseButton: {
          props: ['text', 'disabled', 'loading'],
          emits: ['click'],
          template: '<button :disabled="disabled || loading" @click="$emit(\'click\')">{{ text }}</button>',
        },
      },
    },
  });
}

describe('exam pages', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    isH5Runtime.mockReturnValue(false);
    global.uni = {
      getStorageSync: vi.fn(() => ''),
      setStorageSync: vi.fn(),
      removeStorageSync: vi.fn(),
    };
  });

  it('collects all answers, submits them, and shares only the public id', async () => {
    examApi.startExam.mockResolvedValueOnce({
      token, questions, result: null, share_id: '',
    });
    examApi.submitExam.mockResolvedValueOnce({
      score: 100, level: '熟练', correct: 20, total: 20,
    });
    examApi.resumeExam.mockResolvedValueOnce({
      token,
      questions,
      result: {
        score: 100, level: '熟练', correct: 20, total: 20,
      },
      share_id: '',
    });
    examApi.setExamSharing.mockResolvedValueOnce(shareId);
    const wrapper = mountPage(ExamPage);
    wrapper.vm.$options.onLoad.call(wrapper.vm);
    await flushPromises();
    questions.forEach((question) => wrapper.vm.choose(question, 0));
    await wrapper.vm.submit();
    const submittedAnswers = expect.objectContaining({ 1: 0, 20: 0 });
    expect(examApi.submitExam).toHaveBeenCalledWith(token, submittedAnswers);
    expect(wrapper.text()).toContain('100');
    await wrapper.vm.enableShare();
    const appMessage = ExamPage.onShareAppMessage.call(wrapper.vm);
    const timelineMessage = ExamPage.onShareTimeline.call(wrapper.vm);
    expect(appMessage.path).toBe(`/pages/exams/report?id=${shareId}`);
    expect(timelineMessage.query).toBe(`id=${shareId}`);
    expect(JSON.stringify([appMessage, timelineMessage])).not.toContain(token);
    expect(JSON.stringify([appMessage, timelineMessage])).not.toContain('answers');
    wrapper.vm.openReport();
    expect(openPage).toHaveBeenCalledWith('/pages/exams/report', { id: shareId });
    wrapper.vm.openCertificate();
    expect(openPage).toHaveBeenCalledWith('/pages/exams/certificate');
    expect(JSON.stringify(openPage.mock.calls)).not.toContain(token);
    wrapper.unmount();
  });

  it('lets a visitor enter a certificate id when opening the verifier directly', async () => {
    examApi.loadExamCertificate.mockResolvedValueOnce({
      id: 'PLPT0123456789ABCDEF0123', status: 'revoked', level: 1, name_masked: '林**',
    });
    const wrapper = mountPage(CertificatePage);
    wrapper.vm.$options.onLoad.call(wrapper.vm, {});
    await flushPromises();
    expect(examApi.loadExamCertificate).not.toHaveBeenCalled();
    expect(wrapper.text()).toContain('输入证书编号');
    wrapper.vm.form.id = 'PLPT0123456789ABCDEF0123';
    wrapper.vm.lookup();
    await flushPromises();
    expect(examApi.loadExamCertificate).toHaveBeenCalledWith('PLPT0123456789ABCDEF0123');
    expect(wrapper.vm.certificate.id).toBe('PLPT0123456789ABCDEF0123');
    wrapper.vm.newLookup();
    expect(wrapper.vm.certificate).toBeNull();
    expect(wrapper.vm.form.id).toBe('');
    wrapper.unmount();
  });

  it('starts a new anonymous attempt after a locally saved attempt has expired', async () => {
    examApi.readExamToken.mockReturnValueOnce(token);
    examApi.resumeExam.mockRejectedValueOnce({ statusCode: 404 });
    const renewed = 'b'.repeat(43);
    examApi.startExam.mockResolvedValueOnce({
      token: renewed, questions, result: null, share_id: '',
    });
    const wrapper = mountPage(ExamPage);
    await wrapper.vm.load();
    expect(examApi.clearExamAttempt).toHaveBeenCalledOnce();
    expect(examApi.saveExamToken).toHaveBeenCalledWith(renewed);
    expect(wrapper.vm.questions.length).toBe(20);
    wrapper.unmount();
  });

  it('revokes a public result only after the visitor confirms', async () => {
    examApi.readExamToken.mockReturnValueOnce(token);
    examApi.resumeExam.mockResolvedValueOnce({
      token,
      questions,
      result: {
        score: 100, level: '熟练', correct: 20, total: 20,
      },
      share_id: shareId,
    });
    examApi.setExamSharing.mockResolvedValueOnce('');
    const wrapper = mountPage(ExamPage);
    await wrapper.vm.load();
    const button = (label) => wrapper.findAll('button').find((item) => item.text() === label);
    await button('撤回成绩分享').trigger('click');
    expect(examApi.setExamSharing).not.toHaveBeenCalled();
    await button('取消').trigger('click');
    expect(button('撤回分享')).toBeUndefined();
    await button('撤回成绩分享').trigger('click');
    await button('撤回分享').trigger('click');
    await flushPromises();
    expect(examApi.setExamSharing).toHaveBeenCalledWith(token, false);
    expect(button('生成成绩分享链接')).toBeDefined();
    wrapper.unmount();
  });

  it('shows only the whitelisted public report data', async () => {
    const wrapper = mountPage(ReportPage);
    wrapper.vm.$options.onLoad.call(wrapper.vm, { id: shareId });
    await flushPromises();
    expect(examApi.loadExamReport).toHaveBeenCalledWith(shareId);
    expect(wrapper.text()).toContain('85');
    expect(wrapper.text()).not.toContain(token);
    wrapper.unmount();
  });

  it('clears the result and print action when the active account signs out', async () => {
    const id = 'PLPT0123456789';
    const session = { id: '7', token: 'local-session' };
    uni.getStorageSync.mockImplementation((key) => session[key] || '');
    isH5Runtime.mockReturnValue(true);
    examApi.examCertificateVerificationUrl.mockReturnValue('/verify');
    examApi.loadExamCertificate.mockResolvedValueOnce({
      id, status: 'valid', name: '合成持证人', place: '模拟考点', scores: [65],
    });
    const page = mountPage(CertificatePage);
    await page.vm.load(id);
    expect(page.text()).toContain('打印或保存为 PDF');
    window.dispatchEvent(new Event('storage'));
    expect(page.vm.certificate?.id).toBe(id);
    session.token = '';
    window.dispatchEvent(new Event('storage'));
    await flushPromises();
    expect(page.vm.certificate).toBeNull();
    expect(page.text()).not.toMatch(/合成持证人|模拟考点|成绩记录|打印/);
    expect(page.text()).toContain('重新查验');
    page.unmount();
  });

  it('checks session replacement on print before the browser signals the change', async () => {
    const session = { id: '7', token: 'first' };
    uni.getStorageSync.mockImplementation((key) => session[key] || '');
    isH5Runtime.mockReturnValue(true);
    examApi.examCertificateVerificationUrl.mockReturnValue('/verify');
    const id = 'PLPT0123456789';
    examApi.loadExamCertificate.mockResolvedValueOnce({ id, status: 'valid', name: '合成' });
    const print = vi.spyOn(window, 'print').mockImplementation(() => {});
    const page = mountPage(CertificatePage);
    await page.vm.load(id);
    session.token = 'second';
    page.vm.print();
    expect(print).not.toHaveBeenCalled();
    expect(page.vm.certificate).toBeNull();
    page.unmount();
    print.mockRestore();
  });

  it('drops an old response without overwriting a later public lookup', async () => {
    const session = { id: '7', token: 'first' };
    uni.getStorageSync.mockImplementation((key) => session[key] || '');
    const id = 'PLPT0123456789';
    let finish;
    examApi.loadExamCertificate.mockReturnValueOnce(new Promise((resolve) => { finish = resolve; }));
    const page = mountPage(CertificatePage);
    const pending = page.vm.load(id);
    session.id = '';
    session.token = '';
    page.vm.$options.onShow.call(page.vm);
    expect(page.vm.loading).toBe(false);
    const masked = { id, status: 'valid', name_masked: '合**' };
    examApi.loadExamCertificate.mockResolvedValueOnce(masked);
    await page.vm.load(id);
    finish({ id, status: 'valid', name: '合成' });
    await pending;
    expect(page.vm.certificate).toEqual(masked);
    page.unmount();
  });

  it('discards an in-flight result if account storage changed before a lifecycle event', async () => {
    const session = { id: '7', token: 'first' };
    uni.getStorageSync.mockImplementation((key) => session[key] || '');
    const id = 'PLPT0123456789';
    examApi.loadExamCertificate.mockResolvedValueOnce({ id, name: '合成', status: 'valid' });
    const page = mountPage(CertificatePage);
    const response = page.vm.load(id);
    session.id = '8';
    await response;
    expect(page.vm.certificate).toBeNull();
    expect(page.vm.loading).toBe(false);
    page.unmount();
  });

  it('prints a public certificate as a masked verification record with a QR destination', async () => {
    const id = 'PLPT9012345678';
    const url = `http://localhost/pages/exams/certificate?id=${id}`;
    isH5Runtime.mockReturnValue(true);
    examApi.examCertificateVerificationUrl.mockReturnValue(url);
    examApi.loadExamCertificate.mockResolvedValueOnce({
      id, status: 'valid', level: 1, name_masked: '历**',
    });
    const print = vi.spyOn(window, 'print').mockImplementation(() => {});
    const wrapper = mountPage(CertificatePage);
    wrapper.vm.$options.onLoad.call(wrapper.vm, { id });
    await flushPromises();
    expect(wrapper.text()).toContain('莆仙话能力证书查验');
    expect(wrapper.text()).toContain('历**');
    expect(wrapper.vm.verificationUrl).toBe(url);
    await wrapper.findAll('button').find((item) => item.text() === '打印查验记录').trigger('click');
    expect(print).toHaveBeenCalledOnce();
    wrapper.unmount();
    print.mockRestore();
  });
});
