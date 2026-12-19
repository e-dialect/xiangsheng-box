import { canonicalDialectCode, readingLocation } from '@/utils/dialectTree';
import { zonePath } from '@/utils/puxianTaxonomy';
import { readingText } from '@/utils/pronunciationAlignment';

export default function confirmedHeadword(recording) {
  const links = recording?.entry_links?.filter((link) => link.is_current === true
    && link.status === 'accepted' && link.role === 'primary' && link.entry?.id);
  if (links?.length !== 1 || links[0].entry.status === 'redirected') return null;
  return readingText(links[0].entry.display_writing) ? links[0] : null;
}

// The public accent describes the voice. Never fall back to its capture address.
export function recordingAccent(dialect, pronunciation) {
  const code = canonicalDialectCode(dialect?.qualified_code);
  // These two imported labels historically meant the respective city accents.
  if (pronunciation?.source === 'legacy_recording') {
    if (code === '闽.莆仙.莆田') return zonePath('闽.莆仙.莆田.城里').pop() || readingLocation(dialect);
    if (code === '闽.莆仙.仙游') return zonePath('闽.莆仙.仙游.城关').pop() || readingLocation(dialect);
  }
  return zonePath(dialect).pop() || zonePath(code).pop() || readingLocation(dialect);
}
