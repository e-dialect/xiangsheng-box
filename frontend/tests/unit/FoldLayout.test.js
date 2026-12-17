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

  it('can unfold under 768 CSS pixels and return to the same selection', () => {
    layoutState.masterState = { query: '行' };
    [390, 640, 680, 390].forEach((width) => {
      resizeLayout(width);
      expect(layoutState.isSplitView).toBe(width !== 390);
      expect(layoutState.masterState.query).toBe('行');
    });
    expect(shouldSplit(560)).toBe(true);
    expect(shouldSplit(559)).toBe(false);
  });

  it('replaces a sibling inside the detail pane and returns to the prior reading once', () => {
    resizeLayout(660);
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
    resizeLayout(518);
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
