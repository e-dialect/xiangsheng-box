export const RECORDING_READING_TYPES = Object.freeze({
  literary: '文读',
  colloquial: '白读',
  both: '文白同读',
  unknown: '未确定',
});

export function recordingReadingType(value) {
  return typeof value === 'string' && Object.prototype.hasOwnProperty.call(RECORDING_READING_TYPES, value)
    ? value : 'unknown';
}

export function recordingReadingLabel(recording, { showUnknown = false } = {}) {
  if (recording?.recording_type && recording.recording_type !== 'word') return '';
  const type = recordingReadingType(recording?.reading_type);
  return type === 'unknown' && !showUnknown ? '' : RECORDING_READING_TYPES[type];
}
