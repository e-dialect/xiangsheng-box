import { currentProductName, productShareTitle } from '@/services/productProfile';
import { openPage, pageUrl, ROUTES } from '@/services/navigation';
import { publicSearchFilters, publicSearchShareParams } from '@/services/publicSearchFilters';
import { validExamShareId } from '@/services/exams';
import { validConceptCode } from '@/services/lexicon';
import { showWechatShareMenu, WECHAT_SHARE_IMAGE } from '@/services/pageShare';
import { canUseNativeMiniProgramShare, isQQMiniProgram } from '@/services/platform';
import { readingLocation } from '@/utils/dialectTree';
import { hanCharacters, schemeSpelling } from '@/utils/pronunciationAlignment';
import { briefBookGloss } from '@/utils/lexiconPresentation';
import { BASE_URL } from '@/const/urls';

function shareText(value, limit) {
  const text = String(value || '').trim().replace(/\s+/g, ' ');
  const characters = Array.from(text);
  return characters.length > limit ? `${characters.slice(0, limit - 1).join('')}…` : text;
}

function contentShareMessage(content, route, title, dialect = content.usage_dialect) {
  const region = readingLocation(dialect);
  return {
    title: productShareTitle(`${title} · ${shareText(region, 12) || '地区待补充'}`),
    path: pageUrl(route, { id: content.id }),
    query: `id=${encodeURIComponent(content.id)}`,
  };
}

export function recordingShareMessage(recording) {
  if (recording?.visibility !== true || !recording.id
    || (recording.status && recording.status !== 'published')) {
    return null;
  }
  const title = shareText(recording.original_gloss, 20) || '一段待整理的乡音';
  return contentShareMessage(recording, ROUTES.recordingDetail, `乡音｜${title}`);
}

export function collectionShareMessage(collection) {
  if (collection?.is_public !== true || !collection.id) return null;
  const title = shareText(collection.title, 24) || '公开集盒';
  return {
    title: productShareTitle(`集盒｜${title}`),
    path: pageUrl(ROUTES.collectionDetail, { id: collection.id }),
    query: `id=${encodeURIComponent(collection.id)}`,
  };
}

export function defaultContentShareMessage() {
  return { title: currentProductName(), path: ROUTES.home };
}

const SEARCH_MODES = new Set(['all', 'literal', 'concept', 'sound', 'example']);
const STABLE_DIALECT = /^[A-Za-z0-9_\u3400-\u9fff.-]{1,120}$/;
const positiveId = (value) => {
  const id = String(value ?? '');
  return /^[1-9][0-9]*$/.test(id) && Number.isSafeInteger(Number(id)) ? id : '';
};

function titleFor(title) {
  const value = String(title || '').trim().replace(/\s+/g, ' ');
  return productShareTitle(shareText(value, 80) || currentProductName());
}

function pageMessage(route, params, title) {
  if (!Object.values(ROUTES).includes(route)) return defaultContentShareMessage();
  const path = pageUrl(route, params);
  return {
    title: titleFor(title),
    path,
    query: path.split('?')[1] || '',
  };
}

export function cardUrl(entry, reading, concept, sense) {
  if (!BASE_URL?.startsWith('https://') || !positiveId(entry)) return '';
  return BASE_URL.replace(/\/$/u, '') + pageUrl('/lexicon/word-card.png', {
    entry_id: entry,
    reading: positiveId(reading),
    concept_id: positiveId(concept),
    sense_id: positiveId(sense),
  });
}

export function entryShareMessage(entry, readingId = 0, basis = false, senseId = 0) {
  if (entry?.visibility !== true || !entry.id || entry.status === 'redirected') return null;
  const writing = shareText(entry.display_writing, 14);
  const sense = positiveId(senseId)
    ? entry.senses?.find((row) => row.id === senseId && row.status === 'reviewed') : null;
  const gloss = briefBookGloss(sense?.gloss || entry.summary, entry.book_sources);
  const meaning = shareText(gloss, writing ? 14 : 20);
  const variant = Number.isSafeInteger(readingId) && readingId > 0
    ? entry.pronunciation_variants?.find((row) => row.id === readingId && row.status === 'reviewed')
    : null;
  const plan = schemeSpelling(variant?.plan_romanization);
  const spelling = plan.complete && plan.text.split(' ').length === hanCharacters(writing).length
    ? plan.text : '';
  const title = [...new Set([writing, spelling, meaning].filter(Boolean))].join(' · ') || '写法待整理';
  const message = contentShareMessage(entry, ROUTES.entryDetail, `词条｜${title}`, variant?.dialect);
  if (variant) {
    message.text = message.title;
    message.path += `&reading=${readingId}`;
    message.query += `&reading=${readingId}`;
  }
  if (sense) {
    message.text = message.title;
    message.path += `&sense=${sense.id}`;
    message.query += `&sense=${sense.id}`;
  }
  const indexed = entry.in_writing_index ?? entry.senses?.some((row) => row.status === 'reviewed');
  if (writing && indexed) {
    const cover = cardUrl(entry.id, variant?.id, undefined, sense?.id);
    if (cover) message.imageUrl = cover;
  }
  if (basis && entry.book_sources?.length) {
    message.path += '&basis=1';
    message.query += '&basis=1';
  }
  return message;
}

export function writtenFormShare(vm) {
  const { active, primaryRecord, writing } = vm;
  // Share only a loaded public selection. Never echo an incoming query or audio URL.
  if (!active || !primaryRecord || !positiveId(primaryRecord.id) || !writing) return null;
  const source = vm.rows?.find((item) => (
    item.writing === writing && String(item.entry_id) === String(primaryRecord.id)
  ));
  if (!source || !active.originals?.some((item) => item.key === primaryRecord.key)) return null;
  const selected = source.pronunciations?.find((item) => item.id === primaryRecord.reading);
  if (primaryRecord.reading && (!selected || selected.status === 'rejected')) return null;
  const point = !selected && positiveId(active.point)
    && vm.rows.some((item) => item.entry_id === source.entry_id
      && item.recordings?.some((voice) => voice.region?.id === active.point))
    ? active.point : undefined;
  const concept = positiveId(vm.concept?.id);
  const spelling = schemeSpelling(selected?.plan_romanization);
  const pinyin = spelling.complete
    && spelling.text.split(' ').length === hanCharacters(writing).length ? spelling.text : '';
  const matching = active.meanings?.find((item) => (
    item.hint && item.entries?.includes(String(primaryRecord.id))
  ));
  const hint = matching?.hint;
  const meaning = active.readingOnly ? '单字读音' : shareText(hint, 22);
  const note = active.disputed ? '读音有分歧' : '';
  const title = [shareText(writing, 20), pinyin].filter(Boolean).join(' ');
  const accent = [active.region, active.kind, note].filter(Boolean).join(' · ');
  const headline = [title, accent, meaning.replace(/。$/u, '')].filter(Boolean).join('｜');
  const message = pageMessage(ROUTES.writtenForm, {
    writing, entry: source.entry_id, reading: selected?.id, concept, point,
  }, headline);
  message.text = [[title, accent].filter(Boolean).join('　'), meaning].filter(Boolean).join('\n');
  const cover = cardUrl(source.entry_id, selected?.id, concept);
  if (cover && !point) message.imageUrl = cover;
  return message;
}

// The mini-program runtime need not provide the browser URL constructor.
// Parse only a known, relative application path; never forward the raw query.
function routeParams(path, route) {
  if (typeof path !== 'string' || !path.startsWith(`${route}?`) || path.includes('#')) return null;
  const params = new Map();
  try {
    path.slice(route.length + 1).split('&').forEach((pair) => {
      const separator = pair.indexOf('=');
      if (separator < 1) return;
      const key = decodeURIComponent(pair.slice(0, separator));
      const value = decodeURIComponent(pair.slice(separator + 1).replace(/\+/g, ' '));
      if (!params.has(key)) params.set(key, value);
    });
  } catch {
    return null;
  }
  return params;
}

function mapShareParams(focus) {
  const args = {};
  if (focus?.layer === 'recording') args.layer = 'recording';
  if (typeof focus?.place === 'string' && STABLE_DIALECT.test(focus.place)) {
    args.place = focus.place;
  }
  return args;
}

function sharedMapLabel(args, focus) {
  const label = args.place ? shareText(focus.label, 16) : '';
  if (args.layer === 'recording') return label ? `录音地点 · ${label}` : '录音地点';
  return label;
}

function shareSearch(page, options) {
  const params = routeParams(page.keywordShare?.path, ROUTES.search);
  if (!params) return null;
  const key = String(page.submittedKeyword ?? params.get('key') ?? params.get('keywords') ?? '').slice(0, 120);
  let mode = 'all';
  if (SEARCH_MODES.has(page.searchMode)) mode = page.searchMode;
  else if (SEARCH_MODES.has(options.mode)) mode = options.mode;
  const rawFilters = page.appliedFilters || (() => {
    try {
      const raw = params.get('filters');
      return raw ? JSON.parse(raw) : {};
    } catch {
      return {};
    }
  })();
  const filters = publicSearchFilters(rawFilters);
  const safe = publicSearchShareParams(key, filters);
  if (!safe.key && !safe.filters) return null;
  const queryParams = {
    ...(mode !== 'all' ? { mode } : {}),
    ...(mode === 'sound' && (rawFilters.soundScope || params.get('sound_scope')) === 'cross_accent'
      ? { sound_scope: 'cross_accent' } : {}),
    key: safe.key,
    sharedKeyword: safe.key,
    filters: safe.filters,
  };
  return pageMessage(ROUTES.search, queryParams, `查词｜${safe.key || '筛选结果'}`);
}

function quizShare(page) {
  const params = routeParams(page.shareMessage?.path, ROUTES.localTools);
  if (params?.get('tool') !== 'quiz') return null;
  const dialect = params.get('dialect') || '';
  const version = params.get('quiz') || '';
  if (!STABLE_DIALECT.test(dialect)
    || !/^[A-Za-z0-9_.-]{1,80}$/.test(version)) return null;
  return pageMessage(ROUTES.localTools, { dialect, tool: 'quiz', quiz: version }, '方言题集');
}

function kinshipTarget(vm, initial, fallbackTitle) {
  // A cleared, unresolved or unpublished role has no public result. Do not
  // resurrect the concept from a link that originally opened the calculator.
  const current = vm.kinshipResult;
  const code = current === undefined ? initial : current?.code;
  const concept = validConceptCode(code) ? code : '';
  const label = concept && shareText(current?.label, 18);
  return { concept, title: label ? `「${label}」怎么称呼？` : fallbackTitle };
}

/**
 * Resolve the share destination for the current page from a strict route and
 * query allowlist. Public content pages retain only stable IDs/search choices;
 * private workflows and generated text safely fall back to the product home.
 */
export function publicPageShareMessage(route, options = {}, page = {}) {
  const vm = page?.$vm || page || {};
  const query = options && typeof options === 'object' ? options : {};

  if (route === ROUTES.accents || route === ROUTES.citySpeech) {
    // Only accept resolved catalogue choices from the page. Raw query text,
    // recordings, profile settings, answers and results stay on this device.
    const choices = vm.publicShareOptions?.() || {};
    const valid = (value) => typeof value === 'string'
      && /^闽\.莆仙\.(?:莆田|仙游|山里)\.(?:界外\.)?[\u3400-\u9fff]{1,16}$/u.test(value);
    if (route === ROUTES.citySpeech) {
      const params = valid(choices.accent) ? { accent: choices.accent } : {};
      const label = params.accent ? `｜${readingLocation({ qualified_code: params.accent })}` : '';
      return pageMessage(route, params, `语音合成${label}`);
    }
    if (choices.tab === 'quiz') return pageMessage(route, { tab: 'quiz' }, '你说的是哪种莆仙话？');
    if (valid(choices.left) && valid(choices.right)) {
      const label = [choices.left, choices.right]
        .map((code) => readingLocation({ qualified_code: code })).join(' 和 ');
      return pageMessage(route, { left: choices.left, right: choices.right }, `${label}，读法有什么不同？`);
    }
    return pageMessage(route, {}, '莆仙口音对比');
  }
  if (route === ROUTES.heritage) {
    const section = vm.section ?? query.section;
    const sections = { articles: '文章', expressions: '日常用语', readings: '字音' };
    if (Object.prototype.hasOwnProperty.call(sections, section)) {
      return pageMessage(route, { section }, sections[section]);
    }
    return pageMessage(route, {}, '地方文化');
  }
  if (route === ROUTES.writtenForm) return writtenFormShare(vm) || defaultContentShareMessage();
  if (route === ROUTES.userDetail) {
    const user = vm.userInfo?.user;
    const id = positiveId(user?.id);
    if (!id || id !== positiveId(vm.id) || vm.loading || vm.loadError) {
      return defaultContentShareMessage();
    }
    const name = shareText(user.nickname, 16);
    return pageMessage(route, { id }, name ? `${name}的公开贡献` : '乡友的公开贡献');
  }
  if (route === ROUTES.circleDetail && vm.circle?.id && !vm.membershipView) {
    return pageMessage(route, { id: vm.circle.id }, `方言圈｜${vm.circle.dialect?.name || '广场'}`);
  }
  if (route === ROUTES.dialectAtlas) {
    const focus = mapShareParams(vm.mapFocus);
    const name = sharedMapLabel(focus, vm.mapFocus);
    return pageMessage(route, focus, name ? `地区总览｜${name}` : '地区总览');
  }
  if (route === ROUTES.home || route === ROUTES.circleList || route === ROUTES.translate
    || route === ROUTES.collections
    || route === ROUTES.exams
    || route === ROUTES.characterReadings) {
    const labels = {
      [ROUTES.home]: currentProductName(),
      [ROUTES.circleList]: '方言圈广场',
      [ROUTES.translate]: '查词与语音识别',
      [ROUTES.collections]: '公开集盒',
      [ROUTES.concepts]: '各地说法',
      [ROUTES.exams]: '莆仙话自测',
      [ROUTES.characterReadings]: '字音查阅',
    };
    return route === ROUTES.home
      ? defaultContentShareMessage()
      : pageMessage(route, {}, labels[route]);
  }

  if (route === ROUTES.concepts) {
    const topicId = vm.mode === 'source' ? '' : positiveId(query.topic_id || vm.itemId);
    const sourceId = positiveId(query.source_id || (vm.mode === 'source' ? vm.itemId : ''));
    const q = String(vm.submittedQuery ?? query.q ?? '').trim().slice(0, 120);
    if (topicId && (vm.shelfView || query.view) === 'kinship') {
      const dialect = STABLE_DIALECT.test(String(vm.kinshipDialect || ''))
        ? String(vm.kinshipDialect) : '';
      const { concept, title } = kinshipTarget(
        vm,
        vm.kinshipConcept || query.concept,
        `官方集盒｜${vm.title || '亲属称谓'}`,
      );
      return pageMessage(route, {
        topic_id: topicId,
        view: 'kinship',
        ...(dialect ? { dialect } : {}),
        ...(concept ? { concept } : {}),
      }, title);
    }
    if (topicId) {
      return pageMessage(route, { topic_id: topicId, q }, `官方集盒｜${vm.title || '公开主题'}`);
    }
    if (sourceId) return pageMessage(route, { source_id: sourceId, q }, `辞书来源｜${vm.title || '公开来源'}`);
    if (query.mode === 'topics' || vm.mode === 'topics') {
      return pageMessage(route, { mode: 'topics' }, '官方集盒');
    }
    if (q) return pageMessage(route, { q }, `各地说法｜${q}`);
    return pageMessage(route, {}, '各地说法');
  }

  if (route === ROUTES.conceptDetail) {
    const id = positiveId(query.id || vm.id || vm.concept?.id);
    const requested = vm.concept?.code || vm.code || query.code;
    const code = validConceptCode(requested) ? requested : '';
    if (!id && !code) return defaultContentShareMessage();
    const names = [...new Set((vm.expressions || []).map((row) => row.writing).filter(Boolean))];
    names.sort((a, b) => Number(Array.from(a).length === 1) - Number(Array.from(b).length === 1));
    const preview = shareText(names.slice(0, 3).join('、'), 22);
    const focus = mapShareParams(vm.mapFocus);
    const location = sharedMapLabel(focus, vm.mapFocus);
    const label = vm.concept?.label;
    const topic = label ? `「${label}」各地怎么说？` : '各地说法';
    const message = pageMessage(route, {
      ...(code ? { code } : { id }),
      ...focus,
      ...((vm.view || query.view || query.mode) === 'map' ? { view: 'map' } : {}),
      ...((vm.compareExpanded ?? (query.compare === '1')) ? { compare: '1' } : {}),
    }, [topic, location || preview].filter(Boolean).join(' '));
    if (preview) message.text = location ? `${topic} ${location}` : `${topic}\n${preview}`;
    return message;
  }

  if (route === ROUTES.search) return shareSearch(vm, query) || defaultContentShareMessage();
  if (route === ROUTES.entryDetail) {
    if (vm.loading || vm.errorMessage) return defaultContentShareMessage();
    const selected = vm.selectedReading || vm.orderedVariants?.[0]?.id;
    return entryShareMessage(vm.entry, selected, vm.bookSourcesOpen, vm.anchorSenseId)
      || defaultContentShareMessage();
  }
  if (route === ROUTES.recordingDetail) {
    return recordingShareMessage(vm.recording) || defaultContentShareMessage();
  }
  if (route === ROUTES.collectionDetail) {
    return collectionShareMessage(vm.collection) || defaultContentShareMessage();
  }

  if (route === ROUTES.localTools) {
    if (['pinyin', 'sounds'].includes(vm.tool)) {
      const dialect = vm.currentDialect?.qualified_code || vm.routeDialect;
      return pageMessage(route, {
        tool: vm.tool, ...(STABLE_DIALECT.test(dialect || '') ? { dialect } : {}),
      }, vm.tool === 'pinyin' ? '拼音方案' : '按音查字');
    }
    const tool = vm.tool || query.tool;
    if (tool === 'quiz') return quizShare(vm) || defaultContentShareMessage();
    if (tool === 'kinship') {
      const { concept, title } = kinshipTarget(vm, vm.routeConcept || query.concept, '亲戚计算器');
      const dialectValue = vm.currentDialect?.qualified_code || vm.dialect
        || vm.routeDialect || query.dialect;
      const dialect = STABLE_DIALECT.test(String(dialectValue || ''))
        ? String(dialectValue) : '';
      return pageMessage(route, {
        tool: 'kinship',
        ...(dialect ? { dialect } : {}),
        ...(concept ? { concept } : {}),
      }, title);
    }
    return defaultContentShareMessage();
  }

  if (route === ROUTES.heritageArticle) {
    const { article } = vm;
    const id = positiveId(query.id || vm.id || article?.id);
    if (!id || positiveId(article?.id) !== id || article.visible !== true || !article.published) {
      return defaultContentShareMessage();
    }
    return pageMessage(route, { id }, `地方文章｜${article.title || '公开文章'}`);
  }

  if (route === ROUTES.examReport) {
    const id = String(query.id ?? vm.id ?? '');
    if (!validExamShareId(id)) return defaultContentShareMessage();
    return pageMessage(route, { id }, '莆仙话自测成绩');
  }

  if (route === ROUTES.examCertificate) {
    const id = String(vm.certificate?.id ?? vm.id ?? query.id ?? '');
    if (!/^PLPT(?:[0-9]{10}|[A-F0-9]{20})$/i.test(id)) {
      return defaultContentShareMessage();
    }
    return pageMessage(route, { id }, 'PLPT 证书查验');
  }

  return defaultContentShareMessage();
}

export function currentPageShareMessage(
  pages = (typeof getCurrentPages === 'function' ? getCurrentPages() : []),
) {
  const current = pages?.[pages.length - 1];
  if (!current) return defaultContentShareMessage();
  const route = `/${String(current.route || '').replace(/^\/+/, '')}`;
  const options = current.options || current.$page?.options || {};
  const page = current.$vm || current;
  return publicPageShareMessage(route, options, page);
}

export function qqContentShareMessage(message, kind) {
  return {
    title: message?.title || currentProductName(),
    imageUrl: WECHAT_SHARE_IMAGE,
    ...(message?.query ? { query: `box_share=${kind}&${message.query}` } : {}),
  };
}

export function openQQSharedContent(query) {
  const routes = {
    entry: ROUTES.entryDetail,
    recording: ROUTES.recordingDetail,
    collection: ROUTES.collectionDetail,
  };
  const kind = query?.box_share;
  const route = Object.prototype.hasOwnProperty.call(routes, kind) ? routes[kind] : null;
  const id = String(query?.id ?? '');
  if (!route || !/^[1-9][0-9]*$/.test(id) || !Number.isSafeInteger(Number(id))) return;
  const pages = getCurrentPages();
  const current = pages[pages.length - 1];
  const params = { id };
  if (kind === 'entry') {
    const reading = positiveId(query.reading);
    if (reading) params.reading = reading;
    const sense = positiveId(query.sense);
    if (sense) params.sense = sense;
    if (String(query.basis) === '1') params.basis = '1';
  }
  const sameTarget = current?.route === route.slice(1)
    && Object.entries(params).every(([key, value]) => String(current.options?.[key]) === value);
  if (sameTarget) return;
  openPage(route, params, { reset: !pages.length });
}

export function syncContentShareMenu(page, shareable) {
  if (!canUseNativeMiniProgramShare()) return;
  const pages = getCurrentPages();
  if (pages[pages.length - 1]?.$vm !== page) return;
  if (!shareable) uni.hideShareMenu({ fail() {} });
  else if (isQQMiniProgram()) uni.showShareMenu({ fail() {} });
  else showWechatShareMenu();
}
