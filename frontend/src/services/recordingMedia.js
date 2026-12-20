import { downloadMediaPreview } from '@/services/media';

export default function recordingAudio(assetId, { requireLogin = true } = {}) {
  return downloadMediaPreview({
    kind: 'audio', recording_media_id: assetId,
  }, { requireLogin });
}
