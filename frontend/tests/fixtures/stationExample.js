// Minimal, invented test pack. These are test cases for the lookup rules,
// not an authoritative survey, place catalogue or source transcription.
const city = '闽.莆仙.莆田.城里';
const sample = (initial, final, tone, pairs = {}) => ({
  initial: [initial, {}], final: [[], final], tone: [tone, {}], joint: [[], pairs],
});

export default {
  codeAliases: { '莆田.白沙': '山里.白沙', '仙游.游洋': '山里.游洋', '莆田.新县': '山里.新县' },
  accentNotes: { '闽.莆仙.山里.游洋': '默认口音', '闽.莆仙.山里.新县': '常见口音' },
  puxianZones: {
    names: {
      I: '洋面', II: '山海', III: '仙溪', IV: '北山', V: '下路',
      'I-1': '城里', 'I-1a': '荔城', 'I-1b': '涵西',
      'I-2': '江口', 'I-2a': '蒜溪', 'I-2b': '涵东',
      'III-1': '城关', 'III-1a': '鲤城',
      'IV-1': '广业', 'IV-1a': '新县',
      'V-1': '枫亭', 'V-1a': '东海', 'V-1b': '枫亭',
    },
    points: {
      '莆田.城里': 'I-1a', '莆田.西天尾': 'I-1a', '莆田.涵江': 'I-1b', '莆田.江口': 'I-2a',
      '仙游.城关': 'III-1a', '山里.白沙': 'IV-1a',
      '莆田.界外.东海东片': 'I-2b', '莆田.界外.东海西片': 'V-1a', '仙游.枫亭': 'V-1b',
    },
  },
  puxianRules: {
    source: city,
    targets: {
      '闽.莆仙.莆田.江口': sample(['g', 'd'], { ia: 'ie', ih: 'eh', ua: 'uo' }, ['2', '3', '6']),
      '闽.莆仙.莆田.界外.忠门中北片': sample(['g'], {}, [], { ia2: 'ia2' }),
      '闽.莆仙.仙游.鲤南': sample([''], {}, [], { ung2: 'ng2' }),
    },
  },
  bucToneMasks: {
    i: '0v0000000000000',
    ah: '030000000000000',
    y: '000040000000000',
    o: '100000000000004',
    ua: '000000000004000',
    ing: '000000001100000',
    ng: '300000000000000',
    'yoⁿ': '000000000004000',
    'uaⁿ': '080000000000000',
    eih: '000200000000000',
    ou: '100000000000000',
  },
};
