import { describe, expect, it, vi } from 'vitest';
import request from '@/utils/request';
import { openPage } from '@/services/navigation';
import { CONCEPT_ROUTE, getConceptByCode, openConcept } from '@/services/lexicon';

vi.mock('@/utils/request', () => ({ default: { get: vi.fn() } }));
vi.mock('@/services/navigation', () => ({ openPage: vi.fn() }));

describe('permanent concept address', () => {
  it('uses the stable code even if the database ID changes', () => {
    openConcept(71, 'hh-loofah');
    openConcept(85, 'hh-loofah');
    expect(openPage).toHaveBeenNthCalledWith(1, CONCEPT_ROUTE, { code: 'hh-loofah' });
    expect(openPage).toHaveBeenNthCalledWith(2, CONCEPT_ROUTE, { code: 'hh-loofah' });
    getConceptByCode('hh-loofah');
    expect(request.get).toHaveBeenCalledWith('/lexicon/concepts/by-code/hh-loofah/', {}, true, { loading: false });
  });

  it('keeps older numeric links usable', () => {
    openConcept(71);
    expect(openPage).toHaveBeenLastCalledWith(CONCEPT_ROUTE, { id: 71 });
    openConcept(72, 'wrong/route');
    expect(openPage).toHaveBeenLastCalledWith(CONCEPT_ROUTE, { id: 72 });
  });
});
