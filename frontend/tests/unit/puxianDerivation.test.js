import { describe, expect, it, vi } from 'vitest';
import { derivePuxianReading } from '@/utils/puxianDerivation';

vi.mock('station-materials.json', () => import('../fixtures/stationExample'));


const city = '闽.莆仙.莆田.城里';
const estuary = '闽.莆仙.莆田.江口';
const linan = '闽.莆仙.仙游.鲤南';

describe('Puxian attested sound correspondences', () => {
  it('requires the onset and either a joint or both independent rules', () => {
    expect(derivePuxianReading('gia2', city, estuary)).toBe('gie2');
    expect(derivePuxianReading('gia2', city, '闽.莆仙.莆田.界外.忠门中北片')).toBe('gia2');
    expect(derivePuxianReading('gia2', city, '闽.莆仙.莆田.华亭')).toBe('');
    expect(derivePuxianReading('lia2', city, estuary)).toBe('');
    expect(derivePuxianReading('ng2', city, estuary)).toBe('');
    expect(derivePuxianReading('ung2', city, linan)).toBe('ng2');
  });

  it('keeps exact site boundaries and direction even for neighboring towns', () => {
    expect(derivePuxianReading('ung2', city, '闽.莆仙.仙游.城关')).toBe('');
    expect(derivePuxianReading('ung2', city, '闽.莆仙.仙游')).toBe('');
    expect(derivePuxianReading('ung2', '闽.莆仙.莆田', linan)).toBe('');
    expect(derivePuxianReading('gie2', estuary, city)).toBe('');
    expect(derivePuxianReading('gia2', city, city)).toBe('');
    expect(derivePuxianReading('gia2', city, 'constructor')).toBe('');
  });

  it('returns complete citation syllables only, even for compact plans', () => {
    expect(derivePuxianReading('gia2  gih6', city, estuary)).toBe('gie2 geh6');
    expect(derivePuxianReading('gia2gih6', city, estuary)).toBe('gie2 geh6');
    expect(derivePuxianReading('gia2 ng2', city, estuary)).toBe('');
  });

  it.each([
    '', null, 1, '行', 'gia', 'giaⁿ2', 'gia13', 'kia13', 'gia6', 'gih3', 'gia2 □',
    'gia 2', 'gconstructor4', 'gia2/gih6',
  ])('does not guess from invalid or unsupported forms %s', (plan) => {
    expect(derivePuxianReading(plan, city, estuary)).toBe('');
  });
});
