// Custom glyphs identify speech sources. TDesign covers transport controls.
export default function voiceGlyph(phase, synthetic = false) {
  if (phase === 'loading' || phase === 'generating') return 'loading';
  if (phase === 'playing') return 'stop-circle';
  if (phase === 'failed' || phase === 'unavailable') return 'refresh';
  if (phase === 'disabled') return 'sound-mute';
  return synthetic ? 'voice-synthetic' : 'voice-human';
}
