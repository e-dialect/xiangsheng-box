<template>
  <view
    v-if="reading && available"
    class="city-speech-example"
  >
    <BaseButton
      v-if="available"
      :aria-label="buttonText"
      :title="buttonText"
      :aria-pressed="String(phase === 'playing' || phase === 'generating')"
      :aria-busy="phase === 'generating' ? 'true' : undefined"
      :icon="playbackIcon"
      :text="modeLabel"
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
import { useDialectCapabilities } from '@/services/dialectCapabilities';
import { onExternalStop, playManaged, stopManagedAudio } from '@/utils/audio';
import { cityPlanIpa, cityReference, observedCityIpa } from '@/utils/cityReading';
import { alignedSyllables } from '@/utils/pronunciationAlignment';
import voiceGlyph from '@/components/voiceGlyph';
import BaseButton from './BaseButton.vue';

const PREVIEW_LIFETIME = 60 * 1000;
const speechRegistered = registeredPagePaths(pagesJson).includes(ROUTES.synthesizer);
let activeExample;

export function stopCitySpeechExamples() {
  activeExample?.stop();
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
    || /待核|未核|跨书异注/u.test(note || '')) return null;
  const text = normalizeCitySpeechExample(alignedSyllables(writing, plan).join(' '));
  if (!text) return null;

  // Actual connected speech is not evidence for a word's citation contours.
  let expectedIpa = '';
  if (variant.ipa_context === 'citation' && typeof ipa === 'string' && ipa.trim()) {
    expectedIpa = alignedSyllables(writing, ipa).join(' ');
    if (!expectedIpa) return null;
  }
  const connected = variant.ipa_context === 'connected' ? observedCityIpa(writing, ipa) : '';
  const reference = connected || expectedIpa ? cityReference(variant, writing, text) : null;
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
    let checkedCityIpa;
    let playbackRequest = 0;
    let checkRequest = 0;
    let unsubscribeAudio;

    const code = computed(() => (
      props.variant.dialect?.qualified_code || props.variant.region?.qualified_code
    ));
    const caps = useDialectCapabilities(code);
    const reading = computed(() => (
      speechRegistered && caps.hasCityTts && !props.hasPublicRecording
        ? eligibleReading(props.variant, props.writing)
        : null
    ));
    const readingKey = computed(() => (
      reading.value ? JSON.stringify(reading.value) : ''
    ));
    const approximate = computed(() => support.value === 'approximate');
    const available = computed(() => phase.value !== 'failed'
      && (support.value === 'yes' || approximate.value));
    const buttonText = computed(() => {
      if (phase.value === 'generating') return '取消生成';
      if (phase.value === 'playing') return '停止合成音';
      if (approximate.value) return '听近似连读';
      return connected.value ? '听连读合成音' : '听逐字合成音';
    });
    const message = computed(() => {
      if (phase.value === 'generating') return '正在生成合成音…';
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
      checkedCityIpa = '';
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
          checkedCityIpa = cityPlanIpa(matched, { reference, expectedIpa: observation });
          if (checkedCityIpa === null) return;
          if (matched.supported) {
            connected.value = true;
            support.value = 'yes';
            return;
          }
          approximation = reference && matched.approximation === CITY_TRANSCRIPTION;
        }
        const citationRef = expectedIpa ? reference : null;
        const result = await checkCitySpeechExample(text, expectedIpa, 'pinyin', citationRef);
        if (request !== checkRequest) return;
        checkedCityIpa = cityPlanIpa(result, { reference: citationRef, expectedIpa });
        if (checkedCityIpa === null) return;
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
            : await synthesizeCitySpeech({
              ...chosen, style: 'citation', reference: expectedIpa ? reference : null,
            });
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
          const mapped = approximate.value ? '' : cityPlanIpa(result, { reference, expectedIpa });
          const expected = checkedCityIpa || expectedIpa;
          if (mapped !== checkedCityIpa || result.count !== text.split(' ').length
            || (expected && ipa !== expected.normalize('NFC'))) {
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
      available,
      buttonText,
      message,
      reading,
      stopPlayback,
      togglePlayback,
      phase,
      playbackIcon: computed(() => voiceGlyph(phase.value, true)),
      modeLabel: computed(() => {
        if (approximate.value) return '近似合成';
        return connected.value ? '连读合成' : '逐字合成';
      }),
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
