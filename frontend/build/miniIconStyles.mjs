import { readFileSync, readdirSync } from 'node:fs';
import { join } from 'node:path';

// TDesign ships every icon's pseudo-element in a single stylesheet. Keep its
// base rules and original font. Resolve names from both the app and the pinned
// component library (including strings in templates and icon props).
function indexNames(root, names) {
  for (const item of readdirSync(root, { withFileTypes: true })) {
    const path = join(root, item.name);
    if (item.isDirectory()) indexNames(path, names);
    if (!item.isFile() || !/\.(?:vue|js|ts|json|mjs)$/.test(item.name)) continue;
    for (const token of readFileSync(path, 'utf8').match(/[a-z][a-z0-9-]*/g) || []) {
      names.add(token.replace(/^t-icon-/, ''));
    }
  }
}

export function miniIconStyles(root) {
  let names;
  return {
    name: 'guantou:mini-icon-styles',
    enforce: 'pre',
    apply: 'build',
    transform(source, id) {
      if (!id.split('?')[0].replaceAll('\\', '/').endsWith('/@tdesign/uniapp/dist/icon/icon.css')) return;
      if (!names) {
        names = new Set();
        indexNames(join(root, 'src'), names);
        indexNames(join(root, 'node_modules/@tdesign/uniapp/dist'), names);
      }
      // Retain generated state names such as name + '-filled' and chevrons.
      const known = (key) => names.has(key) || names.has(key.replace(/-(?:filled|circle|outline)$/, ''))
        || /^(?:chevron|arrow|caret|close|check|error|info|loading|help|minus|add|star|play|pause|stop|sound|volume|microphone|browse|lock|search)(?:-|$)/.test(key);
      return source.replace(/\.t-icon-([a-z0-9-]+)::?before\s*\{[^{}]+\}/g,
        (rule, key) => (known(key) ? rule : ''));
    },
  };
}
