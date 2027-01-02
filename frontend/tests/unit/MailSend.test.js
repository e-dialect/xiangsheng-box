import { mount } from '@vue/test-utils';
import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';

const mocks = vi.hoisted(() => ({
  getUserInfo: vi.fn(),
  searchUsers: vi.fn(),
}));

vi.mock('@/services/mail', () => ({
  postMail: vi.fn(),
}));
vi.mock('@/services/user', () => ({
  getUserInfo: mocks.getUserInfo,
  searchUsers: mocks.searchUsers,
}));

const { default: MailSendPage } = await import('@/pages/mails/send.vue');
const { keepCancelledEditor } = await import('@/services/authGuard');

const recipient = {
  id: 9,
  username: 'lin-local',
  nickname: '阿林',
  avatar: '',
  primary_dialect: { id: 3, name: '莆仙话' },
};

function mountPage() {
  return mount(MailSendPage, {
    global: {
      stubs: {
        PageShell: { template: '<main><slot /></main>' },
        SectionBlock: {
          props: ['title'],
          template: '<section><h2>{{ title }}</h2><slot /></section>',
        },
        BaseForm: {
          name: 'BaseForm',
          props: ['data', 'rules'],
          template: '<div><slot /></div>',
          methods: { validate() { return Promise.resolve(true); } },
        },
        BaseField: true,
        BaseButton: true,
        BaseLoading: true,
        TCell: true,
        TSearch: true,
      },
    },
  });
}

describe('mail send recipient', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    const storage = new Map([['token', 'test-session'], ['id', 7]]);
    global.uni = {
      getStorageSync: (key) => storage.get(key),
      setStorageSync: (key, value) => storage.set(key, value),
      removeStorageSync: (key) => storage.delete(key),
    };
    mocks.getUserInfo.mockResolvedValue({ user: recipient });
    mocks.searchUsers.mockResolvedValue([recipient]);
  });

  it('opens a blank message without consuming a private draft addressed to another user', async () => {
    keepCancelledEditor({
      ownerId: '7', action: 'dm', createdAt: Date.now(),
      context: {
        page: 'mail_send', editor: 'mail', userId: '9', title: '私信', content: '写给阿林',
      },
    });
    const empty = mountPage();
    await MailSendPage.onLoad.call(empty.vm, {});
    expect(empty.vm.Notification).toEqual({ recipients: [''], title: '', content: '' });
    const addressed = mountPage();
    await MailSendPage.onLoad.call(addressed.vm, { id: '9' });
    expect(addressed.vm.Notification).toEqual({ recipients: ['9'], title: '私信', content: '写给阿林' });
  });

  it('opens an editable administrator draft for a public object without sending it', () => {
    const wrapper = mountPage();
    MailSendPage.onLoad.call(wrapper.vm, {
      id: '-1', object_type: 'entry', object_id: '64', content: 'untrusted', title: 'untrusted',
    });
    expect(wrapper.vm.recipientId).toBe('-1');
    expect(wrapper.vm.Notification.title).toBe('词条链接反馈');
    expect(wrapper.vm.Notification.content).toContain('对象：词条 64');
    expect(wrapper.vm.Notification.content).toContain(window.location.hostname);
    expect(wrapper.vm.Notification.content).not.toContain('untrusted');
  });

  it('does not leak route title parameters into the page shell', () => {
    expect(MailSendPage.inheritAttrs).toBe(false);
  });

  it('lets a contributor describe a missing regional kinship term to an editor', () => {
    const wrapper = mountPage();
    MailSendPage.onLoad.call(wrapper.vm, {
      id: '-1', object_type: 'kinship', object_id: '闽.莆仙',
    });
    expect(wrapper.vm.recipientId).toBe('-1');
    expect(wrapper.vm.Notification.title).toBe('补充当地亲戚称谓');
    expect(wrapper.vm.Notification.content).toContain('方言：闽.莆仙');
    expect(wrapper.vm.Notification.content).toContain('适用地区和资料来源');
  });

  it('resolves a route recipient into a recognizable identity', async () => {
    const wrapper = mountPage();
    await wrapper.vm.applyRecipient(9);
    await wrapper.vm.$nextTick();

    expect(mocks.searchUsers).toHaveBeenCalledWith('9', 8);
    expect(mocks.getUserInfo).not.toHaveBeenCalled();
    expect(wrapper.vm.Notification.recipients).toEqual(['9']);
    expect(wrapper.vm.recipientLocked).toBe(true);
    expect(wrapper.vm.recipientLabel).toBe('阿林');
    expect(wrapper.vm.recipientHint).toBe('@lin-local · 用户 #9 · 莆仙话');
    expect(wrapper.text()).toContain('阿林');
  });

  it('ignores a malformed route recipient instead of exposing it as an editable ID', () => {
    const wrapper = mountPage();

    wrapper.vm.applyRecipient('not-an-id');

    expect(wrapper.vm.recipientLocked).toBe(false);
    expect(wrapper.vm.Notification.recipients).toEqual(['']);
    expect(mocks.getUserInfo).not.toHaveBeenCalled();
  });

  it.each(['self', 'inactive', 'administrator'])('rejects an ineligible %s deep link', async () => {
    mocks.searchUsers.mockResolvedValue([]);
    const wrapper = mountPage();
    await wrapper.vm.applyRecipient(9);
    expect(wrapper.vm.recipientLocked).toBe(false);
    expect(wrapper.vm.Notification.recipients).toEqual(['']);
    expect(wrapper.vm.recipientError).toContain('请重新搜索');
    expect(mocks.getUserInfo).not.toHaveBeenCalled();
  });

  it('does not substitute a numeric nickname match for the linked user', async () => {
    mocks.searchUsers.mockResolvedValue([{ ...recipient, id: 10, nickname: '9' }]);
    const wrapper = mountPage();
    await wrapper.vm.applyRecipient(9);
    expect(wrapper.vm.recipientLocked).toBe(false);
  });

  it('searches by public identity and selects a result', async () => {
    const wrapper = mountPage();
    wrapper.vm.recipientQuery = '阿林';

    await wrapper.vm.searchRecipients();

    expect(mocks.searchUsers).toHaveBeenCalledWith('阿林', 8);
    expect(wrapper.vm.recipientResults).toEqual([recipient]);
    expect(wrapper.vm.recipientSearchStatus).toBe('results');

    wrapper.vm.selectRecipient(recipient);
    expect(wrapper.vm.Notification.recipients).toEqual(['9']);
    expect(wrapper.vm.recipientLocked).toBe(true);
  });

  it('keeps fresh results when TDesign flushes the matching input change later', async () => {
    const wrapper = mountPage();

    const search = wrapper.vm.searchRecipients({ value: '阿林' });
    wrapper.vm.handleRecipientQueryChange({ value: '阿林' });
    await search;

    expect(wrapper.vm.recipientResults).toEqual([recipient]);
    expect(wrapper.vm.recipientSearchStatus).toBe('results');
  });

  it('selects the administrator without asking for the -1 transport value', () => {
    const wrapper = mountPage();

    wrapper.vm.selectAdministrator();

    expect(wrapper.vm.Notification.recipients).toEqual(['-1']);
    expect(wrapper.vm.payload().recipients).toEqual(['-1']);
    expect(wrapper.vm.recipientLabel).toBe('平台管理员');
    expect(wrapper.vm.recipientHint).toContain('服务咨询');
  });
});

describe('kinship evidence in administrator mail', () => {
  const params = { id: '-1', object_type: 'kinship', object_id: 'demo.area.east' };
  const material = { version: 'v2', reference_dialect: '区域示例' };
  const role = {
    id: 'wife-younger-sister', label: '妻妹',
    terms: [{ status: 'bound', sense_id: 42 }, { status: 'rolePending', text: '占位' }],
  };
  beforeEach(() => {
    const storage = new Map([['token', 'test-session'], ['id', 7]]);
    global.uni = {
      getStorageSync: (key) => storage.get(key),
      setStorageSync: (key, value) => storage.set(key, value),
      removeStorageSync: (key) => storage.delete(key),
    };
  });

  it('keeps an editable result off the URL, once, including when a sense exists', async () => {
    const { kinshipEditor, kinshipMailRoute } = await import('@/services/contentFeedback');
    const editor = kinshipEditor(params, material, role, '妻子 → 妹妹');
    const route = kinshipMailRoute(params, editor);
    expect(Object.keys(route).sort()).toEqual(['id', 'object_id', 'object_type', 'ticket']);
    const page = mountPage();
    await MailSendPage.onLoad.call(page.vm, route);
    const { content } = page.vm.Notification;
    ['demo.area.east', '参考自：区域示例', '妻子 → 妹妹', role.id, 'v2', '42', '页码'].forEach(
      (line) => expect(content).toContain(line),
    );
    expect(content).not.toContain('占位');
    expect(page.vm.payload().recipients).toEqual(['-1']);
    expect(page.vm.payload().kinship_dialect).toBe(params.object_id);
    const next = mountPage();
    await MailSendPage.onLoad.call(next.vm, route);
    expect(next.vm.Notification.content).not.toContain(role.id);
  });

  it('ignores a different account, dialect and an unresolved role', async () => {
    const { kinshipEditor, kinshipMailRoute, takeKinshipDraft } = await import('@/services/contentFeedback');
    expect(kinshipEditor(params, material, null, '妻子')).toEqual(params);
    const editor = kinshipEditor(params, material, role, '妻子 → 妹妹');
    const first = kinshipMailRoute(params, editor);
    expect(takeKinshipDraft({ ...first, object_id: 'demo.area.west' })).toBeNull();
    expect(takeKinshipDraft({ ...first, object_type: 'entry' })).toBeNull();
    expect(takeKinshipDraft({ ...first, id: '9' })).toBeNull();
    expect(takeKinshipDraft(first)?.content).toBe(editor.content);
    expect(takeKinshipDraft(first)).toBeNull();
    const second = kinshipMailRoute(params, editor);
    uni.setStorageSync('id', 8);
    expect(takeKinshipDraft(second)).toBeNull();
    uni.setStorageSync('id', 7);
    expect(takeKinshipDraft(second)).toBeNull();
  });

  it('clears an expired draft even if the clock moves back', async () => {
    const { kinshipEditor, kinshipMailRoute, takeKinshipDraft } = await import('@/services/contentFeedback');
    const now = vi.spyOn(Date, 'now').mockReturnValue(1000);
    try {
      const editor = kinshipEditor(params, material, role, '妻子 → 妹妹');
      const route = kinshipMailRoute(params, editor);
      now.mockReturnValue(61000);
      expect(takeKinshipDraft(route)).toBeNull();
      now.mockReturnValue(2000);
      expect(takeKinshipDraft(route)).toBeNull();
    } finally {
      now.mockRestore();
    }
  });
});
