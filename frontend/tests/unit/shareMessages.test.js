import {
  describe, expect, it, vi,
} from 'vitest';
import shareMessages from '@/services/shareMessages';

const { currentPageShareMessage } = vi.hoisted(() => ({
  currentPageShareMessage: vi.fn(),
}));

vi.mock('@/services/contentShare', () => ({
  currentPageShareMessage,
}));
vi.mock('@/services/productProfile', () => ({
  currentProductName: () => '测试站',
}));

describe('global WeChat share hooks', () => {
  it('shares the resolved current page to AppMessage and Timeline', () => {
    currentPageShareMessage.mockReturnValue({
      title: '词条｜测试词',
      path: '/pages/entries/details?id=12',
      query: 'id=12',
    });

    expect(shareMessages.onShareAppMessage()).toMatchObject({
      title: '词条｜测试词',
      path: '/pages/entries/details?id=12',
      imageUrl: '/static/share-cover.png',
    });
    expect(shareMessages.onShareTimeline()).toMatchObject({
      title: '词条｜测试词',
      path: '/pages/entries/details?id=12',
      query: 'id=12',
      imageUrl: '/static/share-cover.png',
    });
  });

  it('uses the station brand and homepage for an unshareable page', () => {
    currentPageShareMessage.mockReturnValue({ title: '测试站', path: '/pages/index' });
    expect(shareMessages.onShareAppMessage()).toMatchObject({
      title: '测试站', path: '/pages/index',
    });
    expect(shareMessages.onShareTimeline()).toMatchObject({
      title: expect.stringContaining('测试站'),
      path: '/pages/index',
      query: '',
    });
  });
});
