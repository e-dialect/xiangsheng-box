const labels = {
  public: '', private: '私有', pending: '待审', rejected: '已退回', withdrawn: '已撤回',
};

export function publicationState(item) {
  const record = item?.recording || item?.entry || item;
  const state = record?.publication_state || item?.publication_state;
  if (state) return state;

  // Older uploads entered moderation as a draft with a media reference.
  // An entry draft or a link's own review status does not imply that.
  const status = record?.status;
  if (status === 'withdrawn' || status === 'rejected' || status === 'pending') return status;
  if (record?.media_id && status === 'draft') return 'pending';
  return (record?.visibility ?? item?.visibility) === false ? 'private' : 'public';
}

export function publicationLabel(item) {
  const state = publicationState(item);
  return Object.prototype.hasOwnProperty.call(labels, state) ? labels[state] : '状态待确认';
}
