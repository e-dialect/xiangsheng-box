import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';

import {
  closeDetailPane, detailQuery, layoutState, PANEL_PATHS, presentDetail, registerPaneFrame,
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
    [390, 430, 599, 600, 639, 640, 712, 840, 1440, 390].forEach((width) => {
      resizeLayout(width);
      expect(layoutState.isSplitView).toBe(width >= 640);
      expect(layoutState.masterState.query).toBe('行');
    });
    expect(shouldSplit(599, 'split')).toBe(false);
    expect(shouldSplit(600, 'split')).toBe(true);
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

  it.each([
    ['conceptsIndex', { q: '月亮', source_id: '8' }],
    ['voiceLookup', { mode: 'text', accent: 'sample' }],
    ['exams', {}],
    ['synthesizer', { accent: 'sample' }],
    ['sounds', { tool: 'pinyin' }],
    ['collection', { preset: 'kinship', mode: 'calculator' }],
  ])('opens %s from the master without a search-only flag', (key, params) => {
    resizeLayout(712);
    const frame = registerPaneFrame('search');
    frame.currentUrl = '';
    try {
      expect(presentDetail(PANEL_PATHS[key], { ...params, private_note: 'ignored' })).toBe(true);
      expect(frame.detailTarget.params).toEqual(params);
      expect(detailQuery(frame.detailTarget).detail).toBe(key);
    } finally {
      removePaneFrame(frame);
    }
  });

  it('keeps account panes and local draft identifiers out of the public query', () => {
    resizeLayout(712);
    const frame = registerPaneFrame('me');
    frame.currentUrl = '';
    try {
      ['contributions', 'bookmarks', 'drafts', 'collections'].forEach((key) => {
        expect(presentDetail(PANEL_PATHS[key], { mine: true })).toBe(true);
        expect(detailQuery(frame.detailTarget)).toEqual({});
      });
      expect(presentDetail(PANEL_PATHS.record, { tab: 'record', draft_id: 'local' })).toBe(false);
    } finally {
      removePaneFrame(frame);
    }
  });

  it.each([
    ['conceptsIndex', {}],
    ['characters', {}],
    ['sounds', { tool: 'pinyin' }],
    ['accents', { tab: 'quiz' }],
    ['accents', {}], // the quiz may have been started inside the comparison page
    ['exams', {}],
    ['synthesizer', {}],
    ['voiceLookup', {}],
    ['collection', { preset: 'kinship', mode: 'calculator' }],
  ])('keeps a running standalone %s tool mounted on unfold', (key, options) => {
    resizeLayout(390);
    const current = { route: PANEL_PATHS[key].slice(1), options };
    globalThis.getCurrentPages = () => [current];
    uni.redirectTo = vi.fn();
    uni.navigateBack = vi.fn();
    resizeLayout(712);
    expect(layoutState.isSplitView).toBe(true);
    expect(uni.redirectTo).not.toHaveBeenCalled();
    expect(uni.navigateBack).not.toHaveBeenCalled();
  });

  it('overrides auto at usable widths without crushing the cover display', () => {
    resizeLayout(620);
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
