import { currentProductName, productShareTitle } from '@/services/productProfile';
import { openPage, pageUrl, ROUTES } from '@/services/navigation';
import { publicSearchFilters, publicSearchShareParams, readPublicSearchFilters } from '@/services/publicSearchFilters';
import { validExamShareId } from '@/services/exams';
import { validConceptCode } from '@/services/lexicon';
import { readLocalParam } from '@/services/localTools';
import { showWechatShareMenu, WECHAT_SHARE_IMAGE } from '@/services/pageShare';
import * as platform from '@/services/platform';
import { recordingAccent } from '@/utils/recordingPresentation';
import { readingPlace } from '@/utils/readingContext';
import { readingLocation } from '@/utils/dialectTree';
import { publicAccentCode } from '@/utils/accentCode';
import { hanCharacters, schemeSpelling } from '@/utils/pronunciationAlignment';
import { briefBookGloss } from '@/utils/lexiconPresentation';
import { hasSourceSense } from '@/utils/senseIdentity';
import { BASE_URL } from '@/const/urls';

function positiveId(value) {
  const id = String(value ?? '');
  return /^[1-9][0-9]*$/.test(id) && Number.isSafeInteger(Number(id)) ? id : '';
}

function shareText(value, limit) {
  const text = String(value || '').trim().replace(/\s+/g, ' ');
  const characters = Array.from(text);
  return characters.length > limit ? `${characters.slice(0, limit - 1).join('')}…` : text;
}

function contentShareMessage(content, route, title, dialect = content.usage_dialect) {
  const region = route === ROUTES.recordingDetail
    ? recordingAccent(dialect, content.pronunciation) : readingLocation(dialect);
  return {
    title: productShareTitle(`${title} · ${shareText(region, 12) || '地区待补充'}`),
    path: pageUrl(route, { id: content.id }),
    query: `id=${encodeURIComponent(content.id)}`,
  };
}

export function recordingShareMessage(recording) {
  // Older public recordings omit status. Once present, only publication permits a card.
  if (recording?.visibility !== true || recording.is_test || !positiveId(recording.id)
    || (recording.status !== undefined && recording.status !== 'published')) {
    return null;
  }
  const title = shareText(recording.original_gloss, 20) || '一段待整理的乡音';
  const message = contentShareMessage(recording, ROUTES.recordingDetail, `乡音｜${title}`);
  // Preserve the original URL for legacy summaries without a publication state.
  if (!recording.status) return message;
  return {
    ...message,
    path: `${message.path}&share_kind=recording`,
    query: `${message.query}&share_kind=recording`,
  };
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

// The route may be stale after a tab change. Only restore an attested
// source sense of this exact entry, writing and reading in the public result.
function writtenSource(vm) {
  const { active, primaryRecord, writing } = vm;
  if (!active?.originals?.some((item) => item.key === primaryRecord?.key)) return {};
  const candidates = vm.rows?.filter((item) => (
    item.writing === writing && String(item.entry_id) === String(primaryRecord.id)
    && (!primaryRecord.reading || item.pronunciations?.some(
      (variant) => variant.id === primaryRecord.reading,
    ))
  )) || [];
  const matches = candidates.filter((item) => positiveId(item.id)
    && hasSourceSense(active, item.id));
  const source = matches.find((item) => item.id === Number(vm.preferred?.sense))
    || matches[0];
  if (source) return { source, sense: source.id };
  // A source-only meaning carries identity on its definitions, even when
  // the reader does not populate senseIds. Never choose another homograph
  // when that identity is absent from the public rows or is uncertain.
  const hasIdentity = active.senseIds?.length
    || active.meanings?.some((item) => item.sourceSenseIds?.length);
  return !hasIdentity && candidates.length === 1 ? { source: candidates[0] } : {};
}

export function writtenFormSense(vm) {
  return writtenSource(vm).sense;
}

export function writtenFormSource(vm) {
  return writtenSource(vm).source;
}

export function writtenFormShare(vm) {
  const { active, primaryRecord, writing } = vm;
  // Share only a loaded public selection. Never echo an incoming query or audio URL.
  if (!active && writing && vm.examples?.some((item) => (
    item.writing === writing && positiveId(item.entry_id)
    && hanCharacters(item.character).length === 1 && item.fragment?.includes('～')
    && item.fragment.split('～').join(item.character) === writing
  ))) {
    return pageMessage(ROUTES.writtenForm, { writing }, `${shareText(writing, 20)}｜字例`);
  }
  if (!active || !primaryRecord || !positiveId(primaryRecord.id) || !writing) return null;
  const { source, sense } = writtenSource(vm);
  if (!source) return null;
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
    !item.readingUncertain && item.hint && item.entries?.includes(String(primaryRecord.id))
    && (!sense || item.sourceSenseIds?.includes(sense))
  ));
  const hint = matching?.hint;
  const meaning = active.readingOnly ? '单字读音' : shareText(hint, 22);
  const note = active.disputed ? '读音有分歧' : '';
  const title = [shareText(writing, 20), pinyin].filter(Boolean).join(' ');
  const place = readingPlace(active.dialect || selected?.region, active.region);
  const accent = [place, active.kind, note].filter(Boolean).join(' · ');
  const headline = [title, accent, meaning.replace(/。$/u, '')].filter(Boolean).join('｜');
  const message = pageMessage(ROUTES.writtenForm, {
    writing, entry: source.entry_id, reading: selected?.id, sense, concept, point,
  }, headline);
  message.text = [[title, accent].filter(Boolean).join('　'), meaning].filter(Boolean).join('\n');
  const cover = cardUrl(source.entry_id, selected?.id, concept, sense);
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
  const params = routeParams(page.shareMessage?.path, ROUTES.phonologyFilter);
  if (params?.get('tool') !== 'quiz') return null;
  const dialect = params.get('dialect') || '';
  const version = params.get('quiz') || '';
  if (!STABLE_DIALECT.test(dialect)
    || !/^[A-Za-z0-9_.-]{1,80}$/.test(version)) return null;
  return pageMessage(ROUTES.phonologyFilter, { dialect, tool: 'quiz', quiz: version }, '方言题集');
}

function officialCollectionTarget({
  preset, topicId, title, mode, dialect, kinshipResult,
} = {}) {
  const id = positiveId(topicId);
  const params = {};
  let label = shareText(title, 22);
  if (preset === 'daily-expressions') {
    params.preset = preset;
    label = '日常短语';
  } else if (preset === 'kinship') {
    params.preset = preset;
    label = label || '亲属称谓';
    params.mode = mode === 'list' ? 'list' : 'calculator';
    // Only the latest resolved result is public. Never restore the incoming
    // concept after a user clears or changes the calculator.
    if (params.mode === 'calculator' && validConceptCode(kinshipResult?.code)) {
      params.concept = kinshipResult.code;
      const name = shareText(kinshipResult.label, 18);
      if (name) label = `「${name}」怎么称呼？`;
    }
  } else if (!id) return null;
  else if (['list', 'comparison', 'gallery'].includes(mode)) params.mode = mode;
  if (id) params.topic_id = id;
  if (typeof dialect === 'string' && STABLE_DIALECT.test(dialect)) params.dialect = dialect;
  return { params, label: label || '官方集盒' };
}

export function officialCollectionShareMessage(view) {
  const target = officialCollectionTarget(view);
  return target && pageMessage(ROUTES.collectionDetail, target.params, target.label);
}

/**
 * Resolve the share destination for the current page from a strict route and
 * query allowlist. Public content pages retain only stable IDs/search choices;
 * private workflows and generated text safely fall back to the product home.
 */
export function publicPageShareMessage(route, options = {}, page = {}) {
  const vm = page?.$vm || page || {};
  const query = options && typeof options === 'object' ? options : {};

  if (route === ROUTES.accents || route === ROUTES.synthesizer) {
    // Only accept resolved catalogue choices from the page. Raw query text,
    // recordings, profile settings, answers and results stay on this device.
    const choices = vm.publicShareOptions?.() || {};
    if (route === ROUTES.synthesizer) {
      const params = publicAccentCode(choices.accent) ? { accent: choices.accent } : {};
      const place = params.accent && readingLocation({ qualified_code: params.accent });
      return pageMessage(route, params, place ? `语音合成｜${place}` : '语音合成');
    }
    if (choices.tab === 'quiz') return pageMessage(route, { tab: 'quiz' }, '你说的是哪种口音？');
    const { left, right } = choices;
    if (left !== right && publicAccentCode(left) && publicAccentCode(right)) {
      const names = [left, right].map((code) => readingLocation({ qualified_code: code }));
      const title = names.every(Boolean) ? `${names.join(' 和 ')}，读法有什么不同？` : '两地口音对比';
      return pageMessage(route, { left, right }, title);
    }
    return pageMessage(route, {}, '两地口音对比');
  }
  if (route === ROUTES.articles) return pageMessage(route, {}, '乡土专栏');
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
  if (route === ROUTES.circleList || (route === ROUTES.home && vm.activeTab === 'circles')) {
    return pageMessage(ROUTES.circleList, { view: 'all' }, '方言圈广场');
  }
  if (route === ROUTES.home || route === ROUTES.voiceLookup
    || route === ROUTES.collections
    || route === ROUTES.exams
    || route === ROUTES.characterReadings) {
    const labels = {
      [ROUTES.home]: currentProductName(),
      [ROUTES.voiceLookup]: '听音找字',
      [ROUTES.collections]: '集盒',
      [ROUTES.concepts]: '各地说法',
      [ROUTES.exams]: '莆仙话自测',
      [ROUTES.characterReadings]: '多字逐字注音',
    };
    return route === ROUTES.home
      ? defaultContentShareMessage()
      : pageMessage(route, {}, labels[route]);
  }

  if (route === ROUTES.concepts) {
    const sourceId = positiveId(vm.mode === 'source' ? vm.itemId || query.source_id : !vm.mode && query.source_id);
    const q = String(vm.submittedQuery ?? query.q ?? '').trim().slice(0, 120);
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
    const selected = vm.shareReadingId ?? (vm.selectedReading || vm.orderedVariants?.[0]?.id);
    return entryShareMessage(vm.entry, selected, vm.bookSourcesOpen, vm.anchorSenseId)
      || defaultContentShareMessage();
  }
  if (route === ROUTES.recordingDetail) {
    const id = positiveId(vm.id ?? query.id);
    if (vm.loading || vm.error || !id || id !== positiveId(vm.recording?.id)
      || (query.id != null && id !== positiveId(query.id))) {
      return defaultContentShareMessage();
    }
    return recordingShareMessage(vm.recording) || defaultContentShareMessage();
  }
  if (route === ROUTES.collectionDetail) {
    if (vm.busy || vm.error) return defaultContentShareMessage();
    if (vm.official) {
      const meta = vm.officialMetadata;
      if (!meta) return defaultContentShareMessage();
      return officialCollectionShareMessage({
        ...meta,
        preset: meta.kinship ? 'kinship' : vm.preset,
        topicId: vm.topicId,
        kinshipResult: vm.kinshipResult,
      }) || defaultContentShareMessage();
    }
    if (vm.loading) return defaultContentShareMessage();
    return collectionShareMessage(vm.box ?? vm.collection) || defaultContentShareMessage();
  }

  if (route === ROUTES.phonologyFilter) {
    if (['pinyin', 'sounds'].includes(vm.tool)) {
      const dialect = vm.currentDialect?.qualified_code || vm.routeDialect;
      return pageMessage(route, {
        tool: vm.tool, ...(STABLE_DIALECT.test(dialect || '') ? { dialect } : {}),
      }, vm.tool === 'pinyin' ? '拼音方案' : '按声韵调找字');
    }
    const tool = vm.tool || query.tool;
    if (tool === 'quiz') return quizShare(vm) || defaultContentShareMessage();
    return defaultContentShareMessage();
  }

  if (route === ROUTES.articleDetail) {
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
  const page = current.$vm?.$refs?.detailBody || current.$vm || current;
  return publicPageShareMessage(route, options, page);
}

export function qqContentShareMessage(message, kind) {
  return {
    title: message?.title || currentProductName(),
    imageUrl: WECHAT_SHARE_IMAGE,
    ...(message?.query ? { query: `box_share=${kind}&${message.query}` } : {}),
  };
}

// QQ delivers launch parameters through App.onShow. Only public page kinds
// can be restored, never a caller-supplied path or arbitrary query fields.
const QQ_PAGES = ['exams', 'examReport', 'phonologyFilter', 'concepts', 'dialectAtlas', 'search'];

export function nativePageShareMessage(message) {
  if (!('isQQMiniProgram' in platform && platform.isQQMiniProgram())) return message;
  const [route, query] = message.path.split('?');
  const kind = QQ_PAGES.find((key) => ROUTES[key] === route);
  if (!kind) return message;
  return { ...message, query: `box_share=${kind}${query ? `&${query}` : ''}` };
}

function qqPageParams(kind, query) {
  if (kind === 'examReport') return validExamShareId(query.id) ? { id: query.id } : null;
  if (kind === 'exams') return {};
  if (kind === 'dialectAtlas') {
    return mapShareParams({ layer: query.layer, place: readLocalParam(query.place) });
  }
  if (kind === 'concepts') {
    const message = publicPageShareMessage(ROUTES.concepts, {
      source_id: query.source_id, mode: query.mode, q: readLocalParam(query.q),
    });
    return Object.fromEntries(routeParams(message.path, ROUTES.concepts) || []);
  }
  if (kind === 'search') {
    const params = {};
    if (SEARCH_MODES.has(query.mode)) params.mode = query.mode;
    if (params.mode === 'sound' && query.sound_scope === 'cross_accent') {
      params.sound_scope = 'cross_accent';
    }
    if (query.sharedKeyword) {
      params.sharedKeyword = readLocalParam(query.sharedKeyword).slice(0, 120);
    }
    const filters = readPublicSearchFilters(query.filters);
    if (Object.keys(filters).length) params.filters = JSON.stringify(filters);
    return params;
  }
  if (kind === 'phonologyFilter') {
    const { tool, quiz } = query;
    const dialect = readLocalParam(query.dialect);
    if (!['pinyin', 'sounds', 'quiz'].includes(tool)) return null;
    if (dialect && !STABLE_DIALECT.test(dialect)) return null;
    if (tool !== 'quiz') return { dialect, tool };
    if (!dialect || !/^[A-Za-z0-9_.-]{1,80}$/.test(quiz || '')) return null;
    return { dialect, tool, quiz };
  }
  return null;
}

export function openQQSharedContent(query) {
  const routes = {
    entry: ROUTES.entryDetail,
    recording: ROUTES.recordingDetail,
    collection: ROUTES.collectionDetail,
  };
  const kind = query?.box_share;
  const isPage = QQ_PAGES.includes(kind);
  if (!isPage && !Object.prototype.hasOwnProperty.call(routes, kind)) return;
  const route = isPage ? ROUTES[kind] : routes[kind];
  if (!route) return;
  const id = positiveId(query.id);
  let params = { id };
  if (isPage) {
    params = qqPageParams(kind, query);
    if (!params) return;
  } else if (kind === 'collection' && query.id == null) {
    // Rebuild the same allowlisted public target, never forward calculator input.
    const target = officialCollectionTarget({
      topicId: query.topic_id,
      preset: query.preset,
      dialect: query.dialect,
      mode: query.mode,
      kinshipResult: { code: query.concept },
    });
    if (!target) return;
    params = target.params;
  } else if (!id) return;
  const pages = getCurrentPages();
  const current = pages[pages.length - 1];
  if (kind === 'entry') {
    const reading = positiveId(query.reading);
    if (reading) params.reading = reading;
    const sense = positiveId(query.sense);
    if (sense) params.sense = sense;
    if (String(query.basis) === '1') params.basis = '1';
  }
  if (kind === 'recording' && query.share_kind === 'recording') params.share_kind = 'recording';
  const sameTarget = current?.route === route.slice(1)
    && Object.entries(params).every(([key, value]) => String(current.options?.[key]) === value);
  if (sameTarget) return;
  openPage(route, params, { reset: !pages.length });
}

export function syncContentShareMenu(page, shareable) {
  if (!platform.canUseNativeMiniProgramShare()) return;
  const pages = getCurrentPages();
  const owner = pages[pages.length - 1]?.$vm;
  if (owner !== page && owner?.$refs?.detailBody !== page) return;
  if (!shareable) uni.hideShareMenu({ fail() {} });
  else if (platform.isQQMiniProgram()) uni.showShareMenu({ fail() {} });
  else showWechatShareMenu();
}
