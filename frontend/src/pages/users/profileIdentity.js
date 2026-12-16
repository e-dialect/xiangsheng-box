export const ORIGINAL_ACCOUNT_LABEL = '兴化语记原账号';

// The preview import assigns these internal usernames to migrated accounts.
export function visibleProfileName(value) {
  const name = String(value || '').trim();
  return /^preview_(?:archive|wx)_[0-9a-f]{32}$/.test(name) ? '' : name;
}
