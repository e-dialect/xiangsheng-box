import { afterEach, expect, it, vi } from 'vitest';

vi.mock('@/const/urls', () => ({ BASE_URL: 'https://api.example.test/api' }));

const originalFonts = Object.getOwnPropertyDescriptor(document, 'fonts');

afterEach(() => {
  vi.unstubAllGlobals();
  if (originalFonts) Object.defineProperty(document, 'fonts', originalFonts);
  else delete document.fonts;
  vi.resetModules();
});

it('registers the browser face without loading an ordinary-text page', async () => {
  const add = vi.fn();
  const load = vi.fn();
  const FontFace = vi.fn(function MockFontFace() { this.load = load; });
  vi.stubGlobal('FontFace', FontFace);
  Object.defineProperty(document, 'fonts', { configurable: true, value: { add } });
  const { default: installRareHanFont } = await import('@/services/rareHanFont');
  installRareHanFont('/api', '/fonts/example.woff');
  installRareHanFont('/api', '/fonts/example.woff');
  expect(FontFace).toHaveBeenCalledOnce();
  expect(FontFace).toHaveBeenCalledWith(
    'Box Rare Han',
    'url("/fonts/example.woff") format("woff")',
    { unicodeRange: 'U+3400-4DBF,U+20000-2A6DF,U+2A700-2EE5F,U+30000-3347F', display: 'swap' },
  );
  expect(add).toHaveBeenCalledOnce();
  expect(load).not.toHaveBeenCalled();
});

it('registers a single HTTPS face globally on WeChat and allows a retry on error', async () => {
  vi.stubGlobal('document', undefined);
  const loadFontFace = vi.fn();
  vi.stubGlobal('uni', { loadFontFace });
  const { default: installRareHanFont } = await import('@/services/rareHanFont');
  installRareHanFont('http://api.example.test', '/fonts/example.woff');
  installRareHanFont('/api', '/fonts/example.woff');
  expect(loadFontFace).not.toHaveBeenCalled();
  installRareHanFont(undefined, '/fonts/example.woff');
  installRareHanFont(undefined, '/fonts/example.woff');
  expect(loadFontFace).toHaveBeenCalledOnce();
  expect(loadFontFace).toHaveBeenCalledWith({
    family: 'Box Rare Han',
    source: 'url("https://api.example.test/fonts/example.woff")',
    global: true,
    fail: expect.any(Function),
  });
  loadFontFace.mock.calls[0][0].fail();
  installRareHanFont(undefined, '/fonts/example.woff');
  expect(loadFontFace).toHaveBeenCalledTimes(2);
});
