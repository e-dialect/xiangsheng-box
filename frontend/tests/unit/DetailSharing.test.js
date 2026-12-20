import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';
import { canUseNativeMiniProgramShare, isQQMiniProgram } from '@/services/platform';
import { ROUTES } from '@/services/navigation';
import EntryDetails from '@/components/details/EntryDetailBody.vue';
import RecordingDetails from '@/components/details/RecordingDetailBody.vue';
import CollectionDetails from '@/components/details/CollectionDetailBody.vue';

vi.mock('@/services/platform', async (importOriginal) => ({
  ...await importOriginal(),
  canUseNativeMiniProgramShare: vi.fn(() => false),
  isQQMiniProgram: vi.fn(() => false),
}));

function detailMessage(page, state) {
  if (page === EntryDetails) {
    const selectedEntryShare = page.computed.selectedEntryShare.call(state);
    return page.computed.shareMessage.call({ ...state, selectedEntryShare });
  }
  return page.computed.shareMessage.call(state);
}

const cases = [
  ['entry', EntryDetails, 'entry', ROUTES.entryDetail],
  ['recording', RecordingDetails, 'recording', ROUTES.recordingDetail],
  ['collection', CollectionDetails, 'box', ROUTES.collectionDetail],
];

describe.each(cases)('%s native sharing', (name, page, field, route) => {
  beforeEach(() => {
    vi.clearAllMocks();
    isQQMiniProgram.mockReturnValue(false);
  });

  it('uses native sharing on supported mini-program targets and link sharing on H5', () => {
    canUseNativeMiniProgramShare.mockReturnValue(true);
    expect(page.computed.shareType()).toBe('share');
    canUseNativeMiniProgramShare.mockReturnValue(false);
    expect(page.computed.shareType()).toBe('');
  });

  it('returns the public detail destination from the native share callback', () => {
    const shareMessage = detailMessage(page, {
      id: '42',
      [field]: {
        id: 42, visibility: true, is_public: true, summary: '走路', original_gloss: '走路',
      },
      loading: false,
    });
    expect(page.methods.shareAppMessage.call({ shareMessage })).toMatchObject({
      path: `${route}?id=42`,
    });
  });

  it('keeps private content out of native share payloads', () => {
    const shareMessage = detailMessage(page, {
      id: '42',
      [field]: { id: 42, visibility: false, is_public: false },
      loading: false,
    });
    expect(shareMessage).toBeNull();
    expect(page.methods.shareAppMessage.call({ shareMessage }).path).toBe(ROUTES.home);
  });

  it('returns the QQ launch query for the public detail', () => {
    isQQMiniProgram.mockReturnValue(true);
    const shareMessage = detailMessage(page, {
      id: '42',
      [field]: {
        id: 42, visibility: true, is_public: true, summary: '走路', original_gloss: '走路',
      },
      loading: false,
    });
    const payload = page.methods.shareAppMessage.call({ shareMessage });
    expect(payload).toMatchObject({ query: `box_share=${name}&id=42` });
    expect(payload).not.toHaveProperty('path');
    expect(page.methods.shareAppMessage.call({ shareMessage: null })).not.toHaveProperty('query');
  });
});

it('shares the selected reviewed reading and sense only after loading succeeds', () => {
  isQQMiniProgram.mockReturnValue(false);
  const state = {
    entry: {
      id: 42,
      visibility: true,
      pronunciation_variants: [{ id: 5, status: 'reviewed' }],
      senses: [{ id: 6, status: 'reviewed', gloss: '示例义' }],
    },
    shareReadingId: 5,
    selectedSense: { id: 6 },
  };
  const shareMessage = detailMessage(EntryDetails, state);
  expect(EntryDetails.methods.shareAppMessage.call({ shareMessage })).toMatchObject({
    path: `${ROUTES.entryDetail}?id=42&reading=5&sense=6`,
  });
  expect(detailMessage(EntryDetails, { ...state, loading: true })).toBeNull();
  expect(detailMessage(EntryDetails, { ...state, errorMessage: '加载失败' })).toBeNull();
});

describe('recording share destinations', () => {
  const recording = {
    id: 42, status: 'published', visibility: true, original_gloss: '示例',
  };

  it('carries the recording marker through direct, timeline and QQ shares', () => {
    const shareMessage = detailMessage(RecordingDetails, { id: '42', recording });
    const { shareAppMessage, shareTimeline } = RecordingDetails.methods;
    isQQMiniProgram.mockReturnValue(false);
    expect(shareAppMessage.call({ shareMessage }).path)
      .toBe(`${ROUTES.recordingDetail}?id=42&share_kind=recording`);
    expect(shareTimeline.call({ shareMessage }).query).toBe('id=42&share_kind=recording');
    isQQMiniProgram.mockReturnValue(true);
    expect(shareAppMessage.call({ shareMessage }).query)
      .toBe('box_share=recording&id=42&share_kind=recording');
  });

  it.each([
    {}, { id: '43' }, { id: '42', loading: true }, { id: '42', error: 'offline' },
  ])('blocks unresolved or stale recording details %j', (route) => {
    expect(detailMessage(RecordingDetails, { ...route, recording })).toBeNull();
  });
});
