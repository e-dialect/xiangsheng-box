import { browsingCode } from './dialectCapabilities';

// One navigation only. Never put search terms, article text or drafts in a URL or storage.
let pending;

export function articleCaptions(rows) {
  const unique = new Map();
  rows.forEach(({
    id, title, visible, published,
  }) => {
    if (visible === true && published && Number.isSafeInteger(id) && id > 0 && title) {
      unique.set(id, { id, title });
    }
  });
  return [...unique.values()];
}

export function carryArticleTabs(id, rows) {
  pending = {
    id, rows, code: browsingCode.value, expires: Date.now() + 6000,
  };
}

export function takeArticleTabs(id) {
  const previous = pending;
  pending = null;
  return previous?.id === id && previous.code === browsingCode.value
    && previous.expires > Date.now()
    ? previous.rows : null;
}
