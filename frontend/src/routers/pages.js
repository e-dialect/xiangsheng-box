// 与 pages.json 的主包、分包顺序对应。URL 同时用于网页、小程序和分栏详情。
export const ROUTES = Object.freeze({
  home: '/pages/index',
  search: '/pages/search',
  entryDetail: '/pages/entries/details',
  collections: '/pages/collections/index',
  collectionDetail: '/pages/collections/details',
  mine: '/pages/users/me',
  onboarding: '/pages/users/onboarding',
  recommendFollow: '/pages/users/recommend-follow',
  userDetail: '/pages/users/details',
  contributionHistory: '/pages/users/contributions',
  entryBookmarks: '/pages/users/bookmarks',
  notFound: '/pages/error/not-found',
  themeCenter: '/pages/users/theme-center',
  themeDress: '/pages/users/theme-dress',
  themeAcquire: '/pages/users/theme-acquire',
  themeMember: '/pages/users/theme-member',
  themeEvent: '/pages/users/theme-event',

  // pages/media
  media: '/pages/media/index',

  // pages/circles
  circleList: '/pages/circles/index',
  circleDetail: '/pages/circles/details',

  // pages/users/settings
  appearanceSettings: '/pages/users/settings/appearance',
  userInformation: '/pages/users/settings/information',
  userUsername: '/pages/users/settings/username',
  userNickname: '/pages/users/settings/nickname',
  userEmail: '/pages/users/settings/email',
  userPassword: '/pages/users/settings/password',
  userPhone: '/pages/users/settings/telephone',

  // pages/articles
  articles: '/pages/articles/index',
  articleDetail: '/pages/articles/details',

  // pages/incentives
  rewards: '/pages/incentives/rewards',
  records: '/pages/incentives/records',

  // pages/login
  login: '/pages/login/login',
  wechatConfirm: '/pages/login/wechat-confirm',
  loginRegister: '/pages/login/register',
  loginWechatRegister: '/pages/login/register/wechat',
  loginForget: '/pages/login/forget',

  // pages/phonology
  characterReadings: '/pages/phonology/characters',
  phonologyFilter: '/pages/phonology/filter',
  voiceLookup: '/pages/phonology/voice-lookup',
  accents: '/pages/phonology/accents',
  synthesizer: '/pages/phonology/synthesizer',

  // pages/exams
  exams: '/pages/exams/index',
  examReport: '/pages/exams/report',
  examCertificate: '/pages/exams/certificate',

  // pages/concepts
  concepts: '/pages/concepts/index',
  conceptDetail: '/pages/concepts/details',
  writtenForm: '/pages/concepts/word',
  dialectAtlas: '/pages/concepts/atlas',

  // pages/recordings
  contributionHub: '/pages/recordings/index',
  record: '/pages/recordings/create',
  recordingDetail: '/pages/recordings/details',
  recordingDrafts: '/pages/recordings/drafts',

  // pages/mails
  mails: '/pages/mails/index',
  mailDetail: '/pages/mails/details',
  mailSend: '/pages/mails/send',

  // pages/curation
  curationWorkbench: '/pages/curation/index',
  suggestionReview: '/pages/curation/suggestions',
  entryReview: '/pages/curation/entry-review',
  curationActionDetail: '/pages/curation/action-detail',
  signalReview: '/pages/curation/signals',
  curatorApplication: '/pages/curation/apply',
});

export const PANEL_PATHS = Object.freeze({
  characters: ROUTES.characterReadings,
  sounds: ROUTES.phonologyFilter,
  accents: ROUTES.accents,
  entry: ROUTES.entryDetail,
  concept: ROUTES.conceptDetail,
  word: ROUTES.writtenForm,
  collection: ROUTES.collectionDetail,
  recording: ROUTES.recordingDetail,
  article: ROUTES.articleDetail,
  record: ROUTES.record,
  conceptsIndex: ROUTES.concepts,
  voiceLookup: ROUTES.voiceLookup,
  synthesizer: ROUTES.synthesizer,
  exams: ROUTES.exams,
  contributions: ROUTES.contributionHistory,
  bookmarks: ROUTES.entryBookmarks,
  drafts: ROUTES.recordingDrafts,
  collections: ROUTES.collections,
});

export function registeredPagePaths(catalog) {
  return [
    ...catalog.pages.map(({ path }) => `/${path}`),
    ...(catalog.subPackages || []).flatMap(({ root, pages }) => pages.map(({ path }) => `/${root}/${path}`)),
  ];
}
