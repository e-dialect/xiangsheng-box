import { mount } from '@vue/test-utils';
import QuickAppearance from '@/components/QuickAppearance.vue';
import {
  beforeEach, describe, expect, it, vi,
} from 'vitest';

import {
  ACCENT_STORAGE_KEY,
  ACCENT_OPTIONS,
  getAccentChrome,
  accentPigment,
  colorPalette,
  customColor,
  setCustomColor,
  applyTheme,
  BUTTON_STYLE_STORAGE_KEY,
  EFFECT_STORAGE_KEY,
  GHOST_LOOK_STORAGE_KEY,
  getAccentPreference,
  getQuickAccent,
  setFontSizePreference,
  getButtonStylePreference,
  getEffectPreference,
  getGhostLookPreference,
  getMatchingStylePack,
  GHOST_LOOKS,
  paintNativeChrome,
  PRIMARY_LOOKS,
  setAccentPreference,
  setButtonStylePreference,
  setEffectPreference,
  setGhostLookPreference,
  setStylePack,
  setThemePreference,
  STYLE_PACKS,
  THEME_STORAGE_KEY,
  watchSystemTheme,
  refreshSystemTheme,
  writeAppearancePreference,
} from '@/services/theme';

function appearance(overrides = {}) {
  return {
    preference: 'system',
    fontSize: 'standard',
    resolved: 'light',
    accent: 'vermilion',
    buttonStyle: 'fill',
    primaryLook: 'fill',
    ghostLook: 'line',
    effect: 'none',
    pack: 'vermilion',
    ...overrides,
  };
}

describe('theme preference', () => {
  beforeEach(() => {
    global.uni = {
      $emit: vi.fn(),
      getStorageSync: vi.fn(),
      getSystemInfoSync: vi.fn(() => ({ theme: 'light', uniPlatform: 'mp-weixin' })),
      setStorageSync: vi.fn(),
    };
    document.documentElement.removeAttribute('data-theme');
    document.documentElement.removeAttribute('data-accent');
    document.documentElement.removeAttribute('data-button-style');
    document.documentElement.removeAttribute('data-primary-look');
    document.documentElement.removeAttribute('data-ghost-look');
    document.documentElement.removeAttribute('data-effect');
    document.documentElement.style.colorScheme = '';
    vi.clearAllMocks();
  });

  it('offers twelve primary looks, twelve ghost looks and keeps existing style packs', () => {
    expect(PRIMARY_LOOKS).toHaveLength(12);
    expect(GHOST_LOOKS).toHaveLength(12);
    expect(STYLE_PACKS[0].value).toBe('vermilion');
    expect(STYLE_PACKS.map((pack) => pack.value)).toContain('pine');
    expect(PRIMARY_LOOKS.map((item) => item.label)).toEqual(expect.arrayContaining([
      '古风',
      '热烈',
      '深沉',
      '清新',
    ]));
  });

  it('falls back to the system theme for an invalid stored value', () => {
    uni.getStorageSync.mockReturnValue('sepia');
    uni.getSystemInfoSync.mockReturnValue({ theme: 'light' });

    expect(applyTheme()).toEqual(appearance());
    expect(document.documentElement.dataset.theme).toBe('light');
    expect(document.documentElement.dataset.accent).toBe('vermilion');
    expect(document.documentElement.dataset.buttonStyle).toBe('fill');
    expect(document.documentElement.dataset.primaryLook).toBe('fill');
    expect(document.documentElement.dataset.ghostLook).toBe('line');
    expect(document.documentElement.dataset.effect).toBe('none');
  });

  it('persists and broadcasts a selected dark theme', () => {
    uni.getStorageSync.mockImplementation((key) => (key === ACCENT_STORAGE_KEY ? 'pine' : ''));
    const result = setThemePreference('dark');

    expect(result).toEqual(appearance({
      preference: 'dark',
      resolved: 'dark',
      accent: 'pine',
      pack: 'pine',
    }));
    expect(uni.setStorageSync).toHaveBeenCalledWith(THEME_STORAGE_KEY, 'dark');
    expect(uni.$emit).toHaveBeenCalledWith('theme-change', result);
    expect(document.documentElement.dataset.theme).toBe('dark');
  });

  it('preserves enlarged text across palette changes and scopes a quick accent to its outfit', () => {
    const saved = new Map();
    uni.setStorageSync.mockImplementation((key, value) => saved.set(key, value));
    uni.getStorageSync.mockImplementation((key) => saved.get(key));
    setFontSizePreference('xlarge');
    setAccentPreference('tea');
    expect(document.documentElement.dataset.fontSize).toBe('xlarge');
    expect(getQuickAccent('default')).toBe('tea');
    expect(getQuickAccent('other')).toBe('');
    expect(setFontSizePreference('invalid').fontSize).toBe('standard');
  });

  it('applies a guest selection immediately and restores it when settings reopen', async () => {
    const saved = new Map();
    uni.$on = vi.fn();
    uni.$off = vi.fn();
    uni.getStorageSync.mockImplementation((key) => saved.get(key));
    uni.setStorageSync.mockImplementation((key, value) => saved.set(key, value));
    const controls = mount(QuickAppearance);
    const choices = ['配色，陶土', '明暗，玄墨 · 绛砂', '字号，特大'];
    await Promise.all(choices.map((label) => controls
      .get(`[aria-label="${label}"]`).trigger('click')));
    expect(document.documentElement.dataset).toMatchObject({
      theme: 'dark', accent: 'clay', fontSize: 'xlarge',
    });
    controls.unmount();
    const reopened = mount(QuickAppearance);
    choices.forEach((label) => {
      expect(reopened.get(`[aria-label="${label}"]`).attributes('aria-pressed')).toBe('true');
    });
    reopened.unmount();
  });

  it('previews custom RGB and commits only a valid color, independent of login outfit', async () => {
    const saved = new Map();
    uni.$on = vi.fn();
    uni.$off = vi.fn();
    uni.getStorageSync.mockImplementation((key) => saved.get(key));
    uni.setStorageSync.mockImplementation((key, value) => saved.set(key, value));
    const wrapper = mount(QuickAppearance);
    await wrapper.get('.appearance__custom').trigger('click');
    const field = wrapper.getComponent({ name: 'BaseField' });
    const save = wrapper.getComponent({ name: 'BaseButton' });
    expect(field.props('ariaLabel')).toBe('十六进制主色');
    await field.setValue('0xabc');
    expect(save.props('disabled')).toBe(true);
    await field.setValue('#23ab67');
    expect(save.props('disabled')).toBe(false);
    await wrapper.get('slider').trigger('change', { detail: { value: 128 } });
    expect(wrapper.vm.color).toBe('#80ab67');
    expect(customColor()).toBe('');
    save.vm.$emit('click');
    expect(customColor()).toBe('#80ab67');
    expect(setCustomColor('#bad;')).toBeNull();
    expect(getQuickAccent('after-login')).toBe('custom');
    writeAppearancePreference({ accent: 'ink' });
    expect(applyTheme().accent).toBe('custom');
    const root = document.documentElement.style;
    expect(root.getPropertyValue('--accent-color')).not.toBe('');
    setAccentPreference('clay');
    expect(applyTheme().accent).toBe('clay');
    expect(root.getPropertyValue('--accent-color')).toBe('');
    expect(customColor()).toBe('#80ab67');
    wrapper.unmount();
  });

  it('distinguishes inference and keeps badge contrast even at palette extremes', () => {
    function luminance(hex) {
      const rgb = hex.match(/../gu);
      return rgb.reduce((sum, part, index) => {
        const c = Number.parseInt(part, 16) / 255;
        const channel = c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
        return sum + [0.2126, 0.7152, 0.0722][index] * channel;
      }, 0) + 0.05;
    }
    ['#000000', '#ffffff', '#ffff00', '#ababab', '#219894'].forEach((color) => {
      ['dark', 'light'].forEach((mode) => {
        const vars = colorPalette(color, mode);
        expect(vars['--reading-literary-bg']).toBe(vars['--reading-colloquial-color']);
        expect(vars['--reading-inferred-bg']).not.toBe(vars['--reading-colloquial-bg']);
        ['literary', 'colloquial', 'inferred'].forEach((type) => {
          const ratios = ['bg', 'color'].map((key) => (
            luminance(vars[`--reading-${type}-${key}`].slice(1))
          ));
          expect(Math.max(...ratios) / Math.min(...ratios)).toBeGreaterThanOrEqual(4.5);
        });
      });
    });
  });

  it('falls back to vermilion for an invalid stored accent', () => {
    uni.getStorageSync.mockImplementation((key) => {
      if (key === ACCENT_STORAGE_KEY) return 'neon';
      return '';
    });
    expect(getAccentPreference()).toBe('vermilion');
  });

  it('uses neutral windows with every pigment and preserves saved accents on startup', () => {
    ACCENT_OPTIONS.forEach(({ value }) => {
      uni.getStorageSync.mockImplementation((key) => (key === ACCENT_STORAGE_KEY ? value : ''));
      expect(getQuickAccent('default')).toBe(value);
      expect(getQuickAccent('paper')).toBe('');
      expect(getAccentChrome()).toMatchObject({
        page: '#faf9f6', nav: '#faf9f6', pageDark: '#000000', navDark: '#000000', immersive: '#000000',
      });
      expect(accentPigment()).not.toBe(getAccentChrome().nav);
      expect(applyTheme().accent).toBe(value);
    });
    const palette = colorPalette('#23ab67', 'dark');
    expect(palette).not.toHaveProperty('--page-color');
    expect(palette).not.toHaveProperty('--surface-color');
  });

  it('persists a selected accent without changing the appearance mode', () => {
    uni.getStorageSync.mockImplementation((key) => {
      if (key === THEME_STORAGE_KEY) return 'light';
      if (key === ACCENT_STORAGE_KEY) return 'pine';
      return '';
    });
    const result = setAccentPreference('tea');

    expect(result).toEqual(appearance({
      preference: 'light',
      resolved: 'light',
      accent: 'tea',
      pack: '',
    }));
    expect(uni.setStorageSync).toHaveBeenCalledWith(ACCENT_STORAGE_KEY, 'tea');
    expect(document.documentElement.dataset.accent).toBe('tea');
    expect(document.documentElement.dataset.theme).toBe('light');
  });

  it('tracks live browser changes only in system mode and resyncs on resume', () => {
    const query = { matches: false, addEventListener: vi.fn(), removeEventListener: vi.fn() };
    vi.stubGlobal('matchMedia', () => query);
    let preference = 'system';
    uni.getStorageSync.mockImplementation((key) => key === THEME_STORAGE_KEY && preference);
    const stop = watchSystemTheme();
    try {
      const update = query.addEventListener.mock.calls[0][1];
      query.matches = true;
      update();
      expect(document.documentElement.dataset.theme).toBe('dark');
      query.matches = false;
      refreshSystemTheme();
      expect(document.documentElement.dataset.theme).toBe('light');
      preference = 'light';
      setThemePreference(preference);
      query.matches = true;
      update();
      expect(document.documentElement.dataset.theme).toBe('light');
    } finally {
      stop();
      vi.unstubAllGlobals();
    }
    expect(query.removeEventListener).toHaveBeenCalledWith('change', expect.any(Function));
  });

  it('uses the mini-program theme event even before the system snapshot refreshes', () => {
    // Mini-programs lack the browser media query API exposed by jsdom.
    vi.stubGlobal('matchMedia', undefined);
    uni.onThemeChange = vi.fn();
    uni.offThemeChange = vi.fn();
    uni.setNavigationBarColor = vi.fn();
    const stop = watchSystemTheme();
    try {
      expect(uni.onThemeChange).toHaveBeenCalledTimes(1);
      const update = uni.onThemeChange.mock.calls[0][0];
      update({ theme: 'dark' });
      expect(uni.setNavigationBarColor).toHaveBeenLastCalledWith(expect.objectContaining({
        backgroundColor: '#000000', frontColor: '#ffffff',
      }));
      expect(uni.$emit).toHaveBeenLastCalledWith('theme-change', expect.objectContaining({
        preference: 'system', resolved: 'dark',
      }));
    } finally {
      stop();
      vi.unstubAllGlobals();
    }
    expect(uni.offThemeChange).toHaveBeenCalledWith(expect.any(Function));
  });

  it('paints native nav and page chrome for the selected accent', () => {
    uni.setNavigationBarColor = vi.fn();
    uni.setBackgroundColor = vi.fn();
    uni.getStorageSync.mockImplementation((key) => {
      if (key === THEME_STORAGE_KEY) return 'light';
      if (key === ACCENT_STORAGE_KEY) return 'tea';
      return '';
    });
    setAccentPreference('tea');
    expect(uni.setNavigationBarColor).toHaveBeenCalledWith(expect.objectContaining({
      frontColor: '#000000',
      backgroundColor: '#faf9f6',
    }));
    expect(uni.setBackgroundColor).toHaveBeenCalledWith(expect.objectContaining({
      backgroundColor: '#faf9f6',
      backgroundColorTop: '#faf9f6',
    }));

    paintNativeChrome({ accent: 'ink', immersive: true });
    expect(uni.setNavigationBarColor).toHaveBeenLastCalledWith(expect.objectContaining({
      frontColor: '#ffffff',
      backgroundColor: '#000000',
    }));
    expect(uni.setBackgroundColor).toHaveBeenLastCalledWith(expect.objectContaining({
      backgroundColor: '#000000',
    }));
  });

  it('keeps H5 theme changes in the document without calling native chrome APIs', () => {
    uni.getSystemInfoSync.mockReturnValue({ theme: 'light', uniPlatform: 'web' });
    uni.setNavigationBarColor = vi.fn();
    uni.setBackgroundColor = vi.fn();

    const result = setAccentPreference('tea');

    expect(result.accent).toBe('tea');
    expect(document.documentElement.dataset.accent).toBe('tea');
    expect(uni.setNavigationBarColor).not.toHaveBeenCalled();
    expect(uni.setBackgroundColor).not.toHaveBeenCalled();
  });

  it('attaches rejection handlers to optional native chrome calls', () => {
    const navigationCatch = vi.fn();
    const backgroundCatch = vi.fn();
    uni.setNavigationBarColor = vi.fn(() => ({ catch: navigationCatch }));
    uni.setBackgroundColor = vi.fn(() => ({ catch: backgroundCatch }));

    paintNativeChrome({ accent: 'pine' });

    expect(navigationCatch).toHaveBeenCalledOnce();
    expect(backgroundCatch).toHaveBeenCalledOnce();
  });

  it('persists a selected button style without changing the palette', () => {
    uni.getStorageSync.mockImplementation((key) => {
      if (key === THEME_STORAGE_KEY) return 'light';
      if (key === ACCENT_STORAGE_KEY) return 'tea';
      if (key === BUTTON_STYLE_STORAGE_KEY) return 'fill';
      return '';
    });
    const result = setButtonStylePreference('soft');

    expect(result).toEqual(appearance({
      preference: 'light',
      resolved: 'light',
      accent: 'tea',
      buttonStyle: 'soft',
      primaryLook: 'soft',
      pack: '',
    }));
    expect(uni.setStorageSync).toHaveBeenCalledWith(BUTTON_STYLE_STORAGE_KEY, 'soft');
    expect(document.documentElement.dataset.buttonStyle).toBe('soft');
    expect(document.documentElement.dataset.primaryLook).toBe('soft');
    expect(document.documentElement.dataset.accent).toBe('tea');
  });

  it('falls back to fill for an invalid stored button style', () => {
    uni.getStorageSync.mockImplementation((key) => {
      if (key === BUTTON_STYLE_STORAGE_KEY) return 'neon';
      return '';
    });
    expect(getButtonStylePreference()).toBe('fill');
    expect(getGhostLookPreference()).toBe('line');
    expect(getEffectPreference()).toBe('none');
  });

  it('applies a named style pack across accent, looks and effect', () => {
    uni.getStorageSync.mockImplementation((key) => {
      if (key === THEME_STORAGE_KEY) return 'light';
      return '';
    });
    const result = setStylePack('classic');

    expect(result).toEqual(appearance({
      preference: 'light',
      resolved: 'light',
      accent: 'osmanthus',
      buttonStyle: 'classic',
      primaryLook: 'classic',
      ghostLook: 'classic',
      effect: 'gilt',
      pack: 'classic',
    }));
    expect(uni.setStorageSync).toHaveBeenCalledWith(ACCENT_STORAGE_KEY, 'osmanthus');
    expect(uni.setStorageSync).toHaveBeenCalledWith(BUTTON_STYLE_STORAGE_KEY, 'classic');
    expect(uni.setStorageSync).toHaveBeenCalledWith(GHOST_LOOK_STORAGE_KEY, 'classic');
    expect(uni.setStorageSync).toHaveBeenCalledWith(EFFECT_STORAGE_KEY, 'gilt');
    expect(document.documentElement.dataset.effect).toBe('gilt');
  });

  it('lets users mix looks and only highlights a pack when they still match', () => {
    uni.getStorageSync.mockImplementation((key) => {
      if (key === THEME_STORAGE_KEY) return 'light';
      if (key === ACCENT_STORAGE_KEY) return 'osmanthus';
      if (key === BUTTON_STYLE_STORAGE_KEY) return 'classic';
      if (key === GHOST_LOOK_STORAGE_KEY) return 'classic';
      if (key === EFFECT_STORAGE_KEY) return 'gilt';
      return '';
    });
    expect(getMatchingStylePack()).toBe('classic');

    const result = setGhostLookPreference('line');
    expect(result.pack).toBe('');
    expect(result.ghostLook).toBe('line');
    expect(uni.setStorageSync).toHaveBeenCalledWith(GHOST_LOOK_STORAGE_KEY, 'line');

    const glow = setEffectPreference('glow');
    expect(glow.effect).toBe('glow');
    expect(document.documentElement.dataset.effect).toBe('glow');
  });

  it('writes appearance tokens so later pages keep the enabled pack', () => {
    writeAppearancePreference({
      accent: 'ink',
      primaryLook: 'contrast',
      ghostLook: 'gilt',
      effect: 'glow',
    });
    expect(uni.setStorageSync).toHaveBeenCalledWith(ACCENT_STORAGE_KEY, 'ink');
    expect(uni.setStorageSync).toHaveBeenCalledWith(BUTTON_STYLE_STORAGE_KEY, 'contrast');
    expect(uni.setStorageSync).toHaveBeenCalledWith(GHOST_LOOK_STORAGE_KEY, 'gilt');
    expect(uni.setStorageSync).toHaveBeenCalledWith(EFFECT_STORAGE_KEY, 'glow');
  });
});
