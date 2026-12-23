import { recordingShareMessage } from '@/services/contentShare';
import { publicRecordingAvailable } from '@/services/sharedRecording';
import { dialectBreadcrumb } from '@/utils/dialectTree';
import { waveformPeaks } from './audioPeaks';
import drawPoster, { posterUrl, shorten, wordFields } from './posterCanvas';
import confirmedHeadword, { recordingAccent } from './recordingPresentation';

// Derive the URL from the vetted object. Never copy the current URL, a media
// URL, the contributor's identity, or the place where the clip was recorded.
function publicPosterMessage(row) {
  const message = recordingShareMessage(row);
  if (!message || row.is_test || !publicRecordingAvailable(row, row.id)) return null;
  return message;
}

function cardFields(row, url) {
  const word = confirmedHeadword(row)?.entry?.display_writing || row.original_writing;
  const clip = row.pronunciation;
  const spelling = clip?.pinyin || clip?.plan_romanization || clip?.base_romanization
    || (!clip && row.original_pronunciation);
  const { title, units } = wordFields(word || '一段乡音', word ? spelling : '');
  const gloss = shorten(row.original_gloss, 32);
  return {
    url,
    title,
    units,
    waveform: waveformPeaks(row.waveform_peaks),
    gloss: gloss === title ? '' : gloss,
    dialect: shorten(recordingAccent(row.usage_dialect, clip), 16),
    region: shorten(dialectBreadcrumb(row.usage_dialect), 28),
  };
}

export function posterFields(row, origin, base = import.meta.env.BASE_URL) {
  const message = publicPosterMessage(row);
  const url = message && posterUrl(message.path, origin, base);
  return url ? cardFields(row, url) : null;
}

// This value comes from the operator's station build. Path components are
// literal; route state, user input and the active API endpoint cannot set it.
export function miniPosterBase(value = import.meta.env.VITE_H5_BASE_URL) {
  const base = typeof value === 'string' ? value.trim().replace(/\/+$/u, '') : '';
  const address = /^https:\/\/([^/]+)(\/.*)?$/iu.exec(base);
  const domain = /^(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z0-9](?:[a-z0-9-]*[a-z0-9])?$/iu;
  if (!address || !domain.test(address[1])) return '';
  const path = address[2] || '';
  if (!/^(?:\/[a-z0-9._~%-]+)*$/iu.test(path)) return '';
  try {
    const unsafe = path.split('/').some((part) => (
      /^(?:\.|\.\.)$|[/\\\s?#]/u.test(decodeURIComponent(part))
    ));
    if (unsafe) return '';
  } catch {
    return '';
  }
  return base;
}

export function miniPosterFields(row, configuredBase) {
  const message = publicPosterMessage(row);
  const base = miniPosterBase(configuredBase);
  return message && base ? cardFields(row, base + message.path) : null;
}

export default function recordingPoster(row, element) {
  const fields = posterFields(row, window.location.origin);
  if (!fields) throw new Error('录音未公开');
  return drawPoster(fields, element);
}
