import { membershipSession } from '@/services/circleMembership';

export function opensMail(item, box) {
  const target = item?.target;
  return box === 'sent' || (!target?.url
    && !(target?.comment_id && ['entry', 'recording'].includes(target.type)));
}

export function matchesMailbox(item, { owner, box }) {
  if (!owner || !opensMail(item, box)) return false;
  if (box === 'sent') {
    return String(item.from?.id) === owner && String(item.to?.id) !== owner
      && (!item.verb || item.verb === 'system.message');
  }
  return String(item.to?.id) === owner;
}

// One-use, short-lived handoff. No message previews, recipients or filter
// parameters travel in the URL. Only the detail route fetches the opened ID.
let pending;
let timer;

export function carryMailSequence(id, sequence) {
  clearTimeout(timer);
  pending = { id: Number(id), sequence };
  timer = setTimeout(() => { pending = null; }, 5000);
}

export function takeMailSequence(id) {
  const last = pending;
  clearTimeout(timer);
  pending = null;
  return last?.id === id ? last.sequence : null;
}

export function startMailSequence(id, rows, owner, box, filter, verbs) {
  const scope = { owner, box };
  const ids = rows.filter((item) => matchesMailbox(item, scope)
    && (box === 'sent' || ((filter !== 'unread' || item.unread)
      && (!verbs || verbs.includes(item.verb)))))
    .map((item) => Number(item.id)).filter((value) => Number.isSafeInteger(value) && value > 0);
  carryMailSequence(id, {
    ...scope,
    session: membershipSession(),
    unread: box === 'inbox' && filter === 'unread',
    ids: [...new Set(ids)],
  });
}
