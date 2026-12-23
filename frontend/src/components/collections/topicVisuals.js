export const TOPIC_TONES = Object.freeze([
  'sky',
  'earth',
  'flora',
  'fauna',
  'kin',
  'food',
  'craft',
  'time',
]);

const SLUG_RULES = [
  {
    tone: 'sky',
    icon: 'star',
    slugs: ['star', 'stars', 'sun', 'moon', 'celestial', 'constellation'],
  },
  {
    tone: 'sky',
    icon: 'cloudy-sunny',
    slugs: ['sky', 'astronomy', 'weather', 'climate', 'meteorology', 'cloud', 'rain', 'wind'],
  },
  {
    tone: 'earth',
    icon: 'compass',
    slugs: ['direction', 'directions', 'orientation', 'spatial'],
  },
  {
    tone: 'earth',
    icon: 'earth',
    slugs: [
      'earth', 'geo', 'geography', 'land', 'landscape', 'water', 'river',
      'sea', 'ocean', 'mountain', 'terrain', 'place', 'places', 'location',
    ],
  },
  {
    tone: 'time',
    icon: 'time',
    slugs: ['hour', 'clock', 'moment', 'duration', 'day', 'night'],
  },
  {
    tone: 'time',
    icon: 'calendar',
    slugs: ['time', 'season', 'seasons', 'calendar', 'solar', 'term', 'month', 'year', 'date'],
  },
  {
    tone: 'flora',
    icon: 'bamboo-shoot',
    slugs: ['bamboo', 'shoot', 'herb', 'grass'],
  },
  {
    tone: 'flora',
    icon: 'peach',
    slugs: ['fruit', 'fruits', 'melon', 'nut', 'nuts'],
  },
  {
    tone: 'flora',
    icon: 'cabbage',
    slugs: ['vegetable', 'vegetables', 'veg', 'greens'],
  },
  {
    tone: 'flora',
    icon: 'forest',
    slugs: ['flora', 'plant', 'plants', 'botany', 'flower', 'flowers', 'tree', 'trees', 'forest'],
  },
  {
    tone: 'fauna',
    icon: 'chicken',
    slugs: ['bird', 'birds', 'poultry', 'livestock', 'fowl', 'duck', 'chicken'],
  },
  {
    tone: 'fauna',
    icon: 'bug',
    slugs: ['insect', 'insects', 'bug', 'bugs', 'pest', 'worm'],
  },
  {
    tone: 'fauna',
    icon: 'cat',
    slugs: ['beast', 'beasts', 'mammal', 'pet', 'animal', 'animals', 'fauna'],
  },
  {
    tone: 'fauna',
    icon: 'fish',
    slugs: ['fish', 'fishes', 'aquatic', 'marine', 'seafood', 'shellfish', 'crab', 'shrimp'],
  },
  {
    tone: 'kin',
    icon: 'usergroup',
    slugs: [
      'kin', 'kinship', 'family', 'relative', 'relatives', 'sibling', 'siblings',
      'marriage', 'clan', 'generation', 'social', 'people', 'person', 'human',
    ],
  },
  {
    tone: 'kin',
    icon: 'hospital',
    slugs: ['health', 'medical', 'medicine', 'disease', 'illness', 'sick', 'symptom'],
  },
  {
    tone: 'kin',
    icon: 'bone',
    slugs: ['anatomy', 'skeleton', 'bone', 'limb'],
  },
  {
    tone: 'kin',
    icon: 'face-retouching',
    slugs: ['face', 'facial', 'sense-organ', 'eye', 'ear', 'mouth', 'nose'],
  },
  {
    tone: 'kin',
    icon: 'smile',
    slugs: ['emotion', 'emotions', 'feeling', 'feelings', 'mind', 'mental', 'psychology'],
  },
  {
    tone: 'kin',
    icon: 'heart',
    slugs: ['body', 'organ', 'organs', 'physiology'],
  },
  {
    tone: 'food',
    icon: 'tea',
    slugs: ['tea', 'drink', 'drinks', 'beverage', 'wine', 'liquor'],
  },
  {
    tone: 'food',
    icon: 'rice',
    slugs: ['rice', 'staple', 'grain', 'grains', 'porridge'],
  },
  {
    tone: 'food',
    icon: 'cake',
    slugs: ['snack', 'snacks', 'dessert', 'pastry', 'cake', 'sweet'],
  },
  {
    tone: 'food',
    icon: 'noodle',
    slugs: [
      'food', 'foods', 'diet', 'cuisine', 'cooking', 'meal', 'meals',
      'dish', 'dishes', 'condiment', 'spice', 'flavor', 'kitchen',
    ],
  },
  {
    tone: 'craft',
    icon: 'palette',
    slugs: [
      'clothing', 'clothes', 'apparel', 'garment', 'dress', 'wear',
      'costume', 'ornament', 'jewelry', 'accessory', 'makeup', 'textile', 'fabric',
    ],
  },
  {
    tone: 'earth',
    icon: 'palace',
    slugs: ['palace', 'hall', 'ancestral', 'courtyard', 'mansion'],
  },
  {
    tone: 'earth',
    icon: 'temple',
    slugs: ['shrine', 'altar', 'monastery'],
  },
  {
    tone: 'earth',
    icon: 'bridge',
    slugs: ['bridge', 'road', 'street', 'lane', 'alley'],
  },
  {
    tone: 'earth',
    icon: 'houses',
    slugs: [
      'house', 'houses', 'housing', 'building', 'buildings', 'architecture',
      'arch', 'dwelling', 'room', 'rooms', 'furniture', 'settlement', 'village',
    ],
  },
  {
    tone: 'craft',
    icon: 'tools',
    slugs: [
      'tool', 'tools', 'utensil', 'utensils', 'implement', 'implements',
      'vessel', 'device', 'instrument', 'appliance', 'craft', 'artifact', 'object', 'household',
    ],
  },
  {
    tone: 'flora',
    icon: 'corn',
    slugs: [
      'farm', 'farming', 'agriculture', 'agri', 'crop', 'crops',
      'harvest', 'fishing', 'fishery', 'hunting', 'pastoral', 'forestry', 'salt',
    ],
  },
  {
    tone: 'food',
    icon: 'money',
    slugs: ['money', 'finance', 'currency', 'coin', 'wealth', 'price'],
  },
  {
    tone: 'food',
    icon: 'work',
    slugs: ['work', 'job', 'occupation', 'labor', 'labour', 'artisan', 'guild'],
  },
  {
    tone: 'food',
    icon: 'shop',
    slugs: [
      'trade', 'commerce', 'business', 'industry', 'market', 'shop',
      'economy', 'economic', 'transport', 'traffic', 'travel', 'vehicle', 'boat',
    ],
  },
  {
    tone: 'craft',
    icon: 'education',
    slugs: ['education', 'edu', 'school', 'study', 'learning', 'exam', 'scholar'],
  },
  {
    tone: 'craft',
    icon: 'pen-brush',
    slugs: ['calligraphy', 'painting', 'art', 'arts', 'brush', 'ink'],
  },
  {
    tone: 'craft',
    icon: 'book-open',
    slugs: [
      'culture', 'writing', 'literature', 'language', 'speech',
      'book', 'books', 'reading', 'literacy', 'science', 'knowledge',
    ],
  },
  {
    tone: 'time',
    icon: 'theaters',
    slugs: ['opera', 'drama', 'theater', 'theatre', 'stage', 'play'],
  },
  {
    tone: 'time',
    icon: 'gamepad',
    slugs: ['game', 'games', 'toy', 'toys', 'sports', 'sport', 'leisure', 'hobby'],
  },
  {
    tone: 'time',
    icon: 'music',
    slugs: ['music', 'song', 'dance', 'entertainment', 'recreation', 'instrument-music'],
  },
  {
    tone: 'kin',
    icon: 'temple',
    slugs: ['religion', 'belief', 'ritual', 'rituals', 'worship', 'temple', 'taboo'],
  },
  {
    tone: 'kin',
    icon: 'gift',
    slugs: [
      'custom', 'customs', 'folklore', 'folk', 'festival', 'festivals',
      'etiquette', 'ceremony', 'celebration', 'holiday', 'wedding', 'funeral', 'proverb',
    ],
  },
  {
    tone: 'fauna',
    icon: 'activity',
    slugs: [
      'action', 'actions', 'verb', 'verbs', 'motion', 'movement',
      'activity', 'behavior', 'behaviour', 'conduct', 'posture',
    ],
  },
  {
    tone: 'sky',
    icon: 'adjustment',
    slugs: [
      'property', 'properties', 'quality', 'state', 'condition', 'adjective',
      'adjectives', 'adj', 'attribute', 'color', 'colour', 'taste', 'shape', 'size', 'degree',
    ],
  },
  {
    tone: 'time',
    icon: 'layers',
    slugs: ['number', 'numbers', 'numeral', 'measure', 'classifier', 'quantifier', 'quantity'],
  },
  {
    tone: 'time',
    icon: 'quote',
    slugs: [
      'pronoun', 'pronouns', 'function', 'particle', 'particles', 'adverb',
      'preposition', 'conjunction', 'grammar', 'interjection', 'auxiliary', 'modal', 'empty-word',
    ],
  },
];

const TITLE_RULES = [
  { tone: 'sky', icon: 'star', pattern: /星|日|月|天体/u },
  { tone: 'sky', icon: 'cloudy-sunny', pattern: /天文|天象|天气|气象|风雨|云雨/u },
  { tone: 'earth', icon: 'compass', pattern: /方位|方向|空间/u },
  { tone: 'earth', icon: 'earth', pattern: /地理|山水|山川|江海|地貌|地名|自然界/u },
  { tone: 'time', icon: 'time', pattern: /时刻|昼夜|朝夕|时辰/u },
  { tone: 'time', icon: 'calendar', pattern: /时令|时间|季节|历法|节气|年月/u },
  { tone: 'flora', icon: 'bamboo-shoot', pattern: /竹|草本|花草/u },
  { tone: 'flora', icon: 'peach', pattern: /果|瓜果|水果/u },
  { tone: 'flora', icon: 'cabbage', pattern: /蔬|菜蔬|蔬菜/u },
  { tone: 'flora', icon: 'forest', pattern: /植物|草木|树木|花卉|林木/u },
  { tone: 'fauna', icon: 'chicken', pattern: /禽|家畜|家禽|飞禽|鸟/u },
  { tone: 'fauna', icon: 'bug', pattern: /虫|昆虫|蛇虫/u },
  { tone: 'fauna', icon: 'fish', pattern: /鱼|虾|蟹|水产|海产|贝/u },
  { tone: 'fauna', icon: 'cat', pattern: /动物|走兽|禽兽|兽类/u },
  { tone: 'kin', icon: 'usergroup', pattern: /亲属|家庭|称谓|亲戚|人际|婚姻|宗族|人类|人物/u },
  { tone: 'kin', icon: 'hospital', pattern: /疾病|医疗|医药|病痛|健康/u },
  { tone: 'kin', icon: 'bone', pattern: /肢体|骨骼|五官/u },
  { tone: 'kin', icon: 'smile', pattern: /心理|情绪|感情|性情/u },
  { tone: 'kin', icon: 'heart', pattern: /身体|人体|生理/u },
  { tone: 'food', icon: 'tea', pattern: /茶|饮品|饮料|酒水/u },
  { tone: 'food', icon: 'rice', pattern: /米面|主食|粮食|谷物/u },
  { tone: 'food', icon: 'cake', pattern: /点心|小吃|糕|甜食/u },
  { tone: 'food', icon: 'noodle', pattern: /饮食|食物|餐饮|烹调|炊事|口味|味道/u },
  { tone: 'craft', icon: 'palette', pattern: /服饰|衣着|穿戴|妆饰|鞋帽|布帛|饰物/u },
  { tone: 'earth', icon: 'palace', pattern: /宫室|祠堂|厅堂|庭院/u },
  { tone: 'earth', icon: 'bridge', pattern: /桥|道路|街巷/u },
  { tone: 'earth', icon: 'houses', pattern: /建筑|居所|房屋|房舍|住宅|家具|村落/u },
  { tone: 'craft', icon: 'tools', pattern: /器用|器具|工具|日用|器物|用具/u },
  { tone: 'flora', icon: 'corn', pattern: /农事|农耕|农业|耕作|渔猎|渔业|牧业|盐业/u },
  { tone: 'food', icon: 'money', pattern: /货币|财物|钱财|金融/u },
  { tone: 'food', icon: 'work', pattern: /百工|职业|劳作|工匠/u },
  { tone: 'food', icon: 'shop', pattern: /工商|商贸|商业|买卖|集市|交通|舟车|经济/u },
  { tone: 'craft', icon: 'education', pattern: /教育|学业|学校|科举|读书/u },
  { tone: 'craft', icon: 'pen-brush', pattern: /书画|书法|绘画|艺术/u },
  { tone: 'craft', icon: 'book-open', pattern: /文教|文化|文学|语言|文字|书籍/u },
  { tone: 'time', icon: 'theaters', pattern: /戏曲|戏剧|曲艺|木偶/u },
  { tone: 'time', icon: 'gamepad', pattern: /游艺|游戏|竞技|玩耍|体育/u },
  { tone: 'time', icon: 'music', pattern: /文体|音乐|歌舞|娱乐/u },
  { tone: 'kin', icon: 'temple', pattern: /信仰|宗教|祭祀|神明|庙宇|禁忌/u },
  { tone: 'kin', icon: 'gift', pattern: /民俗|节庆|节日|礼俗|婚丧|风俗|岁时|交际/u },
  { tone: 'fauna', icon: 'activity', pattern: /动作|行为|活动|运动|动词/u },
  { tone: 'sky', icon: 'adjustment', pattern: /性质|状态|颜色|形容|度量|质感/u },
  { tone: 'time', icon: 'layers', pattern: /数量|数目|量词|数字/u },
  { tone: 'time', icon: 'quote', pattern: /代词|虚词|称代|副词|介词|连词|叹词|助词|语法/u },
];

const CUSTOM_KEYS = ['is_public', 'owner', 'owner_id', 'editable', 'sections'];

function normalizeSlug(slug) {
  return typeof slug === 'string' ? slug.trim().toLowerCase() : '';
}

function matchSlug(slug) {
  if (!slug) return null;
  const stripped = slug.replace(/^(?:official|hinghwa)-/u, '');
  const tokens = stripped.split(/[-_]+/u).filter(Boolean);
  const exact = SLUG_RULES.find((rule) => (
    rule.slugs.some((keyword) => stripped === keyword || tokens.includes(keyword))
  ));
  if (exact) return { icon: exact.icon, tone: exact.tone, themed: true };
  if (/^(?:official|hinghwa)-/u.test(slug)) {
    return { icon: 'folder-open', tone: 'craft', themed: true };
  }
  return null;
}

function matchTitle(title) {
  if (typeof title !== 'string' || !title.trim()) return null;
  const matched = TITLE_RULES.find((rule) => rule.pattern.test(title));
  return matched ? { icon: matched.icon, tone: matched.tone, themed: true } : null;
}

function isCustomCollection(box, hasOfficialSignal) {
  if (hasOfficialSignal) return false;
  return CUSTOM_KEYS.some((key) => Object.prototype.hasOwnProperty.call(box, key));
}

export function resolveTopicVisual(box = {}) {
  if (!box || typeof box !== 'object') {
    return { icon: 'folder', tone: '', themed: false };
  }
  if (box.presentation?.kind === 'kinship') {
    return { icon: 'usergroup', tone: 'kin', themed: true };
  }
  if (box.preset === 'daily-expressions') {
    return { icon: 'chat-bubble-smile', tone: 'food', themed: true };
  }
  const slug = normalizeSlug(box.slug);
  const hasOfficialSignal = Boolean(box.presentation?.kind || box.preset || slug);
  if (isCustomCollection(box, hasOfficialSignal)) {
    return { icon: 'folder', tone: '', themed: false };
  }
  const byTitle = matchTitle(box.title);
  if (slug) {
    const bySlug = matchSlug(slug);
    if (bySlug && (bySlug.icon !== 'folder-open' || !byTitle)) return bySlug;
    if (byTitle) return byTitle;
    if (bySlug) return bySlug;
  }
  if (byTitle) return byTitle;
  return { icon: 'folder-open', tone: '', themed: false };
}
