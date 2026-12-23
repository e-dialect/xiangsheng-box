const BARS = 48;

export function waveformPeaks(values) {
  if (!Array.isArray(values) || values.length !== BARS || !Array.from(values).every((peak) => (
    Number.isInteger(peak) && peak >= 0 && peak <= 100
  ))) return [];
  return [...values];
}

export function extractPeaks(channels) {
  const length = channels[0]?.length;
  if (!length || length < BARS || channels.some((row) => row.length !== length)) return [];
  const peaks = Array.from({ length: BARS }, (_, index) => {
    const left = Math.floor((index * length) / BARS);
    const right = Math.floor(((index + 1) * length) / BARS);
    let peak = 0;
    channels.forEach((channel) => {
      for (let i = left; i < right; i += 1) peak = Math.max(peak, Math.abs(channel[i]));
    });
    return peak;
  });
  const scale = Math.max(...peaks);
  return scale > 0 ? peaks.map((value) => Math.round((value / scale) * 100)) : [];
}

// Only caller: current public media preview, after the player reports a real
// duration. Reuse its local object URL. Never resolve remote or legacy URLs.
export async function playbackPeaks(source, duration, current) {
  // #ifdef H5
  const Context = globalThis.OfflineAudioContext || globalThis.webkitOfflineAudioContext;
  if (Context && typeof source === 'string' && source.startsWith('blob:')
    && duration > 0 && duration <= 30 && current()) {
    try {
      const blob = await fetch(source).then((response) => response.blob());
      if (!current() || !blob.size || blob.size > 5 * 1024 * 1024) return [];
      const bytes = await blob.arrayBuffer();
      if (!current()) return [];
      const pcm = await new Context(1, 1, 16000).decodeAudioData(bytes);
      if (!current() || pcm.duration > 30 || pcm.numberOfChannels > 2) return [];
      return extractPeaks(Array.from(
        { length: pcm.numberOfChannels },
        (_, index) => pcm.getChannelData(index),
      ));
    } catch { /* Progress controls still work without a waveform. */ }
  }
  // #endif
  return [];
}
