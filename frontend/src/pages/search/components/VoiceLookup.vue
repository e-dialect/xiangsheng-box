<template>
  <view class="voice-lookup">
    <text>读一个莆仙字或词（0.1–5秒），帮你找写法和意思</text>
    <AudioCapture
      ephemeral
      compact
      short-lookup
      :max-seconds="5"
      :audio="audio"
      :disabled="pending"
      @change="changeAudio"
      @clear="changeAudio({})"
      @error="recordError"
    />
    <text class="voice-lookup__hint">
      确认后传至本站临时比对，不保存录音。
    </text>
    <BaseButton
      v-if="audio.path"
      text="确认并查找"
      :loading="pending"
      :disabled="pending"
      @click="search"
    />
    <text
      v-if="problem"
      role="alert"
    >
      {{ problem }}
    </text>
    <text
      v-if="groups.length"
      role="status"
    >
      相近读音候选 · 请试听核对，未识别声调
    </text>
    <view
      v-for="(group, index) in groups"
      :key="index"
      class="voice-lookup__group"
    >
      <text class="voice-lookup__hint">
        音近 · {{ group.homophones || group.items.length }} 项
      </text>
      <view
        v-for="(item, pos) in group.visible"
        :key="pos"
        class="voice-lookup__item"
      >
        <BaseButton
          size="small"
          variant="ghost"
          :text="item.text"
          @click="item.entry_id ? $emit('open', item.entry_id) : $emit('lookup', item.text)"
        />
        <text>
          {{ item.label }} {{ item.spelling }} {{ item.ipa }}
          {{ item.gloss }}
          {{ item.tone ? '调类 ' + item.tone : '' }}
        </text>
        <InlinePhonetic
          :label="item.text"
          :recording-id="item.recording_ids?.[0]"
          :recording-count="item.recording_ids?.length"
          :tts-payload="reference(item)"
          icon-only
          size="sm"
        />
      </view>
      <BaseButton
        v-if="group.extra"
        variant="text"
        size="small"
        :expanded="!!expanded[index]"
        :text="expanded[index] ? '收起同音候选' : '展开同音候选（' + group.extra + '）'"
        @click="expanded[index] = !expanded[index]"
      />
    </view>
  </view>
</template>

<script>
import AudioCapture from '@/components/AudioCapture.vue';
import BaseButton from '@/components/BaseButton.vue';
import InlinePhonetic from '@/components/lexicon/InlinePhonetic.vue';
import { queryVoiceLookup } from '@/services/translation';
import { CITY_DIALECT } from '@/services/citySpeech';
import { citationSpeechPayload } from '@/utils/entryPhoneticGrouper';
import { briefBookGloss } from '@/utils/lexiconPresentation';

export default {
  components: { AudioCapture, BaseButton, InlinePhonetic },
  props: {
    dialectId: { type: [Number, String], default: '' },
    dialectScope: { type: String, default: 'subtree' },
    preferredId: { type: [Number, String], default: '' },
    allowSpeech: Boolean,
  },
  emits: ['open', 'lookup', 'unavailable'],
  data() {
    return {
      audio: {}, pending: false, version: 0, candidates: [], expanded: {}, problem: '',
    };
  },
  computed: {
    groups() {
      return this.candidates.map((group, index) => {
        const items = group.items.map((item) => ({
          ...item,
          gloss: briefBookGloss(item.entry?.summary || '', item.entry?.book_sources),
        }));
        const tones = new Set();
        const representatives = items.filter(({ tone }) => {
          if (tones.has(tone)) return false;
          tones.add(tone);
          return true;
        });
        return {
          ...group,
          visible: this.expanded[index] ? items : representatives,
          extra: group.items.length - representatives.length,
        };
      });
    },
  },
  beforeUnmount() { this.version += 1; },
  methods: {
    reference(item) {
      if (!this.allowSpeech || item.recording_ids?.length || !item.variant_id) return null;
      const variant = item.entry?.pronunciation_variants?.find((row) => row.id === item.variant_id);
      if (variant?.dialect?.qualified_code !== CITY_DIALECT || variant.inferred) return null;
      return citationSpeechPayload(variant, item.text, CITY_DIALECT);
    },
    recordError(error) { this.problem = error?.message || '录音失败，请重试'; },
    changeAudio(audio) {
      this.version += 1;
      this.audio = audio;
      this.problem = '';
      this.pending = false;
      this.candidates = [];
      this.expanded = {};
    },
    async search() {
      if (this.pending || !this.audio.path) return;
      this.pending = true;
      this.problem = '';
      const { version } = this;
      try {
        const { dialectId, dialectScope, preferredId } = this;
        const groups = await queryVoiceLookup(this.audio, dialectId, dialectScope, preferredId);
        if (version !== this.version) return;
        this.changeAudio({});
        this.candidates = groups;
        if (!groups.length) this.problem = '未找到相近读音，请试试近音字或拼音';
      } catch (error) {
        if (version !== this.version) return;
        if (error.statusCode === 503) this.$emit('unavailable');
        else this.problem = error.message || '请换一个音重试';
      } finally {
        if (version === this.version) this.pending = false;
      }
    },
  },
};
</script>

<style scoped>
.voice-lookup, .voice-lookup__group {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-2);
  padding: var(--space-3);
  border-radius: var(--radius-lg);
  background: var(--accent-subtle-color);
}
.voice-lookup__group { background: var(--surface-color); }
.voice-lookup__hint { font-size: var(--font-size-sm); color: var(--text-secondary-color); }
.voice-lookup__item {
  display: flex;
  gap: var(--space-2);
  align-items: center;
  flex-wrap: wrap;
  overflow-wrap: anywhere;
}
</style>
