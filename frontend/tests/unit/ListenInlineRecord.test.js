import { flushPromises } from '@vue/test-utils';
import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';
import { listenRecordingTarget } from '@/services/listenFeed';
import {
  closeDetailPane, detailQuery, PANEL_PATHS, presentDetail, registerPaneFrame, removePaneFrame,
  resizeLayout, setLayoutMode,
} from '@/services/layoutState';

const member = {
  id: 7,
  user: { id: 7, primary_dialect: { id: 11, qualified_code: '闽.莆仙.仙游' } },
};
const link = {
  role: 'primary',
  status: 'accepted',
  is_current: true,
  publication_state: 'public',
  entry: { id: 21, status: 'reviewed', display_writing: '夜雨' },
};
const clip = { visibility: true, status: 'published', entry_links: [link] };

describe('a precise target on the listen feed', () => {
  it('uses the signed-in speaker’s account accent, with no borrowed pronunciation ID', () => {
    expect(listenRecordingTarget(clip, 21, member, '闽.莆仙')).toEqual({
      entry_id: 21, dialect_id: 11,
    });
  });

  it('requires an eligible word, an unambiguous public link and an available account accent', () => {
    expect(listenRecordingTarget(clip, 22, member, '闽.莆仙')).toBeNull();
    expect(listenRecordingTarget(clip, 21, { ...member, id: 8 }, '闽.莆仙')).toBeNull();
    expect(listenRecordingTarget(clip, 21, { id: 7, user: { id: 7 } }, '闽.莆仙')).toBeNull();
    expect(listenRecordingTarget(clip, 21, member, '闽.闽南')).toBeNull();
    expect(listenRecordingTarget({ ...clip, status: 'withdrawn' }, 21, member, '')).toBeNull();
    expect(listenRecordingTarget({ ...clip, entry_links: [link, link] }, 21, member, '')).toBeNull();
    expect(listenRecordingTarget({
      ...clip, entry_links: [{ ...link, publication_state: 'private' }],
    }, 21, member, '')).toBeNull();
    expect(listenRecordingTarget({
      ...clip, entry_links: [{ ...link, entry: { ...link.entry, status: 'draft' } }],
    }, 21, member, '')).toBeNull();
  });
});

describe('a dedicated inline recording inside the listen workspace', () => {
  const params = { entry_id: 21, dialect_id: 11 };
  const options = { inlineRecord: true };
  beforeEach(() => {
    globalThis.uni = { setStorageSync: vi.fn() };
    globalThis.getCurrentPages = vi.fn(() => []);
    setLayoutMode('auto');
    window.history.replaceState({}, '', '/');
    resizeLayout(390);
  });

  it('does not expose the presentation or preferred accent in the current URL', async () => {
    const frame = registerPaneFrame('listen');
    frame.currentUrl = ''; // exercise synchronous close; Chromium covers real history
    window.history.replaceState({}, '', '/');
    try {
      expect(presentDetail(PANEL_PATHS.record, params)).toBe(false);
      expect(presentDetail(PANEL_PATHS.record, params, options)).toBe(true);
      expect(frame.detailTarget.inlineRecord).toBe(true);
      expect(detailQuery(frame.detailTarget)).toEqual({});
      const drawer = frame.detailTarget;
      drawer.beforeDismiss = vi.fn().mockResolvedValueOnce(false).mockResolvedValueOnce(true);
      expect(closeDetailPane(frame)).toBe(true);
      await flushPromises();
      expect(frame.detailTarget).toBe(drawer);
      closeDetailPane(frame);
      await flushPromises();
      expect(frame.detailTarget).toBeNull();
      expect(drawer.beforeDismiss).toHaveBeenCalledTimes(2);
    } finally {
      removePaneFrame(frame);
    }
  });

  it('closes on a successful editor replacement without replacing the listen page', () => {
    const frame = registerPaneFrame('listen');
    frame.currentUrl = '';
    window.history.replaceState({}, '', '/');
    try {
      expect(presentDetail(PANEL_PATHS.record, params, options)).toBe(true);
      frame.detailTarget.beforeDismiss = vi.fn(() => false);
      expect(presentDetail(PANEL_PATHS.recording, { id: 30 }, { replace: true })).toBe(true);
      expect(frame.detailTarget).toBeNull();
    } finally {
      removePaneFrame(frame);
    }
  });

  it('leaves narrow search and the existing desktop drawer on the previous paths', () => {
    const frame = registerPaneFrame('search');
    frame.currentUrl = '';
    try {
      expect(presentDetail(PANEL_PATHS.record, params, options)).toBe(false);
      resizeLayout(840);
      expect(presentDetail(PANEL_PATHS.record, params)).toBe(true);
      expect(frame.detailTarget.inlineRecord).toBeUndefined();
      expect(detailQuery(frame.detailTarget)).toEqual({
        detail: 'record', detail_entry_id: '21', detail_dialect_id: '11',
      });
      expect(presentDetail(PANEL_PATHS.recording, { id: 30 }, { replace: true })).toBe(false);
    } finally {
      removePaneFrame(frame);
    }
  });
});
