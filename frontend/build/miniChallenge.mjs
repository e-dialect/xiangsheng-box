import { posix as path } from 'node:path';

// Uni emits home components into the main package even behind v-if.
// Use WeChat's cross-package component placeholder, keeping the source
// tree shared with H5. Only relocate the private challenge dependency tree.
const prefix = 'pages/phonology/';
const panel = 'components/home/ListenChallenge';
const privateFile = /^(?:components\/home\/(?:ListenChallenge\.|challenge\/)|utils\/(?:edgeFormantSynth|challengeEngine|puxianChallengeSeed)\.js$|services\/challengeProgress\.js$)/;

export function miniChallenge() {
  return {
    name: 'guantou:mini-challenge',
    enforce: 'post',
    apply: 'build',
    generateBundle: {
      order: 'post',
      handler(_, bundle) {
        const entry = 'pages/index';
        for (const [name, item] of Object.entries(bundle)) {
          const moved = privateFile.test(name);
          if (!moved && ![entry + '.js', entry + '.json'].includes(name)) continue;
          const dest = moved ? prefix + name : name;
          const link = (ref) => {
            if (!ref.startsWith('.')) return ref;
            const target = path.join(path.dirname(name), ref);
            const to = privateFile.test(target) || target === panel ? prefix + target : target;
            const relative = path.relative(path.dirname(dest), to);
            return relative.startsWith('.') ? relative : './' + relative;
          };
          if (name.endsWith('.json')) {
            const config = JSON.parse(item.source);
            for (const [key, ref] of Object.entries(config.usingComponents || {})) {
              config.usingComponents[key] = link(ref);
            }
            if (!moved) {
              config.componentPlaceholder = { ...config.componentPlaceholder, 'listen-challenge': 'view' };
            }
            item.source = JSON.stringify(config, null, 2);
          } else if (item.type === 'chunk') {
            item.code = item.code.replace(/(["'])(\.\.?\/[^"']+\.js)\1/g,
              (_, quote, ref) => quote + link(ref) + quote);
          }
          if (moved) {
            item.fileName = dest;
            bundle[dest] = item;
            delete bundle[name];
          }
        }
      },
    },
  };
}
