// Only a user-chosen handle belongs in the public identity line.
export default function visibleProfileName(value) {
  const name = String(value || '').trim();
  return /^(?:(?:preview_(?:archive|wx)|wx|xhs|phone)_[0-9a-f]{32}|phone_\d{4}_[0-9a-f]{8})$/i.test(name) ? '' : name;
}
