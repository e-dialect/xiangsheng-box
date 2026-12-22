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
