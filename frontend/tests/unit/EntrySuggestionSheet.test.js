import { flushPromises, mount } from '@vue/test-utils';
import { ref } from 'vue';
import {
  afterEach, beforeEach, expect, it, vi,
} from 'vitest';
import EntrySuggestionSheet from '@/components/details/EntrySuggestionSheet.vue';
import { stationActionEnabled } from '@/services/capabilities';
import { request } from '@/utils/httpClient';

const viewer = ref(7);
const point = { id: 19, name: '广州', qualified_code: 'yue.gz' };
const entry = {
  id: 56, display_writing: '食', summary: '  吃饭 ', updated_at: '2026-12-25T12:34:00.000123Z',
};
const draft = { proposed_value: '  食饭 ', explanation: ' 当地说法 ', source: ' 口述 ' };
vi.mock('@/services/session', () => ({
  readAppSession: () => ({ id: viewer.value }),
  captureSessionCheck: () => {
    const id = viewer.value;
    return () => viewer.value === id;
  },
}));
vi.mock('@/services/guantou', () => ({ listAllDialects: async () => [point] }));
vi.mock('@/utils/httpClient', () => ({ request: vi.fn() }));
vi.mock('@/services/capabilities', () => ({
  stationActionEnabled: vi.fn(),
  observeStationActions: vi.fn(),
  refreshStationActionOnDenial: vi.fn(),
}));

let sheet;
const show = async (target = entry) => {
  sheet = mount(EntrySuggestionSheet, {
    props: { entry: target },
    global: {
      stubs: {
        DialectSelector: true,
        BaseButton: {
          props: ['text', 'disabled'],
          emits: ['click'],
          template: '<button :disabled="disabled" @click="$emit(\'click\')">{{ text }}</button>',
        },
      },
    },
  });
  await flushPromises();
  if (sheet.vm.active) vi.spyOn(sheet.vm.$refs.form, 'validate').mockResolvedValue(true);
};
const button = (title) => sheet.findAll('button').find((item) => item.text() === title);
const select = async () => {
  await button('请选择方言点（必填）').trigger('click');
  const selector = sheet.getComponent({ name: 'DialectSelector' });
  selector.vm.$emit('change', { value: point.id });
  selector.vm.$emit('update:visible', false);
  await sheet.vm.$nextTick();
};
const submissions = () => request.mock.calls.filter(([method]) => method === 'POST');

beforeEach(() => {
  viewer.value = 7;
  stationActionEnabled.mockReturnValue(true);
  request.mockReset().mockResolvedValue({ results: [] });
});
afterEach(() => sheet.unmount());

it('submits the precise visible snapshot once and refreshes my receipt on a non-pxm site', async () => {
  const initial = Promise.withResolvers();
  request.mockReturnValueOnce(initial.promise)
    .mockResolvedValueOnce({ id: 84, status: 'pending' })
    .mockResolvedValueOnce({
      results: [{
        id: 84, status: 'returned', field: 'summary', proposed_value: '食饭', dialect_id: 19,
        review_reason: '请补充口述地区',
      }],
    });
  await show();
  expect(request).toHaveBeenCalledWith('GET', '/entries/56/suggestions/', {}, expect.objectContaining({ visitor: false }));
  await select();
  await sheet.setData({ form: draft });
  const submit = button('提交修订建议');
  await Promise.all([submit.trigger('click'), submit.trigger('click')]);
  await flushPromises();
  expect(stationActionEnabled).toHaveBeenCalledWith('correction', 19);
  expect(submissions()).toEqual([['POST', '/entries/56/suggestions/', {
    field: 'summary', entry_version: entry.updated_at, original_value: entry.summary,
    proposed_value: '食饭', dialect_id: 19, explanation: '当地说法', source: '口述',
  }, expect.objectContaining({ visitor: false })]]);
  initial.resolve({ results: [] });
  await flushPromises();
  expect(sheet.text()).toContain('已退回');
  expect(sheet.text()).toContain('请补充口述地区');
  expect(sheet.vm.form.source).toBe('');
});

it('requires a permitted point, valid form, changed proposal, explanation and source', async () => {
  await show();
  await sheet.setData({ form: draft });
  await sheet.vm.send();
  sheet.vm.choosePoint({ value: 12345 });
  await sheet.vm.send();
  stationActionEnabled.mockReturnValue(false);
  await select();
  await sheet.vm.send();
  expect(sheet.vm.$refs.form.validate).not.toHaveBeenCalled();
  stationActionEnabled.mockReturnValue(true);
  sheet.vm.choosePoint({ value: 12345 });
  await sheet.vm.$nextTick();
  await select();
  sheet.vm.$refs.form.validate.mockResolvedValueOnce(false);
  await sheet.vm.send();
  for (const change of [{ source: ' ' }, { explanation: ' ' }, { proposed_value: ' ' }, { proposed_value: '吃饭' }]) {
    await sheet.setData({ form: { ...draft, ...change } });
    await sheet.vm.send();
  }
  expect(sheet.vm.$refs.form.validate).toHaveBeenCalledTimes(5);
  expect(submissions()).toEqual([]);
});

it('uses display_writing and keeps the draft after a revision conflict', async () => {
  await show();
  await select();
  await button('主要写法').trigger('click');
  await sheet.setData({ form: draft });
  request.mockRejectedValueOnce({ statusCode: 409, message: '词条已更新' });
  await sheet.vm.send();
  expect(submissions()[0][2]).toMatchObject({ field: 'writing', original_value: '食' });
  expect(sheet.text()).toContain('词条已更新');
  expect(sheet.vm.form).toEqual(draft);
});

it.each([{ id: 8 }, { display_writing: '饭' }, { updated_at: '2026-12-26T00:00:00Z' }])(
  'closes instead of rebasing an old draft during validation on %o',
  async (change) => {
    await show();
    await select();
    await sheet.setData({ form: draft });
    const validation = Promise.withResolvers();
    sheet.vm.$refs.form.validate.mockReturnValueOnce(validation.promise);
    const sending = sheet.vm.send();
    await sheet.setProps({ entry: { ...entry, ...change } });
    validation.resolve(true);
    await sending;
    expect(sheet.emitted('close')).toHaveLength(1);
    expect(submissions()).toEqual([]);
  },
);

it('discards responses and hides drafts on an account change', async () => {
  const pending = Promise.withResolvers();
  request.mockReturnValueOnce(pending.promise);
  await show();
  await select();
  await sheet.setData({ form: draft });
  viewer.value = 9;
  pending.resolve({ results: [{ id: 1, proposed_value: '私人记录' }] });
  await flushPromises();
  expect(sheet.emitted('close')).toHaveLength(1);
  expect(sheet.vm.history).toEqual([]);
  expect(sheet.find('[role=dialog]').exists()).toBe(false);
});

it('does not read private receipts for a guest', async () => {
  viewer.value = '';
  await show();
  expect(request).not.toHaveBeenCalled();
  expect(sheet.emitted('close')).toHaveLength(1);
});

it('retains separate unsent drafts when moving between summary and writing', async () => {
  await show();
  await sheet.setData({ form: draft });
  await button('主要写法').trigger('click');
  expect(sheet.vm.form.source).toBe('');
  await sheet.setData({ form: { proposed_value: '食' } });
  await button('词条大意').trigger('click');
  expect(sheet.vm.form).toEqual(draft);
  await button('主要写法').trigger('click');
  expect(sheet.vm.form.proposed_value).toBe('食');
  expect(submissions()).toEqual([]);
});

it('recovers from history failure without discarding the current draft', async () => {
  request.mockRejectedValueOnce(new Error('网络错误'));
  await show();
  await sheet.setData({ form: draft });
  expect(sheet.text()).toContain('暂时无法获取回执');
  await button('重试').trigger('click');
  await flushPromises();
  expect(sheet.text()).toContain('还没有提交记录');
  expect(sheet.vm.form).toEqual(draft);
});
