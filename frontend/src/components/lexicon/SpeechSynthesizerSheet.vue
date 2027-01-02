<template>
  <TPopup
    v-if="visible"
    :visible="visible"
    placement="bottom"
    @visible-change="visibleChanged"
  >
    <view
      class="speech-sheet"
      role="dialog"
      aria-modal="true"
      aria-label="合成试读"
      @keydown.esc.stop="close"
    >
      <view class="speech-sheet__heading">
        <text>合成试读</text>
        <BaseButton
          icon="close"
          shape="circle"
          title="关闭"
          aria-label="关闭"
          variant="ghost"
          size="small"
          @click="close"
        />
      </view>
      <BaseLoading
        v-if="loading"
        text="正在读取点位音库…"
      />
      <view
        v-else-if="!modes.length"
        role="status"
      >
        {{ failed ? '音库暂时无法读取' : '当前点位暂无可用试音' }}
        <BaseButton
          v-if="failed"
          text="重试"
          variant="ghost"
          size="small"
          @click="load"
        />
      </view>
      <template v-else>
        <text class="speech-sheet__hint">
          {{ voice?.label || '城里' }}{{ modes.length === 1 ? ' · ' + mode.label : '' }}
          · {{ voice ? '近似试音' : '以当地录音为准' }}
        </text>
        <view
          v-if="modes.length > 1"
          class="speech-sheet__modes"
          role="group"
          aria-label="朗读方式"
        >
          <BaseButton
            v-for="item in modes"
            :key="item.style"
            :text="item.label"
            :aria-pressed="String(item.style === mode.style)"
            :variant="item.style === mode.style ? 'primary' : 'ghost'"
            size="small"
            @click="selection = item.style"
          />
        </view>
        <text
          v-if="mode.plan?.wholeWord"
          class="speech-sheet__hint"
        >
          按本点整词连读记音合成 /{{ mode.plan.checkedIpa }}/
        </text>
        <text
          v-else-if="mode.plan?.literaryFallback"
          class="speech-sheet__hint"
        >
          {{ mode.plan.ruleConnected ? '文读推演 · 连读' : '文读回退 · 按本调连缀' }}
          /{{ mode.plan.checkedIpa }}/
        </text>
        <view class="speech-sheet__preview">
          <InlinePhonetic
            :key="mode.style"
            :romanization="text"
            :ipa="expectedIpa"
            :tts-payload="mode.payload"
            :label="`${mode.label} · ${text}`"
            source-type="synthetic"
            size="lg"
            @error="dropMode"
          />
        </view>
      </template>
    </view>
  </TPopup>
</template>

<script>
import TPopup from '@tdesign/uniapp/popup/popup.vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import { CITY_DIALECT, getAccentVoices } from '@/services/citySpeech';
import { speechSource } from '@/services/audioPlayer';
import { canPlaySpeech } from '@/services/playbackAvailability';
import InlinePhonetic from './InlinePhonetic.vue';

export default {
  name: 'SpeechSynthesizerSheet',
  components: {
    TPopup, BaseButton, BaseLoading, InlinePhonetic,
  },
  props: {
    visible: Boolean,
    probe: Boolean,
    text: { type: String, default: '' },
    dialectCode: { type: String, default: '' },
    site: { type: Object, default: null },
    expectedIpa: { type: String, default: '' },
    initialStyle: { type: String, default: 'connected' },
  },
  emits: ['update:visible', 'close', 'availability'],
  data() {
    return {
      catalogSite: null, validModes: [], selection: '', request: 0, loading: false, failed: false,
    };
  },
  computed: {
    voice() {
      if (this.dialectCode === CITY_DIALECT) return null;
      return this.site || this.catalogSite;
    },
    signature() {
      return this.visible || this.probe
        ? JSON.stringify([this.text, this.dialectCode, this.site, this.expectedIpa]) : '';
    },
    modes() { return this.validModes; },
    proposed() {
      return [
        { style: 'connected', label: '连读' },
        { style: 'citation', label: '逐字本调' },
      ].filter(({ style }) => style === 'citation'
        || (!this.expectedIpa && Array.from(this.text).length > 1)).map((item) => ({
        ...item,
        payload: {
          text: this.text,
          dialect: this.dialectCode,
          site: this.voice,
          style: item.style,
          expectedIpa: this.expectedIpa,
        },
      })).filter(({ payload }) => speechSource(payload));
    },
    mode() { return this.modes.find((item) => item.style === this.selection) || this.modes[0]; },
  },
  watch: {
    signature: { immediate: true, handler: 'load' },
  },
  beforeUnmount() { this.request += 1; },
  onPageHide() { if (this.visible) this.close(); },
  methods: {
    async load() {
      this.request += 1;
      const { request, dialectCode } = this;
      this.catalogSite = null;
      this.selection = this.initialStyle;
      this.validModes = [];
      this.$emit('availability', false);
      this.failed = false;
      this.loading = false;
      if (!this.signature || !this.text.trim() || !dialectCode) return;
      this.loading = true;
      try {
        if (!this.site && dialectCode !== CITY_DIALECT) {
          const { sites } = await getAccentVoices();
          if (request !== this.request) return;
          this.catalogSite = sites.find((site) => site.dialect_code === dialectCode) || null;
        }
        const modes = this.proposed;
        const supported = await Promise.all(modes.map(({ payload }) => (
          canPlaySpeech(payload, { includePlan: true })
        )));
        if (request !== this.request) return;
        this.validModes = modes.map((item, i) => ({ ...item, plan: supported[i] }))
          .filter((item) => item.plan);
        this.$emit('availability', !!this.validModes.length);
      } catch {
        if (request === this.request) this.failed = true;
      } finally {
        if (request === this.request) this.loading = false;
      }
    },
    dropMode() {
      const active = this.mode;
      this.validModes = this.validModes.filter((item) => item.style !== active.style);
      if (!this.validModes.length) {
        this.$emit('availability', false);
        this.close();
      }
    },
    visibleChanged({ visible }) { if (!visible) this.close(); },
    close() {
      this.$emit('update:visible', false);
      this.$emit('close');
    },
  },
};
</script>

<style scoped>
.speech-sheet {
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4);
  padding-bottom: calc(var(--space-4) + env(safe-area-inset-bottom, 0px));
  background: var(--surface-color);
  color: var(--text-color);
  font-size: var(--font-size-base);
  border-radius: var(--radius-lg) var(--radius-lg) 0 0;
  max-height: 65vh;
  overflow-y: auto;
}
.speech-sheet__heading, .speech-sheet__modes {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}
.speech-sheet__heading {
  font-size: var(--font-size-lg);
  font-weight: 700;
  justify-content: space-between;
}
.speech-sheet__hint { font-size: var(--font-size-sm); color: var(--text-secondary-color); }
.speech-sheet__preview { min-width: 0; padding-block: var(--space-2); }
</style>
