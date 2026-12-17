<template>
  <PageShell
    title="听音查字词"
    :scroll-into-view="scrollTarget"
  >
    <view class="translate-page">
      <view class="translate-card">
        <view class="translate-actions">
          <text class="translate-heading">
            {{ scopeLabel || '全部可查口音' }}
          </text>
          <BaseButton
            v-if="scopeLabel"
            size="small"
            variant="ghost"
            text="查全部口音"
            :disabled="Boolean(working)"
            @click="changeScope('')"
          />
          <BaseButton
            v-if="canChooseAccent"
            variant="ghost"
            size="small"
            text="选择口音"
            :disabled="Boolean(working)"
            @click="showPicker"
          />
        </view>
        <BaseField
          v-model="text"
          label="输入汉字"
          name="translation-text"
          type="textarea"
          placeholder="输入想查读音的词或短句"
          :maxlength="capabilities.max_characters || 64"
          :disabled="Boolean(working)"
          indicator
        />
        <view class="translate-actions">
          <BaseButton
            text="查读音"
            :disabled="!text.trim() || working || capabilities.text_lookup === false"
            :loading="working === 'text'"
            @click="lookupText()"
          />
          <BaseButton
            v-if="canSynthesize"
            text="去语音合成"
            variant="ghost"
            :disabled="Boolean(working)"
            @click="openCitySpeech(text.trim(), scope)"
          />
        </view>
      </view>
      <view class="translate-card">
        <view class="translate-actions">
          <text class="translate-heading">
            {{ phoneSearch ? '听音查字词 · 试用' : '语音识别' }}
          </text>
          <BaseButton
            v-if="dialectCaps.hasQuiz"
            text="不知道自己的口音？"
            size="small"
            variant="ghost"
            @click="goQuiz"
          />
        </view>
        <text
          v-if="phoneSearch"
          class="translate-note"
        >
          用莆仙话读一个字或一个词，看看有哪些可能的写法。暂不支持整句听写或判定声调。
        </text>
        <BaseLoading
          v-if="loadingCapabilities"
          text="正在检查本站语音能力…"
        />
        <view
          v-else-if="availableModes.length"
          class="translate-card__body"
        >
          <view
            v-if="availableModes.length > 1"
            class="translate-actions"
          >
            <BaseButton
              v-for="item in availableModes"
              :key="item.id"
              :text="item.label"
              :variant="mode === item.id ? 'primary' : 'ghost'"
              :disabled="Boolean(working)"
              size="small"
              @click="chooseMode(item.id)"
            />
          </view>
          <template v-if="bySound">
            <text class="translate-note">
              {{ voiceHint }}
            </text>
            <view class="translate-points">
              <BaseButton
                v-for="site in phoneSearch.sites"
                :key="site.code"
                block
                size="small"
                :disabled="Boolean(working)"
                :text="shortLabel(site)"
                :variant="scope === site.code ? 'primary' : 'ghost'"
                @click="changeScope(site.code)"
              />
            </view>
            <view
              v-if="voicePoint"
              class="translate-kinds"
            >
              <BaseButton
                size="small"
                text="单字"
                :variant="kind === 'character' ? 'primary' : 'ghost'"
                :disabled="Boolean(working)"
                @click="changeKind('character')"
              />
              <BaseButton
                v-if="voicePoint.words"
                size="small"
                text="词语"
                :variant="kind === 'word' ? 'primary' : 'ghost'"
                :disabled="Boolean(working)"
                @click="changeKind('word')"
              />
              <text
                v-else
                class="translate-note"
              >
                此处暂时只收录单字
              </text>
            </view>
          </template>
          <AudioCapture
            v-if="canRecord"
            :key="captureKey"
            :max-seconds="bySound ? phoneSearch.max_seconds : 15"
            :ephemeral="true"
            :audio="audio"
            :disabled="Boolean(working)"
            @change="changeAudio"
            @clear="changeAudio({})"
            @error="setVoiceError"
          />
          <text
            v-if="canRecord"
            class="translate-note"
          >
            {{ bySound ? '确认后传至本站临时比对，不保存录音。' : '确认后，录音交由本站的本地识别器处理。' }}
          </text>
          <BaseButton
            v-if="canRecord"
            :text="bySound ? '确认并查找' : '识别这段录音'"
            :disabled="!audio.path || Boolean(working)"
            :loading="working === 'voice'"
            @click="lookupVoice"
          />
        </view>
        <view
          v-else-if="voiceNeedsLogin"
          class="translate-card__body"
        >
          <text class="translate-note">
            {{ loginHint }}
          </text>
          <BaseButton
            text="去登录"
            size="small"
            variant="ghost"
            @click="toLoginPage"
          />
        </view>
        <text
          v-else-if="capabilityError"
          class="translate-note"
        >
          没能连接语音服务。
          <BaseButton
            variant="ghost"
            size="small"
            text="重试"
            @click="loadCapabilities"
          />
        </text>
        <text
          v-else
          class="translate-note"
        >
          本站暂未开放语音识别，可手动输入汉字查读音。
        </text>
        <text
          v-if="phoneSearch"
          class="translate-attribution"
        >
          音素模型 {{ phoneSearch.attribution }}
        </text>
      </view>
      <view
        v-if="suggestions"
        id="translation-candidates"
        aria-live="polite"
      >
        <PhoneMatches
          :result="suggestions"
          :working="Boolean(working)"
          @select="confirmWord"
        />
      </view>
      <view
        v-if="problem"
        id="translation-feedback"
        class="translate-card translate-card--feedback"
        role="alert"
      >
        {{ problem }}
      </view>
      <view
        v-if="result"
        id="translation-results"
        class="translate-results"
        aria-live="polite"
      >
        <text class="translate-heading">
          {{ resultTitle }}
        </text>
        <view
          v-if="result.transcribed"
          class="translate-card translate-card--feedback"
        >
          <text class="translate-note">
            识别文字，待核对
          </text>
          <text>{{ result.text }}</text>
          <BaseButton
            v-if="canSynthesize && result.text"
            text="用这段文字合成语音"
            variant="ghost"
            size="small"
            @click="openCitySpeech(result.text, scope)"
          />
        </view>
        <EmptyState
          v-if="result.status === 'no_match'"
          :title="result.label ? result.label + ' 暂无对应读音' : '本站词库暂无对应读音'"
          description="可缩短输入再查，或到词典检索相关词条。"
          :action-text="result.label ? '查看其他口音' : '去词典搜索'"
          @action="moreResults"
        />
        <BaseButton
          v-if="result.label && result.status === 'partial'"
          text="其他口音里有整词吗？"
          size="small"
          variant="ghost"
          @click="moreResults"
        />
        <view
          v-for="(segment, index) in result.segments"
          :key="index"
          class="translate-card"
        >
          <text class="translate-heading">
            {{ segment.text }}
          </text>
          <text
            v-if="!segment.matches.length"
            class="translate-note"
          >
            这一段暂无对应读音
          </text>
          <view
            v-for="card in lookupCards(segment)"
            :key="card.key"
            class="translate-match"
          >
            <text
              v-if="card.lead.summary"
              class="translate-note"
            >
              {{ card.lead.summary }}
            </text>
            <EntryPhoneticGroup
              v-for="group in lookupGroups(card.lead, segment.text)"
              ref="readingPlayers"
              :key="group.key"
              :group="group"
              compact
              hide-writing
            />
            <view class="translate-actions">
              <InlinePhonetic
                v-for="recording in card.recordings"
                ref="recordingPlayers"
                :key="recording.id"
                :romanization="recordingLabel(recording)"
                :recording-id="recording.id"
                size="sm"
              />
              <BaseButton
                v-if="card.lead.id"
                text="词条详情"
                variant="ghost"
                size="small"
                @click="openMatch(card, segment.text)"
              />
              <BaseButton
                v-if="canSynthesize && card.lead.kind === 'citation' && result.accent"
                text="去试读"
                variant="ghost"
                size="small"
                @click="openCitySpeech(segment.text, result.accent, { style: 'citation' })"
              />
            </view>
          </view>
        </view>
      </view>
      <DialectSelector
        v-if="canChooseAccent"
        v-model:visible="picking"
        title="本次查音的口音"
        initial-mode="accent"
        :dialects="choices"
        :value="chosenId"
        @change="picked"
      />
    </view>
  </PageShell>
</template>

<script>
import { ref } from 'vue';
import AudioCapture from '@/components/AudioCapture.vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseField from '@/components/BaseField.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import DialectSelector from '@/components/DialectSelector.vue';
import EmptyState from '@/components/EmptyState.vue';
import PageShell from '@/components/PageShell.vue';
import EntryPhoneticGroup from '@/components/lexicon/EntryPhoneticGroup.vue';
import InlinePhonetic from '@/components/lexicon/InlinePhonetic.vue';
import { groupEntryPhonetics } from '@/utils/entryPhoneticGrouper';
import { toLoginPage } from '@/routers/login';
import {
  goEntryDetail, openPage, ROUTES,
} from '@/services/navigation';
import { CITY_DIALECT, openCitySpeech } from '@/services/citySpeech';
import { useDialectCapabilities } from '@/services/dialectCapabilities';
import { listAllDialects } from '@/services/guantou';
import { openWrittenForm } from '@/services/lexicon';
import { resolveSessionUserId } from '@/services/session';
import { canonicalDialectCode, isHinghwaDialect, readingLocation } from '@/utils/dialectTree';
import { recordingAccent } from '@/utils/recordingPresentation';
import { primaryAccent } from '@/utils/readingPreference';
import {
  checkedTranslation, lookupTranslation, recognizeTranslation,
  translationCapabilities, voiceSearchCapabilities,
} from '@/services/translation';
import PhoneMatches from './PhoneMatches.vue';

const VOICE_MODES = [
  { id: 'mandarin', label: '普通话语音' },
  { id: 'puxian', label: '莆仙话语音' },
];

function lookupOwner() {
  return String(resolveSessionUserId() || '');
}

const normalized = (value) => (typeof value === 'string' ? value.trim().normalize('NFC') : '');

function exactMatchKey(match) {
  const summary = normalized(match.summary);
  if (!match.id || match.kind === 'citation' || match.readings.length !== 1
    || Object.keys(match).some((name) => ['rank', 'confidence', 'score'].includes(name))
    || !/[\p{L}\p{N}]/u.test(summary) || [...summary].length >= 200
    || /^(?:同|见|參見|参见|另见|义同|俗作|未释|待补)/u.test(summary)) return '';
  const [reading] = match.readings;
  const point = canonicalDialectCode(reading.dialect_code);
  const ipa = normalized(reading.ipa);
  if (!point || !ipa || !reading.ipa_context || !reading.reading_type) return '';
  return JSON.stringify([
    summary, point, ipa, reading.ipa_context, reading.reading_type,
    normalized(reading.plan_romanization), normalized(reading.romanization),
    normalized(reading.base_romanization), normalized(reading.surface_romanization),
  ]);
}

export default {
  components: {
    AudioCapture,
    BaseButton,
    BaseField,
    BaseLoading,
    EmptyState,
    PageShell,
    EntryPhoneticGroup,
    InlinePhonetic,
    DialectSelector,
    PhoneMatches,
  },
  setup() {
    const lookupDialect = ref('');
    return { lookupDialect, dialectCaps: useDialectCapabilities(lookupDialect) };
  },
  data: () => ({
    text: '',
    scrollTarget: '',
    scope: '',
    kind: 'character',
    picking: false,
    choices: [],
    suggestions: null,
    capabilityError: false,
    requestedAccent: '',
    customScope: false,
    active: false,
    capabilities: {},
    mode: '',
    requestedMode: '',
    audio: {},
    loadingCapabilities: true,
    working: '',
    problem: '',
    result: null,
    pageVersion: 0,
    capabilitiesVersion: 0,
    ownerScope: '',
  }),
  computed: {
    canChooseAccent() {
      return Boolean(
        this.capabilities.text_lookup || this.phoneSearch || this.dialectCaps.hasAccents,
      );
    },
    canSynthesize() {
      if (this.scope === CITY_DIALECT) return this.dialectCaps.hasCityTts;
      return this.scope ? this.dialectCaps.hasAccentTts : this.dialectCaps.hasTtsVoices;
    },
    scopeLabel() {
      return this.scope ? readingLocation({ qualified_code: this.scope }) : '';
    },
    chosenId() {
      return this.choices.find((item) => item.qualified_code === this.scope)?.id || null;
    },
    phoneSearch() { return voiceSearchCapabilities(this.capabilities); },
    bySound() { return Boolean(this.phoneSearch && this.mode === 'puxian'); },
    voicePoint() {
      return this.phoneSearch?.sites.find((item) => canonicalDialectCode(item.code) === this.scope);
    },
    captureKey() { return [this.ownerScope, this.mode, this.scope, this.kind].join('|'); },
    canRecord() {
      return this.active && Boolean(this.ownerScope) && !this.loadingCapabilities
        && this.availableModes.some(({ id }) => id === this.mode)
        && (!this.bySound || Boolean(this.voicePoint));
    },
    voiceHint() {
      if (this.voicePoint) return '本次只在下面选中的口音里找。';
      return this.scopeLabel
        ? `${this.scopeLabel}暂未开通听音查字词。可试试下面的口音，不影响账号设置。`
        : '先选择你准备读的口音。';
    },
    loginHint() {
      if (!this.phoneSearch) return '登录后可使用本站的语音识别。';
      const points = this.phoneSearch.sites.map((site) => site.label).join('、');
      return `登录后可以试读。当前收录${points}。`;
    },
    availableModes() {
      return VOICE_MODES.filter(({ id }) => this.capabilities.voice?.[id] === 'available'
        && (id !== 'puxian' || !this.capabilities.phone_search || Boolean(this.phoneSearch)));
    },
    voiceNeedsLogin() {
      return VOICE_MODES.some((item) => this.capabilities.voice?.[item.id] === 'login_required');
    },
    resultTitle() {
      if (this.result?.status === 'transcribed') return '本地识别结果';
      const label = this.result?.label ? `${this.result.label} · ` : '';
      if (this.result?.status === 'partial') return `${label}已收录的片段读音`;
      return `${label}词库查询结果`;
    },
  },
  watch: {
    scope(code) { this.lookupDialect = code || ''; },
  },
  onLoad(options = {}) {
    if (VOICE_MODES.some((item) => item.id === options.mode)) this.requestedMode = options.mode;
    if (typeof options.accent === 'string' && options.accent.length <= 240) {
      try {
        const requested = canonicalDialectCode(decodeURIComponent(options.accent));
        if (isHinghwaDialect(requested)) this.requestedAccent = requested;
      } catch {
        this.requestedAccent = '';
      }
    }
  },
  onShow() {
    this.active = true;
    const owner = lookupOwner();
    if (owner !== this.ownerScope) {
      this.ownerScope = owner;
      this.mode = '';
      this.customScope = false;
      this.changeAudio({});
      this.result = null;
    }
    if (!this.customScope) {
      const preferred = primaryAccent();
      const current = isHinghwaDialect(preferred) ? canonicalDialectCode(preferred.qualified_code) : '';
      this.scope = this.requestedAccent || current;
    }
    this.loadCapabilities();
  },
  onHide() {
    this.clearVoice();
  },
  onUnload() {
    this.clearVoice();
  },
  mounted() {
    // #ifdef H5
    if (typeof document !== 'undefined') {
      document.addEventListener('visibilitychange', this.updateVisibility);
    }
    // #endif
  },
  beforeUnmount() {
    // #ifdef H5
    if (typeof document !== 'undefined') {
      document.removeEventListener('visibilitychange', this.updateVisibility);
    }
    // #endif
    this.clearVoice();
  },
  methods: {
    goEntryDetail,
    openCitySpeech,
    toLoginPage,
    goQuiz() { openPage(ROUTES.accents, { tab: 'quiz' }); },
    shortLabel(site) {
      return site.label.replace(/\s*·\s*/gu, '');
    },
    updateVisibility() {
      if (!this.active) return;
      if (document.hidden) this.clearVoice(false);
      else this.loadCapabilities();
    },
    async showPicker() {
      const { pageVersion } = this;
      try {
        const rows = this.choices.length ? this.choices : await listAllDialects();
        if (pageVersion !== this.pageVersion) return;
        this.choices = rows.filter(isHinghwaDialect);
        this.picking = true;
      } catch {
        if (pageVersion === this.pageVersion) this.problem = '暂时无法加载口音列表';
      }
    },
    picked({ dialect }) {
      if (isHinghwaDialect(dialect)) this.changeScope(dialect.qualified_code);
    },
    changeScope(code) {
      const scope = canonicalDialectCode(code);
      if (this.working || (scope && !isHinghwaDialect(scope))) return;
      this.customScope = true;
      if (this.scope === scope) return;
      this.scope = scope;
      if (!this.voicePoint?.words) this.kind = 'character';
      this.changeAudio({});
      this.stopPlayback();
      this.result = null;
    },
    changeAudio(audio) {
      this.audio = audio;
      this.problem = '';
      this.suggestions = null;
    },
    changeKind(kind) {
      const valid = kind === 'character' || (kind === 'word' && this.voicePoint?.words);
      if (valid && !this.working && this.kind !== kind) {
        this.kind = kind;
        this.changeAudio({});
      }
    },
    async loadCapabilities() {
      this.loadingCapabilities = true;
      this.capabilityError = false;
      this.capabilitiesVersion += 1;
      const { capabilitiesVersion, pageVersion, ownerScope } = this;
      const current = () => this.pageVersion === pageVersion
        && this.capabilitiesVersion === capabilitiesVersion && lookupOwner() === ownerScope;
      try {
        const data = await translationCapabilities();
        if (!current()) return;
        if (!data || typeof data.voice !== 'object') throw new Error();
        this.capabilities = data;
        if (!this.voicePoint?.words) this.kind = 'character';
        const preferred = this.availableModes.find((item) => item.id === this.requestedMode);
        this.mode = preferred?.id
          || this.availableModes.find((item) => item.id === 'puxian')?.id
          || this.availableModes[0]?.id || '';
      } catch (error) {
        if (current()) {
          this.capabilities = {};
          this.capabilityError = true;
          this.mode = '';
        }
      } finally {
        if (current()) this.loadingCapabilities = false;
      }
    },
    chooseMode(mode) {
      const enabled = this.availableModes.some(({ id }) => id === mode);
      if (this.working || !enabled || this.mode === mode) return;
      this.mode = mode;
      this.requestedMode = mode;
      this.changeAudio({});
    },
    setVoiceError(error) {
      this.problem = error?.message || '无法录制这段音频';
    },
    confirmWord(word) {
      if (lookupOwner() !== this.ownerScope) {
        this.clearVoice();
        return undefined;
      }
      if (this.working || !this.suggestions?.candidates.some(({ items }) => (
        items.some(({ text }) => text === word)
      ))) return undefined;
      this.text = word;
      return this.lookupText(true);
    },
    lookupText(fromSuggestions = false) {
      if (this.working || !this.text.trim() || this.capabilities.text_lookup === false) {
        return undefined;
      }
      if (!fromSuggestions) this.suggestions = null;
      const { text, scope } = this;
      return this.submit('text', () => lookupTranslation(text, scope), { accent: scope });
    },
    lookupVoice() {
      if (lookupOwner() !== this.ownerScope) {
        this.clearVoice();
        return undefined;
      }
      if (!this.canRecord || !this.audio.path || this.working) {
        return undefined;
      }
      this.suggestions = null;
      const { mode, capabilities, audio } = this;
      const options = { kind: this.kind, accent: this.scope };
      const expected = this.bySound ? { ...options, voice: true, phone: true } : { voice: true };
      const recognize = () => recognizeTranslation(audio, mode, capabilities, options);
      return this.submit('voice', recognize, expected);
    },
    async submit(kind, perform, expected) {
      if (this.working) return;
      const { pageVersion, ownerScope } = this;
      const current = () => this.pageVersion === pageVersion && lookupOwner() === ownerScope;
      const foreground = () => typeof document === 'undefined' || !document.hidden;
      this.working = kind;
      this.scrollTarget = '';
      this.problem = '';
      this.result = null;
      this.stopPlayback();
      try {
        const response = await perform();
        if (!current() || (kind === 'voice' && !foreground())) return;
        const data = checkedTranslation(response, expected);
        if (data.status === 'candidates') this.suggestions = data;
        else this.result = data;
        if (kind === 'voice') this.audio = {};
      } catch (error) {
        if (current() && (kind !== 'voice' || foreground())) {
          this.problem = error.message || '暂时无法查询，请稍后重试';
        }
      } finally {
        if (current()) {
          this.working = '';
          await this.$nextTick();
          if (current() && foreground() && !this.working) {
            if (this.problem) this.scrollTarget = 'translation-feedback';
            else if (this.result) this.scrollTarget = 'translation-results';
            else if (this.suggestions) this.scrollTarget = 'translation-candidates';
          }
        } else if (this.pageVersion === pageVersion) this.clearVoice();
      }
    },
    moreResults() {
      if (this.result.label) {
        this.text = this.result.text;
        this.changeScope('');
        this.lookupText();
        return;
      }
      openPage(ROUTES.search, { keywords: this.result.text });
    },
    recordingLabel({ dialect_code: qualifiedCode, dialect }) {
      return recordingAccent({ qualified_code: qualifiedCode, name: dialect }) || '真人录音';
    },
    exactRecording(match, recording) {
      return match.id && recording.recording_type === 'word' && recording.dialect_code
        && (match.readings || []).filter(
          (row) => row.dialect_code === recording.dialect_code,
        ).length === 1;
    },
    lookupCards(segment) {
      const cards = new Map();
      segment.matches.forEach((match, index) => {
        const key = exactMatchKey(match) || `match-${index}`;
        const card = cards.get(key);
        if (card) {
          card.recordings.push(...match.recordings);
          card.size += 1;
        } else {
          cards.set(key, {
            key, lead: match, size: 1, recordings: [...match.recordings],
          });
        }
      });
      return [...cards.values()].map((card) => {
        const alreadyShown = new Set(card.lead.recordings.filter(
          (recording) => this.exactRecording(card.lead, recording),
        ).map(({ id }) => String(id)));
        return {
          ...card,
          recordings: card.recordings.filter(({ id }) => {
            const key = String(id);
            if (alreadyShown.has(key)) return false;
            alreadyShown.add(key);
            return true;
          }),
        };
      });
    },
    openMatch({ lead, size }, writing) {
      if (size > 1) return openWrittenForm(writing, { entry: lead.id });
      return goEntryDetail(lead.id);
    },
    lookupGroups(match, writing) {
      const variants = (match.readings || []).map((variant) => ({
        ...variant,
        dialect: { qualified_code: variant.dialect_code, name: variant.dialect },
      }));
      // The lookup endpoint only exposes public audio with an accepted primary entry link.
      const recordings = (match.recordings || []).filter((row) => this.exactRecording(match, row))
        .map((row) => ({
          ...row,
          usage_dialect: { qualified_code: row.dialect_code },
          entry_links: [{
            entry_id: match.id, is_current: true, role: 'primary', status: 'accepted',
          }],
        }));
      return groupEntryPhonetics({ id: match.id, writing, pronunciation_variants: variants }, {
        recordings,
      });
    },
    stopPlayback() {
      [this.$refs.readingPlayers, this.$refs.recordingPlayers].flat().forEach((player) => {
        player?.stopPlayback?.();
      });
    },
    clearVoice(leave = true) {
      this.pageVersion += 1;
      if (leave) this.active = false;
      this.picking = false;
      this.working = '';
      this.changeAudio({});
      if (this.result?.transcribed) this.result = null;
      this.stopPlayback();
    },
  },
};
</script>

<style scoped>
.translate-page,
.translate-results,
.translate-card__body {
  display: grid;
  gap: var(--space-3);
}

.translate-page {
  max-width: 42rem;
  margin: 0 auto;
  padding: var(--space-4) var(--space-3);
}

.translate-card {
  display: grid;
  gap: var(--space-2);
  padding: var(--space-3);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
}

.translate-card--feedback {
  color: var(--text-secondary-color);
}

.translate-heading {
  font-weight: 650;
}

.translate-note {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
  line-height: 1.55;
}

.translate-match {
  display: grid;
  gap: var(--space-2);
  padding-top: var(--space-2);
  border-top: 1px solid var(--border-color);
}
.translate-attribution { color: var(--text-secondary-color); font-size: 22rpx; }

.translate-reading {
  display: grid;
  gap: var(--space-1);
  min-width: 0;
}
.translate-actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
}
.translate-points, .translate-kinds {
  display: grid;
  align-items: center;
  gap: var(--space-2);
}
.translate-points { grid-template-columns: repeat(auto-fit, minmax(5.6rem, 1fr)); }
.translate-kinds { grid-template-columns: repeat(2, minmax(0, 1fr)); }
</style>
