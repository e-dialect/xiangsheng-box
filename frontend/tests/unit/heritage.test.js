import { describe, expect, it } from 'vitest';
import { guestReturnDestination, resolveAuthDestination } from '@/services/authJourney';
import { orderKey } from '@/services/heritage';
import { ROUTES } from '@/services/navigation';

describe('Puxian account tasks', () => {
  const task = (section, entryId) => ({
    action: 'resume_page', context: { section, entryId }, trail: [{ path: ROUTES.articles }],
  });

  it('restores the requested editor on success and leaves cancellation on a public page', () => {
    expect(resolveAuthDestination(task('correct', 45)).url).toBe(`${ROUTES.record}?tab=correct&entry_id=45`);
    expect(resolveAuthDestination(task('write', 45)).url).toBe(`${ROUTES.record}?tab=write`);
    expect(resolveAuthDestination(task('rewards')).url).toBe(ROUTES.rewards);
    expect(resolveAuthDestination(task('correct', 'bad')).url).toBe(`${ROUTES.record}?tab=correct`);
    expect(guestReturnDestination({
      ...task('heritageMine'), trail: [{ path: ROUTES.records, params: { tab: 'private' } }],
    }).url).toBe(ROUTES.mine);
    expect(guestReturnDestination(task('write')).url).toBe(ROUTES.articles);
    expect(guestReturnDestination({ ...task('rewards'), trail: [{ path: ROUTES.rewards }] }).url).toBe(ROUTES.mine);
  });

  it('creates a different deduplication key for each new redemption', () => {
    const key = orderKey();
    expect(key).toMatch(/^[a-f0-9]{8}-[a-f0-9]{4}-4[a-f0-9]{3}-[89ab][a-f0-9]{3}-[a-f0-9]{12}$/);
    expect(orderKey()).not.toBe(key);
  });
});
