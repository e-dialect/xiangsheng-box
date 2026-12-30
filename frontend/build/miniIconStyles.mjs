import {
  existsSync, readFileSync, readdirSync, statSync,
} from 'node:fs';
import {
  basename, dirname, join, relative, resolve, sep,
} from 'node:path';
import { fileURLToPath } from 'node:url';
/* eslint-disable import/extensions */
import { subsetWoffFont } from './subsetWoffFont.mjs';
/* eslint-enable import/extensions */

export const MAX_INLINE_ICON_FONT_BYTES = 20 * 1024;

const DEFAULT_FONT_REL_PATH = 'src/assets/fonts/tdesign-icons-0.4.6.woff';
const FALLBACK_FONT_PATH = fileURLToPath(new URL(`../${DEFAULT_FONT_REL_PATH}`, import.meta.url));

const BASE_COMPONENT_ICONS = [
  'browse',
  'browse-off',
  'check',
  'check-circle',
  'check-circle-filled',
  'chevron-down',
  'chevron-left',
  'chevron-right',
  'chevron-up',
  'clear',
  'close',
  'close-circle',
  'close-circle-filled',
  'error',
  'error-circle',
  'error-circle-filled',
  'help-circle',
  'help-circle-filled',
  'info-circle',
  'info-circle-filled',
  'loading',
  'minus',
  'pause',
  'pause-circle',
  'play',
  'play-circle',
  'search',
  'stop-circle',
];

const NON_ICON_TOKENS = new Set([
  'button',
  'file',
  'focus',
  'icon',
  'load',
  'next',
  'none',
  'round',
  'success',
  'text',
  'warning',
]);

function listFilesSorted(dir, matcher, output = []) {
  if (!existsSync(dir) || !statSync(dir).isDirectory()) return output;
  const entries = readdirSync(dir, { withFileTypes: true })
    .sort((a, b) => a.name.localeCompare(b.name));
  for (let i = 0; i < entries.length; i += 1) {
    const entry = entries[i];
    const full = join(dir, entry.name);
    if (entry.isDirectory()) listFilesSorted(full, matcher, output);
    else if (entry.isFile() && matcher.test(entry.name)) output.push(full);
  }
  return output;
}

function collectTransitiveTdesignFiles(srcFiles, tdDistDir) {
  if (!existsSync(tdDistDir) || !statSync(tdDistDir).isDirectory()) return [];
  const visitedDirs = new Set();
  const queue = [];

  for (let i = 0; i < srcFiles.length; i += 1) {
    const content = readFileSync(srcFiles[i], 'utf8');
    const matches = content.matchAll(/@tdesign\/uniapp\/([a-z0-9-]+)/g);
    for (let next = matches.next(); !next.done; next = matches.next()) {
      const compDir = join(tdDistDir, next.value[1]);
      if (existsSync(compDir) && statSync(compDir).isDirectory() && !visitedDirs.has(compDir)) {
        visitedDirs.add(compDir);
        queue.push(compDir);
      }
    }
  }

  while (queue.length > 0) {
    const dir = queue.shift();
    const files = listFilesSorted(dir, /\.(?:vue|js)$/);
    for (let i = 0; i < files.length; i += 1) {
      const file = files[i];
      const content = readFileSync(file, 'utf8');
      const imports = content.matchAll(/from\s+['"](\.\.?\/[^'"]+)['"]/g);
      for (let next = imports.next(); !next.done; next = imports.next()) {
        const target = resolve(dirname(file), next.value[1]);
        const rel = relative(tdDistDir, target);
        if (!rel.startsWith('..')) {
          const topDir = join(tdDistDir, rel.split(sep)[0]);
          if (existsSync(topDir) && statSync(topDir).isDirectory() && !visitedDirs.has(topDir)) {
            visitedDirs.add(topDir);
            queue.push(topDir);
          }
        }
      }
    }
  }

  const orderedDirs = [...visitedDirs].sort((a, b) => a.localeCompare(b));
  const result = [];
  for (let i = 0; i < orderedDirs.length; i += 1) {
    listFilesSorted(orderedDirs[i], /\.(?:vue|js)$/, result);
  }
  return result;
}

function extractBalancedBlock(source, openBraceIndex) {
  let depth = 0;
  let quote = '';
  for (let i = openBraceIndex; i < source.length; i += 1) {
    const ch = source[i];
    if (quote) {
      if (ch === '\\') i += 1;
      else if (ch === quote) quote = '';
    } else if (ch === '\'' || ch === '"' || ch === '`') {
      quote = ch;
    } else if (ch === '{' || ch === '[') {
      depth += 1;
    } else if (ch === '}' || ch === ']') {
      depth -= 1;
      if (depth === 0) return source.slice(openBraceIndex, i + 1);
    }
  }
  return source.slice(openBraceIndex, openBraceIndex + 400);
}

function addQuotedIconTokens(snippet, validIcons, names, allowAmbiguous = false) {
  const matches = snippet.matchAll(/['"`]([a-z][a-z0-9-]*)['"`]/g);
  for (let next = matches.next(); !next.done; next = matches.next()) {
    const token = next.value[1].replace(/^t-icon-/, '');
    if (validIcons.has(token) && (allowAmbiguous || !NON_ICON_TOKENS.has(token))) {
      names.add(token);
    }
  }
}

function scanIconNamesInFile(filePath, validIcons, names) {
  const content = readFileSync(filePath, 'utf8');
  const fileName = basename(filePath);

  if (/(?:icon|glyph)/i.test(fileName)) {
    addQuotedIconTokens(content, validIcons, names, false);
  }

  const classTokens = content.matchAll(/t-icon-([a-z0-9-]+)/g);
  for (let next = classTokens.next(); !next.done; next = classTokens.next()) {
    if (validIcons.has(next.value[1])) names.add(next.value[1]);
  }

  const iconTags = content.matchAll(/<(?:TIcon|t-icon)\b([\s\S]*?)>/g);
  for (let next = iconTags.next(); !next.done; next = iconTags.next()) {
    const attrs = next.value[1];
    addQuotedIconTokens(attrs, validIcons, names, true);
    const staticNames = attrs.matchAll(/\bname\s*=\s*['"]([a-z][a-z0-9-]*)['"]/g);
    for (let item = staticNames.next(); !item.done; item = staticNames.next()) {
      const token = item.value[1].replace(/^t-icon-/, '');
      if (validIcons.has(token)) names.add(token);
    }
  }

  const iconAttrs = content.matchAll(/(?::|v-bind:)?[a-z-]*icon[a-z-]*\s*=\s*("[^"]*"|'[^']*')/gi);
  for (let next = iconAttrs.next(); !next.done; next = iconAttrs.next()) {
    const rawValue = next.value[1].slice(1, -1).replace(/^t-icon-/, '');
    if (validIcons.has(rawValue)) names.add(rawValue);
    addQuotedIconTokens(rawValue, validIcons, names, true);
  }

  const iconDefs = content.matchAll(/[A-Za-z0-9_$]*(?:icon|Icon|glyph|Glyph)[A-Za-z0-9_$]*\s*(?:\([^)]*\)\s*\{|[:=]\s*)/g);
  for (let next = iconDefs.next(); !next.done; next = iconDefs.next()) {
    const matchText = next.value[0];
    const endIndex = next.value.index + matchText.length;
    if (matchText.endsWith('{')) {
      addQuotedIconTokens(extractBalancedBlock(content, endIndex - 1), validIcons, names, false);
    } else {
      const nextChar = content[endIndex];
      if (nextChar === '{' || nextChar === '[') {
        addQuotedIconTokens(extractBalancedBlock(content, endIndex), validIcons, names, false);
      } else {
        const lineEnd = content.indexOf('\n', endIndex);
        const slice = content.slice(endIndex, lineEnd < 0 ? content.length : lineEnd);
        addQuotedIconTokens(slice, validIcons, names, false);
      }
    }
  }
}

function parseStylesheetCodepoints(source) {
  const iconCodepoints = new Map();
  const rules = source.matchAll(
    /\.t-icon-([a-z0-9-]+)::?before\s*\{\s*content:\s*['"]\\([0-9a-fA-F]+)['"]\s*;?\s*\}/g,
  );
  for (let next = rules.next(); !next.done; next = rules.next()) {
    iconCodepoints.set(next.value[1], Number.parseInt(next.value[2], 16));
  }
  return iconCodepoints;
}

export function collectUsedIconNames(root, validIcons) {
  const names = new Set();
  for (let i = 0; i < BASE_COMPONENT_ICONS.length; i += 1) {
    const icon = BASE_COMPONENT_ICONS[i];
    if (validIcons.has(icon)) names.add(icon);
  }
  const srcFiles = listFilesSorted(join(root, 'src'), /\.(?:vue|js|ts|mjs)$/);
  const tdFiles = collectTransitiveTdesignFiles(
    srcFiles,
    join(root, 'node_modules/@tdesign/uniapp/dist'),
  );
  const allFiles = [...srcFiles, ...tdFiles];
  for (let i = 0; i < allFiles.length; i += 1) {
    scanIconNamesInFile(allFiles[i], validIcons, names);
  }
  return names;
}

// TDesign ships every icon's pseudo-element and an external gtimg CDN @font-face
// in a single stylesheet. Subset both the CSS rules and the local WOFF1 font to
// only the glyphs actually referenced by the app and its TDesign components.
export function miniIconStyles(root) {
  let cachedNames;
  let cachedFontDataUrl;

  return {
    name: 'guantou:mini-icon-styles',
    enforce: 'pre',
    apply: 'build',
    transform(source, id) {
      if (!id.split('?')[0].replaceAll('\\', '/').endsWith('/@tdesign/uniapp/dist/icon/icon.css')) {
        return undefined;
      }

      const iconCodepoints = parseStylesheetCodepoints(source);
      if (!cachedNames) {
        cachedNames = collectUsedIconNames(root, iconCodepoints);
      }

      const usedCodepoints = [];
      const filteredCss = source.replace(
        /\.t-icon-([a-z0-9-]+)::?before\s*\{[^{}]+\}/g,
        (rule, key) => {
          if (!cachedNames.has(key)) return '';
          const cp = iconCodepoints.get(key);
          if (cp) usedCodepoints.push(cp);
          return rule;
        },
      );

      if (!cachedFontDataUrl) {
        const candidatePath = join(root, DEFAULT_FONT_REL_PATH);
        const fontPath = existsSync(candidatePath) ? candidatePath : FALLBACK_FONT_PATH;
        const subsetBuffer = subsetWoffFont(readFileSync(fontPath), usedCodepoints);
        if (subsetBuffer.length > MAX_INLINE_ICON_FONT_BYTES) {
          throw new Error(
            `Subsetted TDesign icon font (${subsetBuffer.length} B) exceeds ${MAX_INLINE_ICON_FONT_BYTES} B limit`,
          );
        }
        cachedFontDataUrl = `data:font/woff;base64,${subsetBuffer.toString('base64')}`;
      }

      const inlinedCss = filteredCss.replace(
        /@font-face\s*\{[\s\S]*?\}/,
        (block) => block.replace(
          /src:\s*[^;]+;/,
          `src: url("${cachedFontDataUrl}") format("woff");`,
        ),
      );

      if (inlinedCss.includes('tdesign.gtimg.com')) {
        throw new Error('Failed to inline TDesign icon font: external tdesign.gtimg.com URL remains');
      }
      return inlinedCss;
    },
  };
}
