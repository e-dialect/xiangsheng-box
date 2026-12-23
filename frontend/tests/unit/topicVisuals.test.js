import { readFileSync } from 'fs';
import { resolve } from 'path';
import { describe, expect, it } from 'vitest';
import { TOPIC_TONES, resolveTopicVisual } from '@/components/collections/topicVisuals';

function loadTDesignIcons() {
  const css = readFileSync(
    resolve(process.cwd(), 'node_modules/@tdesign/uniapp/dist/icon/icon.css'),
    'utf8',
  );
  return new Set(
    [...css.matchAll(/\.t-icon-([a-z0-9-]+):{1,2}before\b/giu)].map((match) => match[1]),
  );
}

describe('topicVisuals', () => {
  it('defines light and dark semantic color tokens for all 8 traditional tones', () => {
    const tokens = readFileSync(
      resolve(process.cwd(), 'src/styles/tokens.scss'),
      'utf8',
    );
    const lightBlock = tokens.split('@mixin dark-color-tokens')[0];
    const darkBlock = tokens.split('@mixin dark-color-tokens')[1].split('@mixin typography-bridge')[0];

    TOPIC_TONES.forEach((tone) => {
      expect(lightBlock).toContain(`--topic-tone-${tone}-ink:`);
      expect(lightBlock).toContain(`--topic-tone-${tone}-bg:`);
      expect(darkBlock).toContain(`--topic-tone-${tone}-ink:`);
      expect(darkBlock).toContain(`--topic-tone-${tone}-bg:`);
    });
  });

  it('uses only real icon names present in @tdesign/uniapp icon.css', () => {
    const validIcons = loadTDesignIcons();
    const source = readFileSync(
      resolve(process.cwd(), 'src/components/collections/topicVisuals.js'),
      'utf8',
    );
    const iconNames = [...new Set(
      [...source.matchAll(/icon:\s*'([a-z0-9-]+)'/gu)].map((match) => match[1]),
    )];
    expect(iconNames.length).toBeGreaterThanOrEqual(20);
    iconNames.forEach((name) => {
      expect(validIcons.has(name), `missing icon: ${name}`).toBe(true);
    });
  });

  it('resolves kinship presentation and daily-expressions preset first', () => {
    expect(resolveTopicVisual({
      slug: 'official-family',
      title: '亲属关系',
      presentation: { kind: 'kinship' },
    })).toEqual({ icon: 'usergroup', tone: 'kin', themed: true });

    expect(resolveTopicVisual({
      preset: 'daily-expressions',
      title: '日常短语',
    })).toEqual({ icon: 'chat-bubble-smile', tone: 'food', themed: true });
  });

  it.each([
    [{ slug: 'official-sky', title: '天文' }, 'cloudy-sunny', 'sky'],
    [{ slug: 'official-stars', title: '星体' }, 'star', 'sky'],
    [{ slug: 'official-geography', title: '地理' }, 'earth', 'earth'],
    [{ slug: 'official-time', title: '时令' }, 'calendar', 'time'],
    [{ slug: 'official-flora', title: '植物' }, 'forest', 'flora'],
    [{ slug: 'official-fauna', title: '动物' }, 'cat', 'fauna'],
    [{ slug: 'hinghwa-kinship', title: '亲属' }, 'usergroup', 'kin'],
    [{ slug: 'official-body', title: '身体' }, 'heart', 'kin'],
    [{ slug: 'official-food', title: '饮食' }, 'noodle', 'food'],
    [{ slug: 'official-clothing', title: '服饰' }, 'palette', 'craft'],
    [{ slug: 'official-housing', title: '宫室' }, 'houses', 'earth'],
    [{ slug: 'official-tools', title: '器用' }, 'tools', 'craft'],
    [{ slug: 'official-farming', title: '农事' }, 'corn', 'flora'],
    [{ slug: 'official-commerce', title: '工商' }, 'shop', 'food'],
    [{ slug: 'official-education', title: '文教' }, 'education', 'craft'],
    [{ slug: 'official-sports', title: '文体' }, 'gamepad', 'time'],
    [{ slug: 'official-customs', title: '民俗' }, 'gift', 'kin'],
    [{ slug: 'official-actions', title: '动作' }, 'activity', 'fauna'],
    [{ slug: 'official-properties', title: '性质' }, 'adjustment', 'sky'],
    [{ slug: 'official-pronouns', title: '代词虚词' }, 'quote', 'time'],
  ])('maps official slug %o to %s (%s)', (box, icon, tone) => {
    expect(resolveTopicVisual(box)).toEqual({ icon, tone, themed: true });
  });

  it('falls back to Chinese title keywords and official slug fallback', () => {
    expect(resolveTopicVisual({ slug: 'official-misc-01', title: '天文气象' }))
      .toEqual({ icon: 'cloudy-sunny', tone: 'sky', themed: true });
    expect(resolveTopicVisual({ slug: 'official-misc-02', title: '综合选辑' }))
      .toEqual({ icon: 'folder-open', tone: 'craft', themed: true });
    expect(resolveTopicVisual({ title: '农事耕作' }))
      .toEqual({ icon: 'corn', tone: 'flora', themed: true });
    expect(resolveTopicVisual({ title: '节气历法' }))
      .toEqual({ icon: 'calendar', tone: 'time', themed: true });
  });

  it('keeps pure user custom collections plain and unthemed', () => {
    expect(resolveTopicVisual({ title: '天文私集', is_public: false }))
      .toEqual({ icon: 'folder', tone: '', themed: false });
    expect(resolveTopicVisual({ title: '我家菜单', is_public: true }))
      .toEqual({ icon: 'folder', tone: '', themed: false });
    expect(resolveTopicVisual({ title: '饮食收藏', owner: 42 }))
      .toEqual({ icon: 'folder', tone: '', themed: false });
    expect(resolveTopicVisual({ title: '示例集盒' }))
      .toEqual({ icon: 'folder-open', tone: '', themed: false });
  });

  it('keeps modified components free of hex color literals', () => {
    const files = [
      'src/pages/search/components/DelightBentoGrid.vue',
      'src/components/DailyEntry.vue',
      'src/components/collections/CollectionBoxCard.vue',
      'src/components/collections/CollectionHeaderCard.vue',
      'src/components/SenseExamples.vue',
      'src/pages/concepts/word.vue',
    ];
    files.forEach((rel) => {
      const content = readFileSync(resolve(process.cwd(), rel), 'utf8');
      expect(content, `${rel} should not contain hex colors`).not.toMatch(/#[0-9a-f]{3,8}\b/iu);
    });
  });
});
