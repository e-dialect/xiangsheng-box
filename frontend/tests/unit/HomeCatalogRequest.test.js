import { expect, it, vi } from 'vitest';
import { listAllDialects } from '@/services/guantou';
import { registerDialectCatalog } from '@/utils/dialectTree';
import request from '@/utils/request';

vi.mock('@/utils/request', () => ({ default: { get: vi.fn() } }));
vi.mock('@/utils/dialectTree', () => ({ registerDialectCatalog: vi.fn((rows) => rows) }));

it('stops pagination and global directory registration if the home session changes', async () => {
  let finish;
  let current = true;
  request.get.mockImplementationOnce(() => new Promise((resolve) => { finish = resolve; }));
  const pending = listAllDialects(() => current);
  current = false;
  finish({ results: [{ id: 17, qualified_code: '甲.点' }], next: '?page=2' });
  await expect(pending).resolves.toEqual([]);
  expect(request.get).toHaveBeenCalledTimes(1);
  expect(registerDialectCatalog).not.toHaveBeenCalled();
});

it('keeps background catalogue errors local to the picker on every page', async () => {
  request.get.mockReset()
    .mockResolvedValueOnce({ results: [], next: '?page=2' })
    .mockRejectedValueOnce(new Error('offline'));
  await expect(listAllDialects(() => true, { silent: true })).rejects.toThrow('offline');
  expect(request.get).toHaveBeenCalledTimes(2);
  request.get.mock.calls.forEach(([, , , options]) => {
    expect(options).toEqual({ loading: false, silent: true });
  });
  request.get.mockResolvedValueOnce({ results: [] });
  await listAllDialects();
  expect(request.get.mock.calls[2][3]).toEqual({ loading: false });
});
