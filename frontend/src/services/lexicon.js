import request from '@/utils/request';
import { goCollectionDetail, openPage } from '@/services/navigation';
import { ROUTES } from '@/routers/pages';
import { primaryAccent } from '@/utils/readingPreference';

export const LEXICON_ROUTE = ROUTES.concepts;
export const CONCEPT_ROUTE = ROUTES.conceptDetail;

const readOptions = { loading: false };

const read = (path, data = {}) => request.get(path, data, true, readOptions);

function soundPreviewParams() {
  const preferred = primaryAccent()?.id;
  return {
    audio_previews: 1,
    ...(preferred ? { preferred_dialect_id: preferred } : {}),
  };
}

export const searchConcepts = (params) => read('/lexicon/concepts/', {
  ...params, ...soundPreviewParams(),
});
export const validConceptCode = (code) => typeof code === 'string' && /^[A-Za-z0-9_-]{1,80}$/.test(code);
export const getConceptByCode = (code) => read(`/lexicon/concepts/by-code/${encodeURIComponent(code)}/`);
export const getConcept = (id) => read(`/lexicon/concepts/${id}/`);
export const listExpressions = (id, page) => read(`/concepts/${id}/expressions/`, { page });
export const listWrittenForms = (writing, params = {}) => read('/lexicon/forms/', {
  writing, ...params,
});
export const openWrittenForm = (writing, {
  entry, reading, familyReading, concept, point, dialect, basis, fromConcept, fromList,
} = {}) => (
  openPage(ROUTES.writtenForm, {
    writing,
    entry,
    reading,
    family_reading: familyReading,
    concept,
    point,
    dialect,
    from_concept: fromConcept,
    ...(basis ? { basis: 1 } : {}),
  }, fromList ? { fromList: true } : undefined)
);
export const compareConceptRegions = (id, region = '') => (
  read(`/concepts/${id}/compare/`, region ? { region } : {})
);
export const getDialectAtlas = ({
  layer = 'dialect', concept, dialectId, dialectScope = 'subtree', reference = false,
} = {}) => read('/lexicon/atlas/', {
  layer,
  ...(reference ? { reference: 1 } : {}),
  ...(concept ? { concept } : {}),
  ...(dialectId ? { dialect_id: dialectId, dialect_scope: dialectScope } : {}),
});
export const listRecommendations = (id) => read(`/concepts/${id}/recommendations/`);
export const getLexiconReader = (params) => read('/lexicon/reader/', params);
export const indexReaderItems = (items) => Object.fromEntries(
  (items || []).map((item) => [item.id, item]),
);
export const getEntryRelations = (id, page) => read(`/entries/${id}/relations/`, { page });
export const listLexiconSources = (page) => read('/lexicon/sources/', { page });
export const getLexiconSource = (id, params) => read(`/lexicon/sources/${id}/`, params);
export const listLexiconTopics = (page, params = {}) => read('/lexicon/topics/', {
  page, ...params, ...(String(params.shelf) === '1' ? soundPreviewParams() : {}),
});
export const getLexiconTopic = (id, page, q = '', dialect = '') => read(`/lexicon/topics/${id}/`, {
  page,
  ...soundPreviewParams(),
  ...(page === 1 ? { shelf: 1 } : {}),
  ...(q ? { q } : {}),
  ...(dialect ? { dialect } : {}),
});

export const openConcept = (id, code) => {
  const params = validConceptCode(code) ? { code } : { id };
  return openPage(CONCEPT_ROUTE, params);
};
export const openLexiconSource = (sourceId) => openPage(LEXICON_ROUTE, { source_id: sourceId });
export const openLexiconTopics = (options = {}) => openPage(ROUTES.collections, { shelf: 'official' }, options);
export const openLexiconTopic = (topicId, options = {}) => (
  goCollectionDetail({ topic_id: topicId }, options)
);
export const openLexiconAtlas = () => openPage(ROUTES.dialectAtlas);
