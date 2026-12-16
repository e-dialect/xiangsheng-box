<template>
  <view
    v-if="reading && (available || message)"
    class="city-speech-example"
  >
    <BaseButton
      v-if="available"
      :text="buttonText"
      :icon="phase === 'playing' ? 'stop-circle' : 'play-circle'"
      size="small"
      variant="ghost"
      @click="togglePlayback"
    />
    <text
      class="city-speech-example__status"
      role="status"
      aria-live="polite"
    >
      {{ message }}
    </text>
  </view>
</template>

<script>
import {
  computed, onBeforeUnmount, onMounted, ref, watch,
} from 'vue';
import pagesJson from '@/pages.json';
import {
  CITY_DIALECT, CITY_TRANSCRIPTION, checkCitySpeechExample, normalizeCitySpeechExample,
  synthesizeAccentSpeech, synthesizeCitySpeech,
} from '@/services/citySpeech';
import { registeredPagePaths, ROUTES } from '@/services/navigation';
import { productProfile } from '@/services/productProfile';
import { onExternalStop, playManaged, stopManagedAudio } from '@/utils/audio';
import { alignedSyllables } from '@/utils/pronunciationAlignment';
import BaseButton from './BaseButton.vue';

const PREVIEW_LIFETIME = 60 * 1000;
const speechRegistered = registeredPagePaths(pagesJson).includes(ROUTES.citySpeech);
let activeExample;

export function stopCitySpeechExamples() {
  activeExample?.stop();
}

// A connected transcription already includes tone and onset changes. Convert
// only the documented zero onset and aspiration symbols, never the contours.
function observedIpa(writing, ipa) {
  if (typeof ipa !== 'string') return '';
  const normalized = ipa.normalize('NFC').replace(/(^|[0-9\s])[ǾØ](?=[^0-9\s])/gu, '$1');
  const parts = alignedSyllables(writing, normalized).map(
    (syllable) => syllable.replace(/^(ts|[ptk])h/u, '$1ʰ'),
  );
  const token = /^(?:[a-zɐ-ʯʰ-ˤⁿ]|[\u0300-\u036f])+[1-5]{1,3}$/u;
  if (!parts.every((s) => token.test(s))) return '';
  return parts.join(' ');
}

function eligibleReading(variant, writing) {
  const {
    dialect, region, status, source_dialect_code: sourceDialect,
    plan_version: version, plan_romanization: plan, plan_note: note, ipa,
  } = variant;
  const regionCode = dialect?.qualified_code || region?.qualified_code;
  const city = regionCode === CITY_DIALECT || (
    sourceDialect === CITY_DIALECT && (!regionCode || CITY_DIALECT.startsWith(`${regionCode}.`))
  );
  if (!city || status !== 'reviewed' || typeof version !== 'string' || !version.trim()
    || /待核|未核/u.test(note || '')) return null;
  const text = normalizeCitySpeechExample(alignedSyllables(writing, plan).join(' '));
  if (!text) return null;

  // Actual connected speech is not evidence for a word's citation contours.
  let expectedIpa = '';
  if (variant.ipa_context === 'citation' && typeof ipa === 'string' && ipa.trim()) {
    expectedIpa = alignedSyllables(writing, ipa).join(' ');
    if (!expectedIpa) return null;
  }
  const connected = variant.ipa_context === 'connected' ? observedIpa(writing, ipa) : '';
  const reference = connected && Number.isSafeInteger(variant.id) && variant.id > 0
    ? { variant_id: variant.id, writing, spelling: text } : null;
  return {
    text, expectedIpa, connected, reference,
  };
}

export default {
  name: 'CitySpeechExample',
  components: { BaseButton },
  props: {
    variant: { type: Object, required: true },
    writing: { type: String, required: true },
    hasPublicRecording: { type: Boolean, default: false },
  },
  setup(props) {
    const owner = Symbol('city-speech-example');
    const support = ref('');
    const phase = ref('');
    const connected = ref(false);
    const playedIpa = ref('');
    let playbackHandle;
    let availableAudio;
    let playbackRequest = 0;
    let checkRequest = 0;
    let unsubscribeAudio;

    const reading = computed(() => (
      speechRegistered && productProfile.key === 'pxm' && !props.hasPublicRecording
        ? eligibleReading(props.variant, props.writing)
        : null
    ));
    const readingKey = computed(() => (
      reading.value ? JSON.stringify(reading.value) : ''
    ));
    const approximate = computed(() => support.value === 'approximate');
    const available = computed(() => support.value === 'yes' || approximate.value);
    const buttonText = computed(() => {
      if (phase.value === 'generating') return '取消生成';
      if (phase.value === 'playing') return '停止合成音';
      if (phase.value === 'failed') return approximate.value ? '重试近似试音' : '重试城里合成音';
      if (approximate.value) return '按连读近似试音';
      return connected.value ? '听连读合成音' : '听逐字合成音';
    });
    const message = computed(() => {
      if (support.value === 'missing') return '城里音库暂无这组读音。';
      if (support.value === 'mismatch') {
        return connected.value ? '合成音与词条连读不一致。' : '城里音库的读音与词条本调不一致。';
      }
      if (support.value === 'offline') return '城里合成音暂不可用。';
      if (phase.value === 'generating') return '正在生成城里合成音…';
      if (phase.value === 'failed') return '试听暂时失败，可以重试。';
      if (approximate.value) return '按本词的城里连读记音合成，未使用真人录音。';
      if (playedIpa.value && !connected.value) return `逐字合成音标 · ${playedIpa.value}`;
      return '';
    });

    function clearPlayback(nextPhase = '') {
      playbackRequest += 1;
      playbackHandle = null;
      if (activeExample?.owner === owner) activeExample = undefined;
      phase.value = nextPhase;
    }

    function stopPlayback() {
      const handle = playbackHandle;
      playbackHandle = null;
      if (handle) stopManagedAudio(handle);
      clearPlayback();
    }

    watch(readingKey, async (key) => {
      stopPlayback();
      checkRequest += 1;
      availableAudio = null;
      connected.value = false;
      playedIpa.value = '';
      support.value = '';
      if (!key) return;
      const request = checkRequest;
      const {
        text, expectedIpa, connected: observation, reference,
      } = reading.value;
      try {
        let approximation = false;
        if (observation) {
          const matched = await checkCitySpeechExample(observation, observation, 'ipa', reference);
          if (request !== checkRequest) return;
          if (matched.supported) {
            connected.value = true;
            support.value = 'yes';
            return;
          }
          approximation = reference && matched.approximation === CITY_TRANSCRIPTION;
        }
        const result = await checkCitySpeechExample(text, expectedIpa);
        if (request !== checkRequest) return;
        if (result.supported) support.value = 'yes';
        else if (approximation) {
          connected.value = true;
          support.value = 'approximate';
        } else support.value = result.reason === 'mismatch' ? 'mismatch' : 'missing';
      } catch {
        if (request === checkRequest) support.value = 'offline';
      }
    }, { immediate: true });

    async function togglePlayback() {
      if (phase.value === 'playing' || phase.value === 'generating') {
        stopPlayback();
        return;
      }
      if (!available.value || !reading.value) return;

      stopCitySpeechExamples();
      activeExample = { owner, stop: stopPlayback };
      phase.value = 'generating';
      playbackRequest += 1;
      const request = playbackRequest;
      const chosen = connected.value ? {
        text: reading.value.connected,
        expectedIpa: reading.value.connected,
        notation: 'ipa',
        exactIpa: true,
      } : {
        text: reading.value.text,
        expectedIpa: reading.value.expectedIpa,
        notation: 'pinyin',
        exactCitation: true,
      };
      const { text, expectedIpa } = chosen;
      try {
        if (!availableAudio || availableAudio.expiresAt <= Date.now()) {
          const { reference } = reading.value;
          const result = approximate.value
            ? await synthesizeAccentSpeech({ id: CITY_TRANSCRIPTION, dialect_code: CITY_DIALECT }, {
              text: reference.writing, notation: 'text', style: 'connected', expectedIpa, reference,
            })
            : await synthesizeCitySpeech({ ...chosen, style: 'citation' });
          if (request !== playbackRequest) return;
          if (approximate.value && (
            result?.site !== CITY_TRANSCRIPTION || result.dialect_code !== CITY_DIALECT
            || result.style !== 'connected' || result.audio_type !== 'parametric_approximation'
            || result.spelling !== reference.spelling || result.text !== reference.writing
          )) {
            support.value = 'mismatch';
            clearPlayback();
            return;
          }
          if (typeof result?.url !== 'string' || !/^https?:\/\/[^\s]+$/u.test(result.url)
            || typeof result.ipa !== 'string' || !result.ipa.trim() || !(result.expires_in > 0)) {
            clearPlayback('failed');
            return;
          }
          const ipa = result.ipa.normalize('NFC').trim().replace(/\s+/gu, ' ');
          if (result.count !== text.split(' ').length || (expectedIpa && ipa !== expectedIpa.normalize('NFC'))) {
            support.value = 'mismatch';
            clearPlayback();
            return;
          }
          availableAudio = {
            url: result.url,
            ipa,
            expiresAt: Date.now() + Math.min(PREVIEW_LIFETIME, result.expires_in * 1000),
          };
        }
        const playback = playManaged(availableAudio.url, {
          onEnded() {
            if (request === playbackRequest) clearPlayback();
          },
          onError() {
            if (request === playbackRequest) clearPlayback('failed');
          },
        });
        if (request !== playbackRequest) {
          if (playback) stopManagedAudio(playback);
          return;
        }
        if (playback) {
          playbackHandle = playback;
          playedIpa.value = availableAudio.ipa;
          phase.value = 'playing';
        } else {
          clearPlayback('failed');
        }
      } catch (error) {
        if (request !== playbackRequest) return;
        if (error?.statusCode === 422) {
          support.value = error.payload?.reason === 'mismatch' ? 'mismatch' : 'missing';
          clearPlayback();
        } else {
          clearPlayback('failed');
        }
      }
    }

    function onVisibilityChange() {
      if (document.hidden) stopPlayback();
    }

    onMounted(() => {
      unsubscribeAudio = onExternalStop((handle) => {
        if (handle && handle === playbackHandle) clearPlayback();
      });
      // #ifdef H5
      window.addEventListener('pagehide', stopPlayback);
      document.addEventListener('visibilitychange', onVisibilityChange);
      // #endif
    });
    onBeforeUnmount(() => {
      checkRequest += 1;
      stopPlayback();
      unsubscribeAudio?.();
      // #ifdef H5
      window.removeEventListener('pagehide', stopPlayback);
      document.removeEventListener('visibilitychange', onVisibilityChange);
      // #endif
    });

    return {
      available, buttonText, message, reading, stopPlayback, togglePlayback, phase,
    };
  },
  deactivated() { this.stopPlayback(); },
  onPageHide() { this.stopPlayback(); },
};
</script>

<style scoped>
.city-speech-example {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1) var(--space-2);
  min-width: 0;
}

.city-speech-example__status {
  color: var(--muted-color);
  font-size: var(--font-size-xs);
  overflow-wrap: anywhere;
}
</style>
