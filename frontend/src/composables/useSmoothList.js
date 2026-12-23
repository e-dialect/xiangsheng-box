import { nextTick } from 'vue';

export default function useSmoothList() {
  let pending;
  let generation = 0;

  function request(key, fetchPage) {
    if (pending?.key === key) return pending;
    const page = { key };
    pending = page;
    page.response = Promise.resolve().then(() => (
      pending === page ? fetchPage() : undefined
    )).catch((error) => {
      if (pending === page) pending = null;
      throw error;
    });
    return page;
  }

  return {
    invalidate() {
      generation += 1;
      pending = null;
    },
    async prefetch(key, fetchPage, isCurrent = () => true) {
      const scope = generation;
      await nextTick();
      if (scope !== generation || !isCurrent()) return;
      // The next deliberate load can retry the same page if prefetch fails.
      await request(key, fetchPage).response.catch(() => {});
    },
    async take(key, fetchPage) {
      const scope = generation;
      const page = request(key, fetchPage);
      try {
        const response = await page.response;
        return scope === generation ? response : undefined;
      } catch (error) {
        if (scope === generation) throw error;
        return undefined;
      } finally {
        if (pending === page) pending = null;
      }
    },
  };
}
