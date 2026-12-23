import {
  createDialectFilterTree,
  matchesDialect,
  rollUpHomophonousSubtrees,
} from '@/utils/dialectTreeAggregation';

const dialect = (qualified_code, name, path_names, extra) => ({
  qualified_code, name, path_names, ...extra,
});

const choiceCodes = (tree, prefix) => tree.view(prefix).choices.map(({ code }) => code);

describe('dialect filter tree', () => {
  it('uses dot boundaries and keeps unclassified data available under 全部', () => {
    expect(matchesDialect(dialect('a.b'), 'a.b')).toBe(true);
    expect(matchesDialect(dialect('a.b.x'), 'a.b')).toBe(true);
    expect(matchesDialect('a.ba.x', 'a.b')).toBe(false);
    expect(matchesDialect('a.b.x', 'a.b.')).toBe(false);
    expect(matchesDialect({ name: 'b' }, 'a.b')).toBe(false);
    expect(matchesDialect(null, '')).toBe(true);
  });

  it('skips unary levels and recovers labels from a sparse server path', () => {
    const tree = createDialectFilterTree([
      dialect('a.b.c.d.e', '甲镇', ['一', '二', '三', '甲组', '甲镇']),
      dialect('a.b.c.f.g', '乙镇', ['一', '二', '三', '乙组', '乙镇']),
    ], [dialect('a.b.c.h', '无数据')]);

    expect(choiceCodes(tree)).toEqual(['a.b.c.d.e', 'a.b.c.f.g']);
    expect(tree.view('a.b.c.d.e').breadcrumbs.map(({ name }) => name)).toEqual(
      ['全部', '一', '二', '三', '甲组', '甲镇'],
    );
    expect(choiceCodes(tree, 'a.b.c.d.e')).toEqual(['a.b.c.f.g']);
  });

  it('shows entries at a data-bearing parent as well as its descendants', () => {
    const tree = createDialectFilterTree([
      dialect('a.b', '父地'),
      dialect('a.b.c', '子地'),
      dialect('aa.b.c', '邻地'),
    ]);
    expect(choiceCodes(tree)).toEqual(['a.b', 'a.b.c', 'aa.b.c']);
    expect(choiceCodes(tree, 'a.b')).toEqual(['a.b.c']);
    expect(matchesDialect('a.b', 'a.b')).toBe(true);
    expect(matchesDialect('a.b', 'a.b.c')).toBe(false);
  });

  it('flattens at seven places and branches at eight, with catalog order', () => {
    const treeFor = (count) => createDialectFilterTree(
      Array.from({ length: count }, (_, index) => dialect(
        `a.deep.${index < 4 ? 'x' : 'y'}.more.p${index}`,
      )),
      [
        dialect('a.deep.x', '第一支', null, { sort_order: 2 }),
        dialect('a.deep.y', '第二支', null, { sort_order: 1 }),
      ],
    );
    expect(choiceCodes(treeFor(7))).toHaveLength(7);
    expect(choiceCodes(treeFor(8))).toEqual(['a.deep.y', 'a.deep.x']);
    expect(choiceCodes(treeFor(8), 'a.deep.x')).toEqual([
      'a.deep.x.more.p0', 'a.deep.x.more.p1', 'a.deep.x.more.p2', 'a.deep.x.more.p3',
    ]);
  });

  it('preserves a branch with its own data when its child chips exceed the limit', () => {
    const tree = createDialectFilterTree([
      dialect('a.b', '广义地点'),
      ...Array.from({ length: 8 }, (_, index) => dialect(`a.b.c.p${index}`)),
    ]);
    expect(choiceCodes(tree)).toEqual(['a.b', 'a.b.c']);
    expect(choiceCodes(tree, 'a.b')).toEqual(['a.b.c']);
  });

  it('gives equally named places recognizable paths and keeps stale selections clearable', () => {
    const tree = createDialectFilterTree([
      dialect('x.p', '同名', ['甲', '同名']),
      dialect('y.p', '同名', ['乙', '同名']),
    ], [dialect('x.old', '旧地')]);
    expect(tree.view().choices.map(({ name }) => name)).toEqual(['甲 · 同名', '乙 · 同名']);
    expect(tree.view('x.old')).toEqual({
      breadcrumbs: [
        { code: '', name: '全部' },
        { code: 'x', name: '甲' },
        { code: 'x.old', name: '旧地' },
      ],
      choices: [],
    });
  });
});

describe('verified same-reading branch groups', () => {
  const row = (id, code, ipa = 'tã⁵', evidence = {}) => ({
    id,
    dialect: dialect(code),
    pronunciation: { spelling: '甲', ipa, scope: '录音词条甲', verified: true, ...evidence },
  });
  const options = {
    getDialect: (item) => item.dialect,
    getPronunciation: (item) => item.pronunciation,
    complete: true,
  };

  it('folds uniform siblings bottom up, preserves different readings and expandable rows', () => {
    const rows = [
      row(1, 'branch.x.p'),
      row(2, 'branch.x.q', 'ta\u0303⁵'),
      row(3, 'branch.y.p', '/tã⁵/'),
      row(4, 'branch.y.q'),
      row(5, 'branch.z.p', 'tã³'),
      row(6, 'neighbor.x.p'),
    ];
    const groups = rollUpHomophonousSubtrees(rows, { ...options, catalog: [dialect('branch', '片区')] });

    expect(groups).toHaveLength(3);
    expect(groups[0]).toMatchObject({
      kind: 'homophones',
      name: '片区',
      qualified_code: 'branch',
      spelling: '甲',
      ipa: 'tã⁵',
      members: rows.slice(0, 4),
      places: ['branch.x.p', 'branch.x.q', 'branch.y.p', 'branch.y.q']
        .map((qualified_code) => ({ qualified_code })),
    });
    expect(groups.slice(1).map(({ members }) => members)).toEqual([[rows[4]], [rows[5]]]);
  });

  it.each([
    ['distinct tone marks', { ipa: 'tã¹' }],
    ['distinct writing', { spelling: '乙' }],
    ['distinct comparison scope', { scope: '不同口径' }],
    ['disputed reading', { disputed: true }],
    ['unverified reading', { verified: false }],
    ['missing pronunciation', { ipa: '' }],
    ['missing comparison scope', { scope: '' }],
  ])('separates %s', (_, evidence) => {
    const rows = [row(1, 'branch.x'), row(2, 'branch.y', 'tã⁵', evidence)];
    expect(rollUpHomophonousSubtrees(rows, options).map(({ kind }) => kind)).toEqual(['row', 'row']);
  });

  it('keeps partially homogeneous and directly tagged parent rows correctly separated', () => {
    const rows = [
      row(1, 'branch'),
      row(2, 'branch.x.p'),
      row(3, 'branch.x.q'),
      row(4, 'branch.x', 'to¹'),
      row(5, 'branch.y'),
      row(6, 'branch.z'),
      row(7, null),
    ];
    const groups = rollUpHomophonousSubtrees(rows, options);
    expect(groups.map(({ kind, members }) => [kind, members.map(({ id }) => id)])).toEqual([
      ['row', [1]], ['homophones', [2, 3]], ['row', [4]], ['homophones', [5, 6]], ['row', [7]],
    ]);
    expect(groups[1].qualified_code).toBe('branch.x');
    expect(groups[3].qualified_code).toBe('branch');
  });

  it('never folds a page where the caller cannot certify completeness', () => {
    const rows = [row(1, 'branch.x'), row(2, 'branch.y')];
    expect(rollUpHomophonousSubtrees(rows, {
      getDialect: options.getDialect, getPronunciation: options.getPronunciation,
    })).toEqual(rows.map((item) => ({ kind: 'row', members: [item] })));
  });
});
