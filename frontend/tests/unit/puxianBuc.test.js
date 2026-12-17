import { describe, expect, it, vi } from 'vitest';
import { toPuxianBuc } from '@/utils/puxianBuc';

vi.mock('station-materials.json', () => import('../fixtures/stationExample'));


describe('Puxian citation spelling in BUC', () => {
  it('marks the correct vowel, including nasal and checked finals, and returns NFC', () => {
    expect(toPuxianBuc('bi1 bi2 bi3 bi4 bi5 bah6 bah7')).toBe('bi bí bî bi̍ bī bah ba̍h');
    expect(toPuxianBuc('  DY3   Ho3 GUA3 ')).toBe('dṳ̂ heô guâ');
    expect(toPuxianBuc('zing1 cing1 ng1 ng2')).toBe('cing ching ng ńɡ');
    expect(toPuxianBuc('gyoⁿ3 buaⁿ4 meih7')).toBe('giô̤ⁿ bua̍ⁿ ma̤̍h'.normalize('NFC'));
    expect(toPuxianBuc('o1 ou1')).toBe('o o');
  });

  it.each([
    '', null, 1, '甲禾', 'gua', 'gua33', 'gua3bi3', 'gua3 bi8', 'gua3 □',
    'gua3 goih6', 'ga2 na2', 'dŷ3', 'dyⁿ3', 'bi6', 'bah3', 'bi1/bi2', 'buan4',
  ])('rejects the whole reading on invalid or unattested input %s', (input) => {
    expect(toPuxianBuc(input)).toBe('');
  });

  it('never licenses an unlisted initial or tone just because its final is known', () => {
    expect(toPuxianBuc('di1')).toBe('');
    expect(toPuxianBuc('gua2')).toBe('');
    expect(toPuxianBuc('bi1 di1')).toBe('');
  });
});
