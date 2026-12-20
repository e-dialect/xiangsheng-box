import { enableAutoUnmount, flushPromises, mount } from '@vue/test-utils';
import {
  afterEach, beforeEach, describe, expect, it, vi,
} from 'vitest';
import { startMailSequence } from '@/pages/mails/services/mailSequence';
import { getMailDetails } from '@/services/mail';
import { hydrateAppSessionFromStorage } from '@/services/session';
import { requireAuth } from '@/services/authGuard';

vi.mock('@/services/authGuard', () => ({ requireAuth: vi.fn() }));
vi.mock('@/services/contentShare', () => ({ syncContentShareMenu: vi.fn() }));
enableAutoUnmount(afterEach);
let owner;

vi.mock('@/services/mail', () => ({
  getMailDetails: vi.fn(),
}));

vi.mock('@/services/navigation', () => ({
  ROUTES: { home: '/', mails: '/pages/mails/index', mailDetail: '/pages/mails/details' },
  goBack: vi.fn(),
  goMailSend: vi.fn(),
  openPage: vi.fn(),
}));

const { default: MailDetailsPage } = await import('@/pages/mails/details.vue');
const { goMailSend, openPage } = await import('@/services/navigation');

function mailResponse(id) {
  return {
    id,
    from: { id: 2, nickname: '同乡小李', avatar: '' },
    to: { id: 1, nickname: '演示用户', avatar: '' },
    time: '2026-08-31 10:00:00',
    title: '你的词条获补证',
    content: '同乡小李补充了词条证据',
    unread: true,
    public: true,
    target: { type: 'entry', id: 1, url: '/pages/entries/details?id=1' },
  };
}

function mountPage(options) {
  const wrapper = mount(MailDetailsPage, {
    global: {
      stubs: {
        PageShell: { template: '<div><slot /></div>' },
        BaseLoading: true,
        BaseButton: {
          props: ['text'],
          template: '<button @click="$emit(\'click\')">{{ text }}</button>',
        },
        EmptyState: {
          props: ['title', 'description', 'actionText'],
          template: '<div class="empty-state"><span>{{ title }}</span><span>{{ description }}</span><button @click="$emit(\'action\')">{{ actionText }}</button></div>',
        },
      },
    },
  });
  wrapper.vm.$options.onLoad.call(wrapper.vm, options);
  MailDetailsPage.onShow.call(wrapper.vm);
  return wrapper;
}

describe('mail details page', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    owner = '1';
    globalThis.uni = { getStorageSync: (key) => (key === 'id' ? owner : 'opaque-test-token') };
    hydrateAppSessionFromStorage();
  });

  it('retries with the original route id after the first request fails', async () => {
    getMailDetails.mockRejectedValueOnce(new Error('加载失败'));
    const wrapper = mountPage({ id: '42' });
    await flushPromises();

    expect(wrapper.find('.empty-state').exists()).toBe(true);
    expect(getMailDetails).toHaveBeenCalledWith(42);

    getMailDetails.mockResolvedValueOnce(mailResponse(42));
    await wrapper.find('.empty-state button').trigger('click');
    await flushPromises();

    expect(getMailDetails).toHaveBeenCalledTimes(2);
    expect(getMailDetails).toHaveBeenLastCalledWith(42);
  });

  it('offers the related content and a prefilled reply for a personal message', async () => {
    getMailDetails.mockResolvedValueOnce(mailResponse(12));
    const wrapper = mountPage({ id: '12' });
    await flushPromises();

    expect(wrapper.text()).toContain('这则消息关联到一个词条');
    expect(wrapper.vm.senderInitial).toBe('同');
    expect(wrapper.vm.canReply).toBe(true);

    wrapper.vm.openTarget();
    wrapper.vm.reply();

    expect(openPage).toHaveBeenCalledWith('/pages/entries/details?id=1');
    expect(goMailSend).toHaveBeenCalledWith(2, { title: '回复消息' });
  });

  it('does not show a reply action for a system message', async () => {
    const response = mailResponse(13);
    response.from.id = -1;
    response.from.nickname = '乡声集盒';
    response.target = null;
    getMailDetails.mockResolvedValueOnce(response);

    const wrapper = mountPage({ id: '13' });
    await flushPromises();

    expect(wrapper.vm.canReply).toBe(false);
    expect(wrapper.text()).not.toContain('回复这则消息');
  });
  it('identifies the recipient in sent mail and offers no self-reply', async () => {
    owner = '2';
    getMailDetails.mockResolvedValueOnce(mailResponse(22));
    const wrapper = mountPage({ id: '22' });
    await flushPromises();
    expect(wrapper.text()).toContain('发给');
    expect(wrapper.text()).toContain('演示用户');
    expect(wrapper.text()).toContain('已发送');
    expect(wrapper.vm.canReply).toBe(false);
  });

  it('clears the message on an account change and discards the pending body', async () => {
    let finish;
    getMailDetails.mockReturnValueOnce(new Promise((done) => { finish = done; }));
    const wrapper = mountPage({ id: '12' });
    owner = '3';
    hydrateAppSessionFromStorage();
    finish(mailResponse(12));
    await flushPromises();
    expect(wrapper.vm.email).toBeNull();
    expect(wrapper.text()).toContain('当前账号无法查看');
    expect(wrapper.text()).not.toContain('同乡小李');
    wrapper.vm.openTarget();
    wrapper.vm.reply();
    expect(openPage).not.toHaveBeenCalled();
    expect(goMailSend).not.toHaveBeenCalled();
    expect(getMailDetails).toHaveBeenCalledTimes(1);
    wrapper.vm.openInbox();
    expect(openPage).toHaveBeenCalledWith('/pages/mails/index', {}, { replace: true });
  });

  it('shows the same private state for inaccessible mail and nonparticipants', async () => {
    getMailDetails.mockRejectedValueOnce({ statusCode: 401 });
    const wrapper = mountPage({ id: '12' });
    await flushPromises();
    expect(wrapper.text()).toContain('当前账号无法查看');
    owner = '3';
    getMailDetails.mockResolvedValueOnce(mailResponse(12));
    const other = mountPage({ id: '12' });
    await flushPromises();
    expect(other.text()).toContain('当前账号无法查看');
    expect(other.vm.email).toBeNull();
  });

  it('switches only among loaded letters in the selected filter without prefetching', async () => {
    const letter = (id) => ({ ...mailResponse(id), target: null, title: `标题${id}` });
    startMailSequence(15, [
      letter(15),
      { ...letter(16), target: { type: 'recording', comment_id: 2 } },
      mailResponse(17),
      { ...letter(18), unread: false },
      { ...letter(19), to: { id: 3 } },
      letter(20),
    ], owner, 'inbox', 'unread');
    getMailDetails.mockResolvedValueOnce(letter(15));
    const wrapper = mountPage({ id: '15' });
    await flushPromises();
    expect(wrapper.get('[aria-label="上一封"]').attributes('disabled')).toBeDefined();
    expect(wrapper.html()).not.toContain('标题20');
    await wrapper.get('[aria-label="下一封"]').trigger('click');
    expect(openPage).toHaveBeenCalledWith(
      '/pages/mails/details',
      { id: 20 },
      { replace: true, sibling: true },
    );
    expect(getMailDetails).toHaveBeenCalledTimes(1);
    expect(getMailDetails).toHaveBeenCalledWith(15);
    getMailDetails.mockResolvedValueOnce(letter(20));
    const next = mountPage({ id: '20' });
    await flushPromises();
    expect(next.find('[aria-label="切换消息"]').exists()).toBe(false);
  });

  it('keeps the sent box separate and rejects an account change during navigation', async () => {
    owner = '2';
    hydrateAppSessionFromStorage();
    startMailSequence(22, [
      mailResponse(21), { ...mailResponse(23), from: { id: 4 } }, mailResponse(22),
    ], owner, 'sent', 'all');
    getMailDetails.mockResolvedValueOnce(mailResponse(22));
    const wrapper = mountPage({ id: '22' });
    await flushPromises();
    await wrapper.get('[aria-label="上一封"]').trigger('click');
    expect(openPage).toHaveBeenCalledWith(
      '/pages/mails/details',
      { id: 21 },
      { replace: true, sibling: true },
    );
    owner = '1';
    hydrateAppSessionFromStorage();
    const denied = mountPage({ id: '21' });
    await flushPromises();
    expect(denied.text()).toContain('当前账号无法查看');
    expect(denied.find('[aria-label="切换消息"]').exists()).toBe(false);
    expect(getMailDetails).toHaveBeenCalledTimes(1);
  });

  it('resumes the numeric detail after login and does not load it as a guest', () => {
    owner = '';
    const wrapper = mountPage({ id: '12' });
    wrapper.vm.signIn();
    expect(requireAuth).toHaveBeenCalledWith('resume_page', { section: 'mailDetail', mailId: 12 });
    expect(getMailDetails).not.toHaveBeenCalled();
  });
});
