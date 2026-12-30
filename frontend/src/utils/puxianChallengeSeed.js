// Original scenes. Citation spellings, segments and tone values from
// src/const/pinyin.js and backend/guantou/localtools/examples/pinyin.json
// (putian-city-reference-3). A friend's guesses are fiction, not etymology.
function scene(id, headword, spelling, ipa, title, misheard, options, explanation) {
  return {
    id,
    headword,
    spelling,
    ipa,
    scene: title,
    speaker: '莆田 · 城里口音',
    misheard,
    options,
    answer: options[0],
    explanation,
  };
}

export default [
  scene(
    'city-pig',
    '猪',
    'dy1',
    'ty533',
    '农场认动物',
    '“鱼”？小朋友指着围栏，里面也没水呀！',
    ['圈里的猪', '塘里的鱼', '门口的狗'],
    '拼音 y 要像“ü”那样圆唇，前面的 d 读不送气的 [t]。留意开头那一下。',
  ),
  scene(
    'city-pen',
    '笔',
    'bih6',
    'piʔ21',
    '婚宴签到',
    '“闭”？我刚要合上签到簿，阿伯却伸手要东西。',
    ['一支笔', '一张请帖', '一个红包'],
    'b 是不送气的 [p]，韵尾 h 表示喉塞音 [ʔ]，阴入调读得短而低。',
  ),
  scene(
    'city-dog',
    '狗',
    'gao3',
    'kau453',
    '巷口寻宠',
    '“高”？邻居比画着一尺多长，我还以为他在说个头。',
    ['走丢的小狗', '走丢的小猫', '飞走的鸟'],
    'ao 从 [a] 滑向 [u]，上声 453 先扬再落，听听末尾有没有往下拐。',
  ),
  scene(
    'city-wash',
    '洗',
    'se3',
    'ɬe453',
    '后厨帮忙',
    '“切”？我拿起菜刀，阿姨却把菜篮往水池边推。',
    ['把菜洗净', '把菜切丝', '把菜装盘'],
    '这里的 s 读边擦音 [ɬ]，舌尖抵住上齿龈，让气流从舌侧擦过。',
  ),
  scene(
    'city-cloth',
    '布',
    'bou4',
    'pɔu42',
    '裁缝铺取料',
    '“不”？师傅摇摇头，指着柜台后面的一卷东西。',
    ['做衣服的布', '量尺寸的尺', '缝扣子的线'],
    'ou 从 [ɔ] 滑向 [u]，阴去调由 4 降到 2。别只听最后那个圆唇音。',
  ),
  scene(
    'city-red',
    '红',
    'ang2',
    'aŋ13',
    '元宵挑灯',
    '“昂”？我抬头看花灯，老板又问了一遍要什么颜色。',
    ['红色', '金色', '白色'],
    '这个字拼音不写声母，韵尾 ng 读 [ŋ]，阳平调从低处往上扬。',
  ),
];
