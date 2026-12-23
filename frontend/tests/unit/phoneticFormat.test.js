import { expect, it } from 'vitest';
import { formatIpa, formatSpelling } from '@/utils/phoneticFormat';

it('separates complete tonal groups without guessing unmarked boundaries', () => {
  expect(formatSpelling('tsiu2ling3')).toBe('tsiu2 ling3');
  expect(formatSpelling('tsiu2-ling3 ka2ni3')).toBe('tsiu2-ling3 ka2 ni3');
  expect(formatSpelling('tsiu2ling')).toBe('tsiu2ling');
  expect(formatSpelling('niang')).toBe('niang');
  expect(formatIpa(' [tsiu21liŋ５３３] ')).toBe('/tsiu²¹ liŋ⁵³³/');
  expect(formatIpa('/pa˥sɿ˥/')).toBe('/pa˥ sɿ˥/');
  expect(formatIpa('/tsiu²¹ liŋ⁵³³/')).toBe('/tsiu²¹ liŋ⁵³³/');
  expect(formatIpa('')).toBe('');
});
