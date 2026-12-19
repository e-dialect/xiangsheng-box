import rawRequest from '@/utils/rawRequest';

const PUBLIC = { auth: false, loading: false };
const inline = /#([^\s#[\]]{1,40})\[entry:([1-9]\d{0,15})\]/gu;
export const validEntryId = (id) => /^[1-9]\d*$/u.test(id) && Number.isSafeInteger(Number(id));

function inlineParts(line) {
  const parts = [];
  let offset = 0;
  Array.from(line.matchAll(inline)).forEach((match) => {
    if (match[1] === '对比' || !validEntryId(match[2])) return;
    if (match.index > offset) parts.push({ text: line.slice(offset, match.index) });
    parts.push({ kind: 'entry', text: match[1], id: match[2] });
    offset = match.index + match[0].length;
  });
  if (line.length > offset) parts.push({ text: line.slice(offset) });
  return parts;
}

export function articleParts(content) {
  const parts = [];
  function append(part) {
    const previous = parts[parts.length - 1];
    if (!part.kind && previous && !previous.kind) previous.text += part.text;
    else parts.push(part);
  }
  content.split('\n').forEach((line, index) => {
    if (index) append({ text: '\n' });
    const value = line.trim();
    const concept = /^#概念[:：]([^#[\]\s]{1,40})$/u.exec(value);
    const compare = /^#对比\[(entry:[1-9]\d*(?:,\s*entry:[1-9]\d*){1,5})\]$/u.exec(value);
    const bvid = /^https:\/\/www\.bilibili\.com\/video\/(BV[0-9A-Za-z]{10})\/?$/u.exec(value);
    const ids = compare?.[1].split(/,\s*/u).map((ref) => ref.slice(6));
    if (concept) append({ kind: 'concept', text: concept[1] });
    else if (ids && ids.every(validEntryId) && new Set(ids).size === ids.length) {
      append({ kind: 'compare', ids, text: line });
    } else if (bvid) append({ kind: 'video', id: bvid[1], text: line });
    else inlineParts(line).forEach(append);
  });
  return parts;
}

export async function publicArticleEntry(id) {
  if (!validEntryId(id)) throw new Error('词条暂不可用');
  const row = await rawRequest.get(`/heritage/article-words/${id}/`, {}, PUBLIC);
  if (String(row?.id) !== String(id) || row.visibility !== true || row.status !== 'reviewed') {
    throw new Error('词条暂不可用');
  }
  return row;
}

function accepted(link, id) {
  return link?.role === 'primary' && link.is_current === true && link.status === 'accepted'
    && String(link.entry_id ?? link.entry?.id) === String(id);
}

// Only numeric IDs cross this boundary. Bound the work even for a 50k
// character article. More references can be checked by opening their card.
export async function playableArticleWords(ids) {
  const unique = [...new Set(ids.map(String).filter(validEntryId))].slice(0, 200);
  const batches = [];
  for (let start = 0; start < unique.length; start += 50) {
    const batch = unique.slice(start, start + 50);
    batches.push(rawRequest.get('/heritage/article-words/playable/', {
      ids: batch.join(','),
    }, PUBLIC).then((data) => {
      const allowed = new Set(Array.isArray(data?.ids) ? data.ids.map(String) : []);
      return batch.filter((id) => allowed.has(id));
    }).catch(() => []));
  }
  return (await Promise.all(batches)).flat();
}

export function articleClipCandidate(entry) {
  if (!entry || !entry.visibility || entry.status !== 'reviewed') return null;
  return entry.public_recordings?.find((clip) => validEntryId(clip.id)
    && clip.entry_links?.some((link) => accepted(link, entry.id)));
}

// Resolve the reference on demand and check the current recording again.
// A reassigned or withdrawn clip must never be played for the old word.
export async function publicArticleClip(id) {
  const entry = await publicArticleEntry(id);
  const candidate = articleClipCandidate(entry);
  if (!candidate) throw new Error('暂无公开的已审录音');
  const row = await rawRequest.get(`/heritage/article-clips/${candidate.id}/`, {}, PUBLIC);
  if (String(row?.id) !== String(candidate.id) || row.recording_type !== 'word'
    || !row.entry_links?.some((link) => accepted(link, id))) throw new Error('录音关联已变更');
  return row;
}
