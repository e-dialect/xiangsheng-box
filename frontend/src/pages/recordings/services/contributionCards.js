import rawRequest from '@/utils/rawRequest';
import { publicRecordingAvailable, validRecordingId } from '@/services/sharedRecording';
import { signalTarget } from '@/services/usageSignals';
import { eligiblePrompt } from '@/services/recordings/quickPrompt';

export { quickPromptSeed } from '@/services/recordings/quickPrompt';

const anonymous = { auth: false, visitor: false, loading: false };

export function eligibleCard(row, mode, dialect) {
  if (mode === 'prompt') return eligiblePrompt(row, dialect);
  if (!validRecordingId(row?.id) || Number(row.usage_dialect?.id) !== Number(dialect)) return false;
  return publicRecordingAvailable(row, row.id) && !!signalTarget(row);
}

export async function loadContributionCards(mode, dialect, page) {
  const prompt = mode === 'prompt';
  const response = await rawRequest.get(prompt ? '/entries/' : '/recordings/', {
    dialect_id: dialect,
    dialect_scope: 'exact',
    page,
    page_size: 10,
    ...(prompt ? { has_recording: false } : { public: true, status: 'published', role: 'primary' }),
  }, anonymous);
  return {
    rows: (response.results || []).filter((row) => eligibleCard(row, mode, dialect)),
    more: Boolean(response.next),
  };
}
