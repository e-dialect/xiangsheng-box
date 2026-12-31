export function isPhoneLoginName(value) {
  return /^phone_(?:[0-9a-f]{14}|[0-9a-f]{32})$/i.test(value);
}

// Only a user-chosen handle belongs in the public identity line.
export default function visibleProfileName(value) {
  const name = String(value || '').trim();
  if (isPhoneLoginName(name)) return '';
  return /^(?:(?:preview_(?:archive|wx)|wx|xhs)_[0-9a-f]{32}|phone_\d{4}_[0-9a-f]{8})$/i.test(name) ? '' : name;
}
