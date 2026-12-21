import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';

import {
  closeDetailPane, layoutState, PANEL_PATHS, presentDetail, registerPaneFrame,
  removePaneFrame, resizeLayout, setLayoutMode, shouldSplit, updateReadingSelection,
} from '@/services/layoutState';

describe('折叠屏阅读布局', () => {
  beforeEach(() => {
    globalThis.uni = { setStorageSync: vi.fn() };
    globalThis.getCurrentPages = vi.fn(() => []);
    setLayoutMode('auto');
  });

  it('waits for room for both columns and keeps the reading when refolding', () => {
    layoutState.masterState = { query: '行' };
    [390, 560, 640, 680, 767, 768, 840, 390].forEach((width) => {
      resizeLayout(width);
      expect(layoutState.isSplitView).toBe(width >= 768);
      expect(layoutState.masterState.query).toBe('行');
    });
    expect(shouldSplit(679, 'split')).toBe(false);
    expect(shouldSplit(680, 'split')).toBe(true);
  });

  it('replaces a sibling inside the detail pane and returns to the prior reading once', () => {
    resizeLayout(840);
    const frame = registerPaneFrame('search');
    frame.currentUrl = ''; // simulate the synchronous mini-program Back path
    try {
      expect(presentDetail(PANEL_PATHS.word, { writing: '行', reading: 1 })).toBe(true);
      const { token } = frame.detailTarget;
      expect(updateReadingSelection(PANEL_PATHS.word, { reading: 2, writing: '无', extra: 3 })).toBe(true);
      expect(frame.detailTarget.token).toBe(token);
      expect(frame.detailTarget.params).toEqual({ writing: '行', reading: '2' });
      const options = { replace: true, sibling: true };
      expect(presentDetail(PANEL_PATHS.entry, { id: 4 }, options)).toBe(false);
      expect(presentDetail(PANEL_PATHS.word, { writing: '甲禾' }, options)).toBe(true);
      expect(frame.level).toBe(1);
      expect(frame.detailTarget.params).toEqual({ writing: '甲禾' });
      expect(presentDetail(PANEL_PATHS.entry, { id: 4 })).toBe(true);
      expect(presentDetail(PANEL_PATHS.entry, { id: 5 }, options)).toBe(true);
      expect(frame.level).toBe(2);
      expect(frame.detailTarget.params.id).toBe('5');
      window.history.replaceState({}, '', window.location.href);
      closeDetailPane(frame);
      expect(frame.detailTarget.params).toEqual({ writing: '甲禾' });
      window.history.replaceState({}, '', window.location.href);
      closeDetailPane(frame);
      expect(frame.detailTarget).toBeNull();
    } finally {
      removePaneFrame(frame);
    }
  });

  it('overrides auto at usable widths without crushing the cover display', () => {
    resizeLayout(680);
    expect(layoutState.isSplitView).toBe(false);
    setLayoutMode('split');
    expect(layoutState.isSplitView).toBe(true);
    expect(uni.setStorageSync).toHaveBeenLastCalledWith('ui_reading_layout', 'split');
    resizeLayout(390);
    expect(layoutState.isSplitView).toBe(false);
    resizeLayout(720);
    expect(layoutState.isSplitView).toBe(true);
    setLayoutMode('single');
    resizeLayout(1220);
    expect(layoutState.isSplitView).toBe(false);
    setLayoutMode('auto');
    expect(layoutState.isSplitView).toBe(true);
  });
});
