import rawRequest from '@/utils/rawRequest';
import { markActivity } from '@/services/guestVisit';
import {
  CITY_DIALECT, CITY_SPEECH_LIMIT, synthesizeAccentSpeech, synthesizeCitySpeech,
} from '@/services/citySpeech';
import { publicArticleClip, validEntryId } from '@/services/articleReferences';
import { getRecording } from '@/services/entryRecording';
import recordingAudio from '@/services/recordingMedia';
import { playbackPeaks } from '@/utils/audioPeaks';
import { cityPlanIpa } from '@/utils/cityReading';
import { legacyIpaKey } from '@/utils/pronunciationAlignment';
import {
  onExternalStop, playManaged, reservePlayback, stopManagedAudio,
} from '@/utils/audio';
import { playbackUrl as url, publicRecordingAvailable, sharedRecording } from './sharedRecording';

export { publicRecordingAvailable };

const listeners = new Set();
let current = null;

function clean(value) {
  return typeof value === 'string' ? value.trim() : '';
}

function humanSource({ recordingId, audioUrl }) {
  if (recordingId) return /^[1-9]\d*$/u.test(recordingId) ? { recordingId } : null;
  return url(audioUrl) || null;
}

// A dialect label alone cannot select an arbitrary regional model. Only the
// dedicated city endpoint or an exact voice from the public catalog can play.
export function speechSource(payload) {
  if (!payload || payload.enabled === false) return null;
  const {
    site, dialect = site?.dialect_code, notation = 'text', style = 'citation',
  } = payload;
  const text = clean(payload.text);
  const expectedIpa = clean(payload.expectedIpa || payload.ipa);
  if (!text || Array.from(text).length > CITY_SPEECH_LIMIT
    || !['text', 'pinyin', 'ipa'].includes(notation)
    || !['citation', 'connected'].includes(style)) return null;
  const city = dialect === CITY_DIALECT;
  if (!city && (!dialect || !site?.id || site.dialect_code !== dialect
    || !site.styles?.includes(style) || !site.notations?.includes(notation)
    || (notation !== 'text' && style !== 'citation'))) return null;
  const args = {
    text, notation, style, expectedIpa,
  };
  if (city && payload.reference) args.reference = payload.reference;
  if (city && notation === 'text' && expectedIpa) {
    Object.assign(args, { text: expectedIpa, notation: 'ipa', style: 'citation' });
  }
  if (city && args.notation === 'ipa' && args.style === 'citation') args.exactIpa = true;
  if (city && args.notation === 'pinyin' && args.style === 'citation') args.exactCitation = true;
  return {
    args,
    site: city ? null : site,
    normalizeLegacyIpa: payload.normalizeLegacyIpa === true,
    checkedIpa: payload.checkedIpa,
    checkedCityIpa: payload.checkedCityIpa,
  };
}

function publicMedia(row) {
  if (row.media_id) return recordingAudio(row.media_id, { requireLogin: false });
  return { source: url(row.audio_url) };
}

function playableSource(input) {
  if (typeof input === 'string') return url(input);
  if (input?.articleEntryId) {
    return validEntryId(input.articleEntryId) ? { articleEntryId: input.articleEntryId } : null;
  }
  return humanSource(input || {}) || (speechSource(input) && input);
}

export function phoneticSource(props) {
  if (props.sourceType === 'muted') return null;
  const human = humanSource(props);
  if (human && props.sourceType !== 'synthetic') return human;
  if (props.sourceType === 'synthetic' && props.preparedSpeech?.expiresAt) {
    return url(props.preparedSpeech.url);
  }
  if (props.sourceType === 'human' || !speechSource(props.ttsPayload)) return null;
  return props.ttsPayload;
}

function ipaKey(value, normalizeLegacyIpa) {
  const ipa = clean(value).normalize('NFC').replace(/\s+/gu, ' ');
  return normalizeLegacyIpa ? legacyIpaKey(ipa) : ipa;
}

export function matchesSpeechPlan(result, {
  args, site, normalizeLegacyIpa, checkedIpa, checkedCityIpa,
}) {
  if (site && ((result?.site && result.site !== site.id)
    || (result?.dialect_code && result.dialect_code !== site.dialect_code)
    || (result?.style && result.style !== args.style))) return false;
  const mapped = site ? '' : cityPlanIpa(result, args);
  if (mapped === null || (checkedCityIpa !== undefined && mapped !== checkedCityIpa)) return false;
  const expected = mapped || args.expectedIpa;
  const ipa = ipaKey(result?.ipa, normalizeLegacyIpa);
  return Boolean(ipa && Number.isInteger(result.count) && result.count > 0
    && (!expected || ipa === ipaKey(expected, normalizeLegacyIpa))
    && (!checkedIpa || ipa === ipaKey(checkedIpa, normalizeLegacyIpa))
    && (args.notation === 'text' || result.count === args.text.split(/\s+/u).length));
}

async function preview(plan) {
  const { site, args } = plan;
  const result = site
    ? await synthesizeAccentSpeech(site, args) : await synthesizeCitySpeech(args);
  if (!matchesSpeechPlan(result, plan)
    || !(result.expires_in > 0) || !/^https?:\/\/\S+$/iu.test(url(result.url))
    || (site && (result.site !== site.id || result.dialect_code !== site.dialect_code
      || result.audio_type !== 'parametric_approximation'
      || (result.style && result.style !== args.style)))) throw new Error('合成音与所选读音不符');
  return { source: result.url };
}

async function recording(id, session) {
  let row;
  if (session.anonymous) {
    row = await rawRequest.get(`/recordings/${id}/`, null, {
      auth: false, visitor: false, loading: false,
    });
    if (row?.is_test) return null;
  } else row = await (session.shared ? sharedRecording(id) : getRecording(id));
  if (session !== current) return null;
  if (!publicRecordingAvailable(row, id)) {
    throw Object.assign(new Error('录音暂未公开'), { code: 'NOT_PUBLIC' });
  }
  const media = await publicMedia(row);
  return session.waveform && row.media_id && media ? { ...media, waveform: true } : media;
}

async function articleRecording(entryId, session) {
  const row = await publicArticleClip(entryId);
  if (session !== current) return null;
  if (!publicRecordingAvailable(row, row.id)) throw new Error('录音暂未公开');
  return publicMedia(row);
}

function snapshot() {
  return {
    uid: current?.uid || '',
    phase: current?.phase || 'idle',
    queue: !!current?.queue,
    index: current?.index ?? -1,
  };
}

function publish() {
  const state = snapshot();
  listeners.forEach((callback) => {
    try { callback(state); } catch { /* Keep playback independent of individual views. */ }
  });
}

function subscribe(callback) {
  listeners.add(callback);
  callback(snapshot());
  return () => listeners.delete(callback);
}

function hide() {
  if (current) current.cancel();
}

function visibilityChanged() {
  if (document.hidden) hide();
}

function stop(uid) {
  if (!current || (uid !== undefined && uid !== current.uid)) return;
  const previous = current;
  current = null;
  previous.unreserve?.();
  previous.unsubscribe?.();
  if (previous.handle) stopManagedAudio(previous.handle);
  previous.media?.release?.();
  // #ifdef H5
  window.removeEventListener('pagehide', hide);
  document.removeEventListener('visibilitychange', visibilityChanged);
  // #endif
  publish();
}

async function start(item, options) {
  stop();
  const session = {
    ...options, uid: item.uid, phase: 'loading',
  };
  current = session;
  session.cancel = () => {
    if (session === current) stop();
  };
  const finish = (error) => {
    if (current !== session) return;
    stop();
    if (error) options.onError?.(error, item.uid);
    const index = options.index + 1;
    if (!current && options.queue?.[index]) start(options.queue[index], { ...options, index });
  };
  // #ifdef H5
  window.addEventListener('pagehide', hide);
  document.addEventListener('visibilitychange', visibilityChanged);
  // #endif
  try {
    if (typeof item.source !== 'string') session.unreserve = reservePlayback(session.cancel);
    publish();
    if (current !== session) return;
    const { source } = item;
    const notePlay = source?.recordingId && !session.anonymous ? markActivity('play') : null;
    let media;
    if (typeof source === 'string') media = { source };
    else if (source.articleEntryId) media = await articleRecording(source.articleEntryId, session);
    else if (source.recordingId) media = await recording(source.recordingId, session);
    else media = await preview(speechSource(source));
    if (current !== session) {
      media?.release?.();
      return;
    }
    session.media = media;
    if (!media?.source || media.source === 'null') throw new Error('录音暂不可用');
    session.unreserve?.();
    session.unsubscribe = onExternalStop((handle) => {
      if (handle && session.handle === handle) session.cancel();
    });
    const handle = playManaged(media.source, {
      onEnded: () => finish(),
      onError: finish,
      startAt: options.startAt,
      onTimeUpdate: (progress) => {
        if (session !== current) return;
        if (progress.currentTime > (options.startAt || 0)) notePlay?.();
        if (media.waveform && !session.sampled && progress.duration > 0) {
          session.sampled = true;
          playbackPeaks(media.source, progress.duration, () => session === current)
            .then((peaks) => {
              if (session === current && peaks.length) session.peaks = peaks;
            });
        }
        options.onTimeUpdate?.(session.peaks
          ? { ...progress, waveform_peaks: session.peaks } : progress);
      },
    });
    if (session !== current) {
      if (handle) stopManagedAudio(handle);
      return;
    }
    if (!handle) throw new Error('播放失败');
    session.handle = handle;
    session.phase = 'playing';
    publish();
  } catch (error) {
    finish(error);
  }
}

function togglePlay(uid, input, onError, {
  onTimeUpdate, startAt, shared = false, waveform = false, anonymous = false,
} = {}) {
  if (!uid) return null;
  if (current?.uid === uid) {
    stop();
    return null;
  }
  const source = playableSource(input);
  if (!source) return null;
  start({ uid, source }, {
    onError, onTimeUpdate, startAt, shared, waveform, anonymous,
  });
  return current?.uid === uid ? current.cancel : null;
}

// Seeking never starts playback or takes another card's audio channel.
function seek(uid, seconds) {
  if (!uid || current?.uid !== uid || current.phase !== 'playing'
    || !Number.isFinite(seconds) || seconds < 0 || !current.handle?.seek) return false;
  try {
    current.handle.seek(seconds);
    return true;
  } catch {
    return false;
  }
}

// Queue entries are public human clips only. A user action or an external
// stop cancels the whole tour. Only natural end or failure advances it.
function playQueue(items, onError, { shared = false } = {}) {
  const queue = items.map((item) => ({
    uid: item.uid, source: humanSource(item),
  })).filter((item) => item.uid && item.source);
  if (queue.length) {
    start(queue[0], {
      queue, index: 0, onError, shared,
    });
  }
  return () => {
    if (current?.queue === queue) stop();
  };
}

export default {
  togglePlay, playQueue, stop, subscribe, seek,
};
