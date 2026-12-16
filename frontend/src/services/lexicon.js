import request from '@/utils/request';
import { openPage, ROUTES } from '@/services/navigation';

export const LEXICON_ROUTE = '/pages/concepts/index';
export const CONCEPT_ROUTE = '/pages/concepts/details';

const readOptions = { loading: false };

const read = (path, data = {}) => request.get(path, data, true, readOptions);

export const searchConcepts = (params) => read('/lexicon/concepts/', params);
export const validConceptCode = (code) => typeof code === 'string' && /^[A-Za-z0-9_-]{1,80}$/.test(code);
export const getConceptByCode = (code) => read(`/lexicon/concepts/by-code/${encodeURIComponent(code)}/`);
export const getConcept = (id) => read(`/lexicon/concepts/${id}/`);
export const listExpressions = (id, page) => read(`/concepts/${id}/expressions/`, { page });
export const listWrittenForms = (writing, params = {}) => read('/lexicon/forms/', {
  writing, ...params,
});
export const openWrittenForm = (writing, {
  entry, reading, concept, point,
} = {}) => (
  openPage(ROUTES.writtenForm, {
    writing, entry, reading, concept, point,
  })
);
export const compareConceptRegions = (id, region = '') => (
  read(`/concepts/${id}/compare/`, region ? { region } : {})
);
export const getDialectAtlas = ({ layer = 'dialect', concept } = {}) => read('/lexicon/atlas/', {
  layer, ...(concept ? { concept } : {}),
});
export const listRecommendations = (id) => read(`/concepts/${id}/recommendations/`);
export const getLexiconReader = (params) => read('/lexicon/reader/', params);
export const indexReaderItems = (items) => Object.fromEntries(
  (items || []).map((item) => [item.id, item]),
);
export const getEntryRelations = (id, page) => read(`/entries/${id}/relations/`, { page });
export const listLexiconSources = (page) => read('/lexicon/sources/', { page });
export const getLexiconSource = (id, params) => read(`/lexicon/sources/${id}/`, params);
export const listLexiconTopics = (page, params = {}) => read('/lexicon/topics/', { page, ...params });
export const getLexiconTopic = (id, page, q = '') => read(`/lexicon/topics/${id}/`, { page, ...(q ? { q } : {}) });

export const openConcept = (id, code) => {
  const params = validConceptCode(code) ? { code } : { id };
  return openPage(CONCEPT_ROUTE, params);
};
export const openLexiconSource = (sourceId) => openPage(LEXICON_ROUTE, { source_id: sourceId });
export const openLexiconTopics = (options = {}) => openPage(LEXICON_ROUTE, { mode: 'topics' }, options);
export const openLexiconTopic = (topicId, options = {}) => (
  openPage(LEXICON_ROUTE, { topic_id: topicId }, options)
);
export const openLexiconAtlas = () => openPage(ROUTES.dialectAtlas);
