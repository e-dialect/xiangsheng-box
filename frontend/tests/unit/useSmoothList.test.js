import { flushPromises } from '@vue/test-utils';
import useSmoothList from '@/composables/useSmoothList';

describe('useSmoothList', () => {
  it('waits for the render tick and joins a pending or buffered read', async () => {
    const pages = useSmoothList();
    const fetchPage = vi.fn().mockResolvedValue({ results: [2], next: true });
    const warming = pages.prefetch('page 2', fetchPage);
    expect(fetchPage).not.toHaveBeenCalled();
    await flushPromises();
    expect(fetchPage).toHaveBeenCalledOnce();
    expect(await pages.take('page 2', fetchPage)).toEqual({ results: [2], next: true });
    await warming;
    expect(fetchPage).toHaveBeenCalledOnce();
  });

  it('lets the same page retry after silent prefetch failure', async () => {
    const pages = useSmoothList();
    const fetchPage = vi.fn().mockRejectedValueOnce(new Error('offline'))
      .mockResolvedValueOnce({ results: [2] });
    await pages.prefetch(2, fetchPage);
    expect(await pages.take(2, fetchPage)).toEqual({ results: [2] });
    expect(fetchPage).toHaveBeenCalledTimes(2);
  });

  it('discards one generation without disturbing a newer request with the same key', async () => {
    const pages = useSmoothList();
    let finish;
    const late = vi.fn(() => new Promise((resolve) => { finish = resolve; }));
    const invalidated = pages.prefetch(2, late);
    pages.invalidate();
    await invalidated;
    expect(late).not.toHaveBeenCalled();

    const old = pages.take(2, late);
    await flushPromises();
    pages.invalidate();
    const fresh = vi.fn().mockResolvedValue({ results: [2] });
    await pages.prefetch(2, fresh);
    finish({ results: [1] });
    expect(await old).toBeUndefined();
    expect(await pages.take(2, fresh)).toEqual({ results: [2] });
    expect(fresh).toHaveBeenCalledOnce();
  });
});
