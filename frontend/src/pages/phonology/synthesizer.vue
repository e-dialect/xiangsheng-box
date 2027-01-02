<template>
  <PageShell
    title="口音试读"
    :back-fallback="backRoute"
  >
    <view class="speech-page">
      <view class="speech-panel speech-panel--intro">
        <SpeechSitePicker
          :code="dialectCode"
          :label="siteLabel"
          :sites="allSites"
          :disabled="busy"
          @change="chooseSite"
        />
        <view
          v-if="example"
          class="speech-label"
        >
          按本调拼音试读
        </view>
        <text class="speech-note">
          {{ intro }}
        </text>
        <BaseButton
          v-if="catalogFailed"
          variant="ghost"
          size="small"
          text="重新读取点位"
          @click="loadVoices"
        />
      </view>

      <BaseLoading
        v-if="(!caps.ready && !caps.failed) || (!isCity && catalogLoading)"
        text="正在读取本点试音资料"
      />
      <EmptyState
        v-else-if="!activeSite"
        :title="catalogFailed ? '暂时读不到试音资料' : '该点位暂无试音'"
        description="可以换个点位，试听其他地方有出处的读音。"
      />
      <view
        v-else
        class="speech-panel"
      >
        <view v-if="example">
          <text class="speech-label">
            {{ demonstration ? '词条本调拼音' : '词条汉字' }}
          </text>
          <view class="speech-input__value">
            {{ text }}
          </view>
        </view>
        <view v-else>
          <text class="speech-label">
            输入方式
          </text>
          <view
            class="speech-options"
            role="group"
            aria-label="输入方式"
          >
            <BaseButton
              v-for="item in notations"
              :key="item.value"
              :text="item.label"
              :variant="notation === item.value ? 'primary' : 'ghost'"
              :aria-pressed="notation === item.value ? 'true' : 'false'"
              :disabled="busy"
              size="small"
              @click="chooseNotation(item.value)"
            />
          </view>
        </view>
        <BaseForm
          v-if="!example"
          ref="form"
          :data="drafts"
        >
          <BaseField
            :key="notation"
            :model-value="text"
            :label="inputMode.label"
            :help="inputMode.help"
            :name="notation"
            :placeholder="inputMode.placeholder"
            :disabled="busy"
            type="textarea"
            @update:model-value="setText"
          />
        </BaseForm>
        <text
          v-if="!example"
          class="speech-count"
          :class="{ 'speech-count--invalid': length > limit }"
        >
          {{ length }} / {{ limit }} 字符
        </text>
        <view
          v-if="samples.length"
          class="speech-options"
          aria-label="本点例字词"
        >
          <BaseButton
            v-for="sample in samples"
            :key="sample.text + sample.ipa"
            :text="sample.text"
            size="small"
            variant="ghost"
            :disabled="busy"
            @click="chooseSample(sample)"
          />
        </view>
        <view>
          <text class="speech-label">
            朗读方式
          </text>
          <view
            class="speech-options"
            role="group"
            aria-label="朗读方式"
          >
            <BaseButton
              v-for="item in shownStyles"
              :key="item.value"
              :text="item.label"
              :variant="style === item.value ? 'primary' : 'ghost'"
              :aria-pressed="style === item.value ? 'true' : 'false'"
              :disabled="busy"
              size="small"
              @click="chooseStyle(item.value)"
            />
          </view>
          <text class="speech-note speech-note--mode">
            {{ styleHelp }}
          </text>
        </view>
        <BaseButton
          block
          :loading="busy"
          :disabled="busy || !canGenerate"
          :text="generateLabel"
          @click="generate"
        />
        <view
          v-if="problem"
          class="speech-problem"
          role="alert"
        >
          <text>{{ problem }}</text>
          <text v-if="missing.length">
            音库缺项 {{ missing.join('、') }}
          </text>
          <BaseButton
            v-if="offerTextFallback"
            text="按汉字另试"
            variant="ghost"
            @click="chooseNotation('text')"
          />
        </view>
        <view
          v-if="choices.length"
          class="speech-options"
          role="group"
          aria-label="选择一个读音"
        >
          <BaseButton
            v-for="choice in choices"
            :key="choice.ipa"
            class="speech-choice"
            :aria-label="readingChoiceLabel(choice)"
            :disabled="!choice.supported || busy"
            size="extra-small"
            :variant="expectedIpa === choice.ipa ? 'primary' : 'ghost'"
            :aria-pressed="String(expectedIpa === choice.ipa)"
            @click="applyReading(choice)"
          >
            <text class="speech-choice__reading">
              {{ readingChoiceLabel(choice, false) }}
            </text>
            <ReadingStratumBadge
              v-if="choice.literary"
              stratum="literary"
            />
          </BaseButton>
        </view>
        <BaseButton
          v-if="example && !demonstration"
          text="返回本调拼音"
          variant="ghost"
          :disabled="busy"
          @click="chooseNotation('pinyin')"
        />
      </view>

      <view
        v-if="result"
        class="speech-panel speech-result"
        aria-live="polite"
      >
        <view class="speech-label">
          {{ siteLabel }} · {{ result.audio_type === 'parametric_approximation' ? '近似试音' : '合成结果' }}
        </view>
        <ReadingHeadword
          v-if="regionalSpelling && resultWriting"
          :writing="resultWriting"
          :entry="{}"
          :variant="{ plan_romanization: regionalSpelling }"
          compact
          hide-source
        />
        <text
          v-else-if="regionalSpelling"
          class="speech-label"
        >
          {{ regionalSpelling }}
        </text>
        <text
          v-if="!isCity && spellingCaption"
          class="speech-note"
        >
          {{ spellingCaption }}
        </text>
        <text
          v-if="fallbackNote"
          class="speech-note"
        >
          {{ fallbackNote }}
        </text>
        <text
          v-if="result.sources?.length"
          class="speech-note"
        >
          {{ result.sources.join('；') }}
        </text>
        <view>
          <text class="speech-note">
            {{ resultIpaLabel }}
          </text>
          <view>
            <InlinePhonetic
              ref="preview"
              source-type="synthetic"
              :prepared-speech="result"
              :label="resultIpaLabel + ' ' + result.ipa"
              size="lg"
              @play="playbackProblem = ''"
              @error="failPlayback"
              @expired="playbackProblem = '试听已过期，请重新生成语音。'"
            >
              <text class="speech-result__ipa">
                {{ result.ipa }}
              </text>
            </InlinePhonetic>
          </view>
        </view>
        <text
          v-if="playbackProblem"
          class="speech-problem"
          role="alert"
        >
          {{ playbackProblem }}
        </text>
      </view>
    </view>
  </PageShell>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseField from '@/components/BaseField.vue';
import BaseForm from '@/components/BaseForm.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import PageShell from '@/components/PageShell.vue';
import SpeechSitePicker from '@/components/SpeechSitePicker.vue';
import ReadingHeadword from '@/components/lexicon/ReadingHeadword.vue';
import { hanCharacters, schemeSpelling } from '@/utils/pronunciationAlignment';
import {
  CITY_DIALECT, CITY_SPEECH_LIMIT, getAccentVoices, synthesizeAccentSpeech,
  synthesizeCitySpeech, takeCitySpeechDraft,
} from '@/services/citySpeech';
import { primaryAccent } from '@/utils/readingPreference';
import { resolveDialect } from '@/services/guantou';
import { readAccentCode } from '@/utils/accentCode';
import { ROUTES } from '@/services/navigation';
import { useDialectCapabilities } from '@/services/dialectCapabilities';
import ReadingStratumBadge from '@/components/lexicon/ReadingStratumBadge.vue';
import InlinePhonetic from '@/components/lexicon/InlinePhonetic.vue';

const notations = [
  {
    value: 'text', label: '汉字', placeholder: '输入要朗读的汉字', defaultStyle: 'connected',
  },
  {
    value: 'ipa',
    label: '国际音标（IPA）',
    placeholder: '输入带声调的音节',
    help: '输入带调值的音标，音节用空格分开。',
    defaultStyle: 'citation',
  },
  {
    value: 'pinyin',
    label: '莆仙话拼音',
    placeholder: '输入带声调的音节',
    help: '输入带 1–7 调号的音节，音节用空格分开。',
    defaultStyle: 'citation',
  },
];
const styles = [
  { value: 'connected', label: '连读' },
  { value: 'citation', label: '逐字' },
];
const exampleStyles = [
  { value: 'citation', label: '逐字本调' },
  { value: 'connected', label: '连贯朗读' },
];
const city = { id: 'putian-city', dialect_code: CITY_DIALECT, label: '莆田 · 城里' };

const errorsByStatus = {
  400: '请检查输入格式后重试。',
  422: '部分内容暂时无法合成。',
  429: '操作过于频繁，请稍后再试。',
  503: '语音合成暂不可用，请稍后重试。',
};

function safeAudioUrl(value) {
  return typeof value === 'string' && /^https?:\/\/[^\s]+$/iu.test(value);
}

export default {
  components: {
    BaseButton,
    BaseField,
    BaseForm,
    BaseLoading,
    EmptyState,
    PageShell,
    SpeechSitePicker,
    InlinePhonetic,
    ReadingStratumBadge,
    ReadingHeadword,
  },
  setup() { return { caps: useDialectCapabilities('all') }; },
  data() {
    return {
      styles,
      limit: CITY_SPEECH_LIMIT,
      backRoute: ROUTES.search,
      example: null,
      exampleResults: {},
      notation: 'text',
      style: 'connected',
      drafts: { text: '', ipa: '', pinyin: '' },
      busy: false,
      sequence: 0,
      result: null,
      problem: '',
      missing: [],
      offerTextFallback: false,
      playbackProblem: '',
      dialectCode: CITY_DIALECT,
      verifiedCode: '',
      selectedLabel: '',
      regionalSites: [],
      catalogLoading: false,
      catalogFailed: false,
      expectedIpa: '',
      choices: [],
    };
  },
  computed: {
    demonstration() { return !!this.example && this.notation === 'pinyin'; },
    resultIpaLabel() {
      if (this.result?.reading_strategy === 'whole_word') return '整词连读音标（IPA）';
      if (this.result?.reading_strategy === 'dictionary_fallback') return '分段试音音标（IPA）';
      if (this.isCity) return '音库合成音标（IPA）';
      return this.style === 'connected' ? '连读音标（IPA）' : '试音音标（IPA）';
    },
    resultWriting() {
      const writing = this.notation === 'text' ? this.text.trim() : this.result?.text;
      return hanCharacters(writing).length ? writing : '';
    },
    regionalSpelling() {
      if (this.isCity) return '';
      const spelling = schemeSpelling(this.result?.spelling);
      if (!spelling.complete) return '';
      if (this.resultWriting && spelling.text.split(' ').length !== hanCharacters(this.resultWriting).length) {
        return '';
      }
      return spelling.text;
    },
    fallbackNote() {
      if (this.result?.reading_strategy === 'whole_word') return '按本点整词连读记音合成。';
      if (this.result?.reading_strategy !== 'dictionary_fallback') return '';
      const letters = this.result.literary_fallback || [];
      return letters.length
        ? `未收词片段按本点字音试读。采用文读的字为${letters.join('、')}。`
        : '未收词片段按本点已核实的字音试读。';
    },
    spellingCaption() {
      if (['whole_word', 'dictionary_fallback'].includes(this.result?.reading_strategy)) return '';
      if (!this.regionalSpelling) {
        return this.style === 'connected' ? '仅有连读记音，逐字本调待核。' : '本点拼音待核。';
      }
      return this.result?.spelling_note || '逐字本调';
    },
    isCity() { return this.dialectCode === CITY_DIALECT; },
    allSites() {
      return [
        ...(this.caps.hasCityTts ? [city] : []),
        ...(this.caps.hasAccentTts ? this.regionalSites : []),
      ];
    },
    activeSite() { return this.allSites.find((site) => site.dialect_code === this.dialectCode); },
    siteLabel() {
      const path = this.dialectCode.split('.').slice(2).join(' · ');
      return this.activeSite?.label || this.selectedLabel || path || '选择口音';
    },
    notations() {
      if (this.isCity) return notations;
      return notations.filter(({ value }) => this.activeSite?.notations?.includes(value));
    },
    inputMode() {
      const mode = this.notations.find(({ value }) => value === this.notation) || notations[0];
      if (this.isCity) return mode;
      const [sample] = this.samples;
      const examples = {
        text: sample?.text || '输入本点字词',
        ipa: this.activeSite?.examples?.[0]?.ipa || '输入本点音标',
        pinyin: '输入当地字表中的带调拼音',
      };
      return { ...mode, help: '', placeholder: examples[mode.value] };
    },
    samples() {
      return this.notation === 'text'
        ? (this.activeSite?.examples || []).filter((row) => row.style === this.style)
        : [];
    },
    text() { return this.drafts[this.notation]; },
    length() { return Array.from(this.text.trim()).length; },
    shownStyles() {
      if (this.demonstration) return exampleStyles;
      if (this.isCity) return styles;
      return styles.filter(({ value }) => this.activeSite?.styles.includes(value)
        && (this.notation === 'text' || value === 'citation'));
    },
    canGenerate() {
      return !!this.activeSite && this.length > 0 && this.length <= this.limit
        && this.shownStyles.some(({ value }) => value === this.style);
    },
    intro() {
      if (!this.activeSite) return '';
      if (this.demonstration) return '按词条本调拼音试读。自然说法请听词条里的乡音录音。';
      if (this.example) return '这次按汉字试读。音库读音可能和词条不同。';
      if (!this.isCity) return this.activeSite?.detail || '';
      if (this.catalogFailed) return '城里音库可单独使用。其他点位资料暂时未能加载。';
      return '合成语音可作读音参考。实际说法以当地人的录音为准。';
    },
    generateLabel() {
      if (this.busy) return '正在生成…';
      return this.example ? '生成试听' : '生成语音';
    },
    styleHelp() {
      if (this.demonstration) return '两种节奏都按所示拼音查音库。实际连读可查词条音标和乡音录音。';
      if (!this.isCity) {
        if (this.notation !== 'text') return '按输入的本点标音试读。';
        if (this.style === 'connected' && !this.activeSite?.styles.includes('connected')) return '此点缺少整词连读记音，可选择逐字试音。';
        return this.style === 'connected'
          ? '优先使用本点整词记音。未收词片段优先试读本点文读。'
          : '按本点书面本调试读。未收词片段优先使用本点文读。';
      }
      if (this.notation === 'text') return '优先使用音库的整词读法，未收词片段优先使用本点文读。';
      return '连读保留输入的调值，逐字在音节之间停顿。';
    },
  },
  onLoad(options = {}) {
    const draft = takeCitySpeechDraft();
    const preference = primaryAccent();
    const queryCode = readAccentCode(options.accent);
    this.dialectCode = draft?.citation ? CITY_DIALECT
      : (draft?.dialectCode || queryCode || preference?.qualified_code || CITY_DIALECT);
    if (options.accent && !queryCode && !draft?.dialectCode && !draft?.citation) {
      this.dialectCode = '';
      this.selectedLabel = '无法识别的点位';
    }
    if (preference?.qualified_code === this.dialectCode && preference.id) {
      this.verifiedCode = this.dialectCode;
    }
    this.style = draft?.style || (this.isCity ? 'connected' : 'citation');
    this.expectedIpa = draft?.expectedIpa || '';
    this.drafts.text = draft?.writing || draft?.text || '';
    if (draft?.citation) {
      this.example = draft;
      this.notation = 'pinyin';
      this.style = 'citation';
      this.drafts.pinyin = draft.citation;
    }
    if (this.caps.hasAccentTts) this.loadVoices();
  },
  watch: {
    'caps.hasAccentTts': function refreshVoices(enabled) {
      if (enabled) this.loadVoices();
    },
    activeSite(site) {
      if (!site) this.clearResult();
    },
  },
  onHide() {
    this.leavePage();
  },
  onUnload() {
    this.leavePage();
  },
  beforeUnmount() {
    this.leavePage();
  },
  methods: {
    readingChoiceLabel(choice, full = true) {
      const spelling = schemeSpelling(choice.spelling);
      return [
        spelling.complete ? spelling.text : '', choice.ipa, choice.tone,
        full && choice.literary ? '文读' : '',
      ].filter(Boolean).join(' · ');
    },
    async loadVoices() {
      if (this.catalogLoading) return;
      this.catalogLoading = true;
      this.catalogFailed = false;
      try {
        const data = await getAccentVoices();
        if (!Array.isArray(data?.sites)) throw new Error('invalid voice catalog');
        this.regionalSites = data.sites;
      } catch {
        this.catalogFailed = true;
      } finally {
        this.catalogLoading = false;
      }
      const code = this.dialectCode;
      if (!this.activeSite && this.verifiedCode !== code && readAccentCode(code)) {
        try {
          const dialect = await resolveDialect(code);
          if (this.dialectCode === code && dialect?.qualified_code) {
            this.dialectCode = dialect.qualified_code;
            this.verifiedCode = dialect.qualified_code;
          }
        } catch { /* Unverified point names are excluded from share links. */ }
      }
    },
    publicShareOptions() {
      const confirmed = this.verifiedCode && this.verifiedCode === this.dialectCode;
      const verified = this.activeSite || confirmed;
      return verified ? { accent: this.dialectCode } : {};
    },
    chooseSite({ code, label }) {
      if (this.busy || code === this.dialectCode) return;
      this.clearResult();
      this.dialectCode = code;
      this.selectedLabel = label;
      this.verifiedCode = code;
      this.example = null;
      this.exampleResults = {};
      this.expectedIpa = '';
      this.notation = 'text';
      this.drafts.ipa = '';
      this.drafts.pinyin = '';
      this.style = this.isCity ? 'connected' : 'citation';
    },
    chooseSample(sample) {
      if (this.busy) return;
      this.setText(sample.text);
      this.expectedIpa = sample.ipa;
    },
    applyReading(choice) {
      if (!choice.supported || this.busy) return;
      this.expectedIpa = choice.ipa;
      this.generate();
    },
    chooseNotation(notation) {
      if (this.busy || notation === this.notation) return;
      if (this.example && !(notation === 'pinyin' || (notation === 'text' && this.offerTextFallback))) return;
      this.notation = notation;
      this.style = this.isCity ? this.inputMode.defaultStyle : 'citation';
      this.expectedIpa = '';
      this.clearResult();
    },
    chooseStyle(style) {
      if (this.busy || style === this.style) return;
      this.style = style;
      this.expectedIpa = '';
      this.clearResult();
      const stored = this.exampleResults[style];
      if (this.demonstration && stored?.expiresAt > Date.now()) this.result = stored;
    },
    setText(text) {
      if (this.example || this.busy) return;
      this.drafts[this.notation] = text;
      this.expectedIpa = '';
      this.clearResult();
    },
    clearResult(keepChoices = false) {
      this.stopPlayback();
      this.result = null;
      this.problem = '';
      this.missing = [];
      if (!keepChoices) this.choices = [];
      this.offerTextFallback = false;
      this.playbackProblem = '';
    },
    async generate() {
      if (this.busy || !this.canGenerate) return;
      this.clearResult(this.choices.some((choice) => (
        choice.supported && choice.ipa === this.expectedIpa
      )));
      this.busy = true;
      this.sequence += 1;
      const { sequence, style, notation } = this;
      try {
        if (!this.example && await this.$refs.form.validate() !== true) return;
        if (sequence !== this.sequence || !this.activeSite) return;
        const args = {
          notation, style, text: this.text.trim(), expectedIpa: this.expectedIpa,
        };
        let output;
        if (!this.isCity) output = await synthesizeAccentSpeech(this.activeSite, args);
        else if (this.expectedIpa) {
          output = await synthesizeCitySpeech({
            notation: 'ipa', style: 'citation', text: this.expectedIpa, expectedIpa: this.expectedIpa, exactIpa: true,
          });
        } else output = await synthesizeCitySpeech(args);
        if (sequence !== this.sequence || !this.activeSite) return;
        if (!safeAudioUrl(output?.url) || typeof output.ipa !== 'string' || !output.ipa.trim()
          || !(output.expires_in > 0)
          || (this.expectedIpa && output.ipa.normalize('NFC') !== this.expectedIpa.normalize('NFC'))
          || (!this.isCity && (output.dialect_code !== this.dialectCode
            || output.site !== this.activeSite.id || output.audio_type !== 'parametric_approximation'))) {
          this.problem = '暂未收到可播放的语音，请重新生成。';
          return;
        }
        this.result = { ...output, expiresAt: Date.now() + output.expires_in * 1000 };
        if (this.demonstration) this.exampleResults[style] = this.result;
      } catch (error) {
        if (sequence !== this.sequence || !this.activeSite) return;
        const { detail, missing } = error?.payload || {};
        if (!this.isCity && error?.payload?.reason === 'ambiguous') this.choices = error.payload.choices || [];
        if (this.demonstration && error?.statusCode === 422) {
          this.problem = '莆田城里音库暂不支持这组本调拼音。';
          this.offerTextFallback = !!this.example.writing;
        } else {
          this.problem = detail || errorsByStatus[error?.statusCode] || '暂时无法生成语音，请稍后重试。';
        }
        this.missing = Array.isArray(missing) ? missing.filter((item) => typeof item === 'string') : [];
      } finally {
        if (sequence === this.sequence) this.busy = false;
      }
    },
    failPlayback() {
      this.playbackProblem = '播放失败，请重新试听或生成语音。';
    },
    stopPlayback() {
      this.$refs.preview?.stopPlayback?.();
    },
    leavePage() {
      this.sequence += 1;
      this.busy = false;
      this.stopPlayback();
    },
  },
};
</script>

<style scoped>
.speech-page,
.speech-panel {
  display: grid;
  min-width: 0;
  gap: var(--space-3);
}
.speech-page {
  width: 100%;
  max-width: 42rem;
  margin-inline: auto;
  line-height: 1.6;
}
.speech-panel {
  padding: var(--space-3);
  border: 1rpx solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
  overflow-wrap: anywhere;
}
.speech-panel--intro {
  gap: var(--space-1);
  border-top: 4rpx solid var(--accent-color);
  padding: var(--space-4);
}
.speech-title {
  font-size: 48rpx;
  font-weight: 750;
  line-height: 1.25;
}
.speech-label {
  color: var(--text-color);
  font-weight: 700;
}
.speech-options {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
  margin-top: var(--space-1);
}
.speech-options :deep(.base-button) {
  min-height: 72rpx;
  margin: 0;
}
.speech-options :deep(.base-button.speech-choice) {
  max-width: 100%;
  height: auto;
  white-space: normal;
}
.speech-choice__reading {
  min-width: 0;
  white-space: normal;
  overflow-wrap: anywhere;
}
.speech-choice :deep(.reading-stratum) { background: var(--surface-color); }
.speech-note,
.speech-count {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}
.speech-note--mode {
  display: block;
  margin-top: var(--space-1);
}
.speech-count {
  justify-self: end;
}
.speech-count--invalid {
  color: var(--danger-color);
}
.speech-result__ipa,
.speech-input__value {
  font-size: var(--font-size-lg);
}
.speech-problem {
  display: grid;
  gap: var(--space-1);
  padding: var(--space-2);
  border-radius: var(--radius-md);
  color: var(--text-color);
  background: var(--danger-subtle-color);
  overflow-wrap: anywhere;
}
</style>
