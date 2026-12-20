import { mount } from '@vue/test-utils';
import {
  afterEach, beforeEach, expect, it, vi,
} from 'vitest';
import { ref } from 'vue';
import { requireAuth, takeResumedEditor } from '@/services/authGuard';
import { stationActionEnabled } from '@/services/capabilities';
import { request } from '@/utils/httpClient';
import RegisterSuggestion from '@/pages/concepts/components/RegisterSuggestion.vue';

const account = ref(7);
vi.mock('@/services/session', () => ({ readAppSession: () => ({ id: account.value }) }));
vi.mock('@/utils/httpClient', () => ({ request: vi.fn() }));
vi.mock('@/services/authGuard', () => ({ requireAuth: vi.fn(), takeResumedEditor: vi.fn() }));
vi.mock('@/services/capabilities', () => ({
  observeStationActions: vi.fn(),
  stationActionEnabled: vi.fn(),
  refreshStationActionOnDenial: vi.fn(),
}));

const group = (id, props = {}) => ({
  writing: '开学',
  entryId: 25,
  dialect: { id: 3, name: '城里' },
  variant: {
    id,
    status: 'reviewed',
    ipa: 'kʰai haʔ',
    register_annotation: {
      writing: '开学',
      units: [{ character: '开', stratum: 'literary' }, { character: '学', stratum: null }],
    },
    ...props,
  },
});
let card;
const show = (target, drafts = null) => {
  card = mount(RegisterSuggestion, {
    props: { group: target, drafts },
    global: {
      stubs: {
        BaseButton: { props: ['text'], emits: ['click'], template: '<button @click="$emit(\'click\')">{{ text }}</button>' },
        BaseField: true,
      },
    },
  });
};
beforeEach(() => {
  account.value = 7;
  vi.clearAllMocks();
  requireAuth.mockReturnValue(true);
  takeResumedEditor.mockReturnValue(null);
  stationActionEnabled.mockReturnValue(true);
});
afterEach(() => card.unmount());

it('keeps published units read-only and sends the other position once', async () => {
  show(group(10));
  await card.get('button').trigger('click');
  const units = card.findAll('.register__unit');
  expect(units[0].text()).toContain('文');
  expect(units[0].find('[role=button]').exists()).toBe(false);
  await card.vm.send();
  expect(request).not.toHaveBeenCalled();
  await units[1].get('[title=白读]').trigger('keydown', { key: 'Enter' });
  await card.setData({ reason: '  当地用法  ' });
  request.mockResolvedValue({ id: 8, status: 'pending' });
  await Promise.all([card.vm.send(), card.vm.send()]);
  expect(request).toHaveBeenCalledOnce();
  expect(request).toHaveBeenCalledWith('POST', '/pronunciation-variants/10/register-suggestions/', {
    writing: '开学', units: [{ character: '开', stratum: null }, { character: '学', stratum: 'colloquial' }], reason: '当地用法',
  }, expect.any(Object));
  expect(card.text()).toContain('待审核');
  expect(card.props('group').variant.register_annotation.units[1].stratum).toBeNull();
});

it('restores a guest suggestion on login and waits for explicit submission', async () => {
  account.value = '';
  requireAuth.mockReturnValue(false);
  show(group(11));
  await card.get('button').trigger('click');
  await card.get('.register__choice[title=文读]').trigger('click');
  await card.setData({ reason: '例子' });
  await card.vm.send();
  const [action, context] = requireAuth.mock.calls[0];
  expect(action).toBe('resume_page');
  expect(context).toMatchObject({ section: 'register', reading: 11, entryId: 25 });
  takeResumedEditor.mockReturnValueOnce(context);
  account.value = 9;
  await card.vm.$nextTick();
  expect(card.vm.reason).toBe('例子');
  expect(card.vm.units[1].stratum).toBe('literary');
  expect(request).not.toHaveBeenCalled();
  account.value = 10;
  await card.vm.$nextTick();
  expect(card.vm.reason).toBe('');
  expect(card.vm.open).toBe(false);
});

it('accepts one character only when both the entry and its actual accent allow corrections', async () => {
  const single = { ...group(30), writing: '行', entryDialectId: 5 };
  stationActionEnabled.mockImplementation((action, id) => id !== 5);
  show(single);
  expect(card.find('button').exists()).toBe(false);
  stationActionEnabled.mockReturnValue(true);
  await card.setProps({ group: { ...single, entryDialectId: 7 } });
  await card.get('button').trigger('click');
  await card.get('.register__choice[title=白读]').trigger('click');
  expect(card.vm.units).toEqual([{ character: '行', stratum: 'colloquial' }]);
  expect(card.vm.valid).toBe(true);
});

it('rejects inferred, unreviewed or closed targets, and clears choices on reading changes', async () => {
  show(group(12));
  await card.get('button').trigger('click');
  await card.get('.register__choice[title=文读]').trigger('click');
  await card.setData({ reason: '文'.repeat(401) });
  expect(card.vm.valid).toBe(false);
  await card.setProps({ group: group(13) });
  expect(card.vm.picks).toEqual([]);
  expect(card.vm.open).toBe(false);
  await card.setProps({ group: group(13, { status: 'draft' }) });
  expect(card.find('button').exists()).toBe(false);
  await card.setProps({ group: group(13, { inferred: true }) });
  expect(card.find('button').exists()).toBe(false);
  await card.setProps({ group: group(13, { plan_note: '推导音' }) });
  expect(card.find('button').exists()).toBe(false);
  stationActionEnabled.mockReturnValue(false);
  await card.setProps({ group: group(14) });
  expect(card.find('button').exists()).toBe(false);
});

it('restores private edits when returning to the same reading tab', async () => {
  const drafts = new Map();
  show(group(40), drafts);
  await card.get('button').trigger('click');
  await card.get('.register__choice[title=白读]').trigger('click');
  await card.setData({ reason: '这条草稿' });
  card.unmount();
  show(group(41), drafts);
  expect(card.vm.open).toBe(false);
  expect(card.vm.reason).toBe('');
  card.unmount();
  show(group(40), drafts);
  expect(card.vm.open).toBe(true);
  expect(card.vm.reason).toBe('这条草稿');
  expect(card.vm.units[1].stratum).toBe('colloquial');
  expect(request).not.toHaveBeenCalled();
});
