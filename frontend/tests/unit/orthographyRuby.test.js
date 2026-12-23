import { expect, it } from 'vitest';
import { rubyColumns } from '@/utils/rubyTone';

it('distinguishes explicit aligned marks and verified forms from legacy loan metadata', () => {
  const reading = { status: 'reviewed', syllables: [{ char: '刣', stratum: 'loan' }] };
  const single = { writing: '刣', spelling: 'tai2', reading };
  expect(rubyColumns(single)[0].seal).toBe('');
  expect(rubyColumns({ ...single, semanticLoan: true })[0].seal).toBe('训读');
  const pair = { ...single, writing: '甲乙', spelling: 'ka2 i3' };
  expect(rubyColumns({ ...pair, marks: ['训读', ''] }).map((col) => col.seal)).toEqual(['训读', '']);
  expect(rubyColumns({ ...pair, semanticLoan: true }).map((col) => col.seal)).toEqual(['', '']);
});
