<template>
  <view class="quiz">
    <view
      v-if="question && !finished"
      class="sheet"
    >
      <view class="progress">
        <text>第 {{ step }} 题 · 最多 {{ total }} 题</text>
        <text>{{ answered }} 条有效线索</text>
      </view>
      <view class="track">
        <view :style="{ width: (step / total) * 100 + '%' }" />
      </view>
      <view class="headline">
        <text class="glyph">
          {{ sample }}
        </text>
        <text class="title">
          {{ question.title }}
        </text>
      </view>
      <text class="body">
        {{ question.prompt }}
      </text>
      <view
        v-if="canProbe"
        class="probe"
      >
        <BaseButton
          v-if="!record"
          text="读给我听，帮我选"
          variant="ghost"
          size="small"
          @click="openRecorder"
        />
        <template v-else>
          <text class="caption">
            只读“{{ sample }}”。点分析后，本站临时处理这段声音，不保存录音。最后由你选。
          </text>
          <AudioCapture
            :key="question.key"
            :audio="audio"
            :disabled="analysing"
            :max-seconds="5"
            :ephemeral="true"
            @change="audioChanged"
            @clear="audioChanged({})"
            @error="audioProblem = $event.message"
          />
          <view class="actions">
            <BaseButton
              size="small"
              text="分析读音"
              :loading="analysing"
              :disabled="analysing || !audio.path"
              @click="listen"
            />
            <BaseButton
              size="small"
              variant="ghost"
              text="收起"
              @click="resetAudio"
            />
          </view>
          <text
            v-if="suggested || audioProblem"
            aria-live="polite"
            class="hint"
          >
            {{ audioProblem || '听起来像第 ' + suggested + ' 种。和你自己听到的一样吗？' }}
          </text>
        </template>
      </view>
      <view
        v-if="readyExamples.length && !record"
        class="probe quiz-examples"
      >
        <text class="caption">
          点一下听合成示例，选平时最常用的读法。
        </text>
        <view class="actions">
          <BaseButton
            v-for="(item, index) in readyExamples"
            :key="item.optionKey"
            size="small"
            variant="ghost"
            :loading="pendingExample === item.optionKey"
            :text="playingExample === item.optionKey ? '停止 ' + (index + 1) : '听选项 ' + (index + 1)"
            @click="playExample(item)"
          />
        </view>
        <text
          v-if="exampleProblem"
          class="caption"
          role="status"
        >
          {{ exampleProblem }}
        </text>
      </view>
      <view class="choices">
        <view
          v-for="(choice, index) in concreteChoices"
          :key="choice.key"
          class="choice"
          :class="{ 'choice--flagged': suggested === index + 1 }"
          role="button"
          tabindex="0"
          :aria-label="choice.label + '。' + choice.hint"
          @tap="answer(choice.key)"
          @keydown.enter.prevent="answer(choice.key)"
          @keydown.space.prevent="answer(choice.key)"
        >
          <text class="rank">
            {{ index + 1 }}
          </text>
          <view class="choice__content">
            <text class="answer">
              {{ choice.label }}
            </text>
            <text class="caption">
              {{ choice.hint }}
            </text>
          </view>
          <text aria-hidden="true">
            ›
          </text>
        </view>
        <view class="actions">
          <BaseButton
            variant="ghost"
            size="small"
            text="用法混合"
            @click="answer('mixed')"
          />
          <BaseButton
            variant="ghost"
            size="small"
            text="说不准，跳过"
            @click="answer('unsure')"
          />
        </view>
      </view>
      <view class="actions">
        <BaseButton
          v-if="history.length"
          variant="ghost"
          size="small"
          text="上一题"
          @click="back"
        />
        <BaseButton
          v-if="answered >= 3"
          size="small"
          text="先看结果"
          @click="finish"
        />
      </view>
      <text class="caption">
        按平时在家说的方式选。题目随回答变化，选择只在本页使用。
      </text>
    </view>
    <template v-else>
      <view
        class="sheet"
        aria-live="polite"
      >
        <text class="hint">
          {{ answered }} 条有效线索 · {{ groups.length ? '读法相近的片区' : '这次先不猜' }}
        </text>
        <text class="title">
          {{ summary }}
        </text>
        <text class="body">
          {{ result.reason }}
        </text>
        <text
          v-if="check"
          class="profile"
        >
          {{ check }}
        </text>
        <view class="actions">
          <BaseButton
            v-if="question"
            text="继续答"
            size="small"
            @click="finished = false"
          />
          <BaseButton
            v-if="history.length"
            variant="ghost"
            text="改上一题"
            size="small"
            @click="back"
          />
          <BaseButton
            variant="ghost"
            text="再测一次"
            size="small"
            @click="restart"
          />
        </view>
      </view>
      <view
        v-for="group in groups"
        :key="group.key"
        class="sheet"
      >
        <text class="group-title">
          {{ group.title }}
        </text>
        <view
          v-if="group.items.length > 1"
          class="actions"
        >
          <BaseButton
            v-for="row in group.items"
            :key="row.point.code"
            size="small"
            :text="pointName(row.point) || row.point.label"
            :variant="selected[group.key] === row.point.code ? 'primary' : 'ghost'"
            @click="selected[group.key] = row.point.code"
          />
        </view>
        <view
          v-if="!selected[group.key] && group.items.length > 1"
          class="caption"
        >
          这些点都有相近的读法，选一个看看依据。
        </view>
        <view
          v-for="row in shownMatches(group)"
          :key="row.point.code"
          class="explanation"
        >
          <text
            v-if="group.items.length === 1"
            class="caption"
          >
            {{ pointName(row.point) }}
          </text>
          <text class="hint">
            {{ row.matches.length }} 处相近 · {{ row.differences.length }} 处不同
          </text>
          <text
            v-for="item in row.matches"
            :key="item.key"
            class="body"
          >
            {{ matchLabel(item) }}
          </text>
          <text
            v-for="item in row.differences"
            :key="item.key"
            class="caption"
          >
            {{ differenceLabel(item) }}
          </text>
          <text
            v-for="note in evidenceNotes(row)"
            :key="note"
            class="caption"
          >
            {{ note }}
          </text>
          <view class="actions">
            <BaseButton
              size="small"
              text="和别处比"
              @click="$emit('compare', row.point)"
            />
            <BaseButton
              size="small"
              variant="ghost"
              text="设为查词口音"
              @click="$emit('prefer', row.point)"
            />
          </view>
        </view>
      </view>
      <text class="caption">
        测的是几条语音特征。家里人、长期居住地和说话场合都可能影响读法。结果不会改动主方言。
      </text>
    </template>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import AudioCapture from '@/components/AudioCapture.vue';
import { recognizeTranslation, translationCapabilities } from '@/services/translation';
import { onExternalStop, playManaged, stopManagedAudio } from '@/utils/audio';
import { ACCENT_QUESTIONS, nextAccentQuestion, rankAccentProfiles } from '@/utils/accentClues';
import { isZone } from '@/utils/puxianTaxonomy';
import {
  clueLabels, groupedSuggestions, pointName, profileCheck, samples, synthesizeAttestedExample,
} from '../services/accentExperience';

export default {
  name: 'AccentQuiz',
  components: { BaseButton, AudioCapture },
  props: {
    profiles: { type: Array, required: true },
    profile: { type: Object, default: null },
    preference: { type: Object, default: null },
    active: { type: Boolean, default: true },
    signedIn: { type: Boolean, default: false },
    exampleOptions: { type: Object, default: () => ({}) },
  },
  emits: ['compare', 'prefer'],
  data: () => ({
    answers: {},
    history: [],
    selected: {},
    finished: false,
    capabilities: {},
    audio: {},
    record: false,
    analysing: false,
    audioProblem: '',
    generation: 0,
    suggested: 0,
    pendingExample: '',
    exampleProblem: '',
    playingExample: '',
    examplePlaybackVersion: 0,
    sampleNames: clueLabels,
    total: ACCENT_QUESTIONS.length,
  }),
  computed: {
    question() { return nextAccentQuestion(this.profiles, this.answers); },
    sample() { return samples[this.question?.key]; },
    step() { return this.history.length + 1; },
    concreteChoices() {
      return (this.question?.options || []).filter(({ key }) => !['mixed', 'unsure'].includes(key));
    },
    result() { return rankAccentProfiles(this.profiles, this.answers); },
    answered() { return this.result.answered; },
    groups() { return groupedSuggestions(this.result.candidates); },
    summary() {
      if (!this.groups.length) return this.result.status === 'mixed' ? '现有线索指向不一' : '现有线索还不够';
      if (this.groups.length === 1) return `线索接近${this.groups[0].title}`;
      return `有 ${this.groups.length} 个片区的读法相近`;
    },
    check() {
      const location = isZone(this.preference) ? this.preference : this.profile;
      return profileCheck(this.result, location, this.profiles, this.answers);
    },
    canProbe() {
      return this.active && this.signedIn && this.capabilities.voice?.puxian === 'available'
        && this.capabilities.phone_search?.prompts?.[this.question?.key] === this.sample;
    },
    readyExamples() {
      if (!this.active || this.finished || !this.question) return [];
      const specs = this.exampleOptions[this.question.key] || [];
      if (specs.length !== this.concreteChoices.length) return [];
      const ordered = this.concreteChoices.map(({ key }) => (
        specs.find(({ optionKey }) => optionKey === key)
      ));
      return ordered.every((item) => item?.examples?.length) ? ordered : [];
    },
  },
  watch: {
    readyExamples() { this.stopExample(); },
    active: {
      immediate: true,
      handler(active) {
        if (!active) this.resetAudio();
        else if (this.signedIn) {
          translationCapabilities().then((caps) => {
            if (this.active) this.capabilities = caps;
          }).catch(() => {
            this.capabilities = {};
          });
        }
      },
    },
  },
  created() { this.exampleClips = new Map(); },
  mounted() {
    this.unsubscribeExample = onExternalStop((handle) => {
      if (handle === this.exampleHandle) this.playingExample = '';
    });
  },
  beforeUnmount() {
    this.resetAudio();
    this.exampleClips.clear();
    this.unsubscribeExample?.();
  },
  methods: {
    pointName,
    async exampleFor(item, current) {
      // Reuse a fallback only while the same attested points and sounds are
      // offered for this choice. A quota or network error stops the chain.
      const fingerprint = item.examples.map(({ point, sample, sound }) => (
        [point.code, sample, sound?.ipa]
      ));
      const key = JSON.stringify([this.question.key, item.optionKey, fingerprint]);
      const cached = this.exampleClips.get(key);
      if (cached && cached.expiresAt > Date.now()) return cached;
      const clip = await item.examples.reduce((previous, example) => previous.then((saved) => {
        if (saved || !current()) return saved;
        return synthesizeAttestedExample(example).catch((error) => {
          if (error?.statusCode === 422) return null;
          throw error;
        });
      }), Promise.resolve(null));
      if (!current() || !clip) return null;
      const expiresAt = Math.min(clip.expiresAt, Date.now() + 60000);
      this.exampleClips.set(key, { ...clip, expiresAt });
      return clip;
    },
    stopExample() {
      this.examplePlaybackVersion += 1;
      if (this.exampleHandle) stopManagedAudio(this.exampleHandle);
      this.exampleHandle = null;
      this.playingExample = '';
      this.pendingExample = '';
      this.exampleProblem = '';
    },
    async playExample(item) {
      if (this.record || !this.active || !this.readyExamples.includes(item)
        || this.pendingExample === item.optionKey) return;
      const same = this.playingExample === item.optionKey;
      this.stopExample();
      if (same) return;
      const { examplePlaybackVersion } = this;
      const current = () => this.examplePlaybackVersion === examplePlaybackVersion
        && this.active && !this.record && this.readyExamples.includes(item);
      const finish = () => {
        if (current()) this.playingExample = '';
      };
      const unavailable = () => {
        if (!current()) return;
        finish();
        this.exampleProblem = '这条示例暂时无法播放，也可以按平时的说法选择。';
      };
      this.pendingExample = item.optionKey;
      try {
        const sound = await this.exampleFor(item, current);
        if (!current()) return;
        if (!sound) {
          unavailable();
          return;
        }
        this.playingExample = item.optionKey;
        this.exampleHandle = playManaged(sound.url, { onEnded: finish, onError: unavailable });
        if (!this.exampleHandle) unavailable();
      } catch (error) {
        if (current() && error?.statusCode === 429) {
          this.exampleProblem = '试听次数较多，请稍后再听。可以继续答题。';
        } else unavailable();
      } finally {
        if (current()) this.pendingExample = '';
      }
    },
    openRecorder() {
      this.stopExample();
      this.record = true;
    },
    shownMatches(group) {
      if (group.items.length === 1) return group.items;
      return group.items.filter(({ point }) => this.selected[group.key] === point.code);
    },
    matchLabel(item) {
      const basis = item.basis === 'slice' ? '（片区常见）' : '';
      return `${clueLabels[item.key]} · ${item.label}${basis}`;
    },
    differenceLabel(item) {
      const source = item.basis === 'slice' ? '片区常见读法' : '调查点记录';
      return `${clueLabels[item.key]} · 你选了“${item.answerLabel}”，${source}为“${item.label}”。`;
    },
    evidenceNotes(row) {
      const notes = [...row.matches, ...row.differences].map(({ note }) => note).filter(Boolean);
      return [...new Set(notes)];
    },
    answer(key) {
      if (!this.question || this.finished) return;
      if (!this.question.options.some((option) => option.key === key)) return;
      this.resetAudio();
      const id = this.question.key;
      this.history.push(id);
      this.answers[id] = key;
      if (!this.question) this.finish();
    },
    finish() {
      this.resetAudio();
      this.finished = true;
      this.selected = {};
    },
    back() {
      this.resetAudio();
      this.selected = {};
      delete this.answers[this.history.pop()];
      this.finished = false;
    },
    restart() {
      this.resetAudio();
      this.answers = {};
      this.history = [];
      this.selected = {};
      this.finished = false;
    },
    resetAudio() {
      this.stopExample();
      this.record = false;
      this.audioChanged({});
    },
    audioChanged(clip) {
      this.generation += 1;
      this.analysing = false;
      this.audio = clip;
      this.audioProblem = '';
      this.suggested = 0;
    },
    async listen() {
      if (!this.canProbe || !this.audio.path || this.analysing) return;
      if (Number(this.audio.durationMs) > 5000) {
        this.audioProblem = '请录一段不超过 5 秒的声音。';
        return;
      }
      this.generation += 1;
      const token = this.generation;
      this.analysing = true;
      this.audioProblem = '';
      this.suggested = 0;
      const prompt = this.question.key;
      try {
        const result = await recognizeTranslation(this.audio, 'puxian', this.capabilities, {
          kind: 'probe', prompt,
        });
        if (this.generation !== token) return;
        if (result?.status !== 'clue' || result.prompt !== prompt || !result.requires_confirmation) {
          this.audioProblem = '还没分清这段读音，请按自己的听感选择。';
          return;
        }
        this.suggested = this.concreteChoices.findIndex(({ key }) => key === result.option) + 1;
        if (!this.suggested) this.audioProblem = '还没分清这段读音，请按自己的听感选择。';
      } catch (error) {
        if (this.generation === token) this.audioProblem = error?.message || '没听清，请按自己的听感选择。';
      } finally {
        if (this.generation === token) this.analysing = false;
      }
    },
  },
};
</script>

<style scoped>
.quiz, .sheet, .choices, .explanation, .probe {
  display: flex;
  flex-direction: column;
  gap: 20rpx;
}
.quiz { color: var(--text-color); }
.sheet {
  padding: 36rpx 30rpx;
  border-radius: var(--radius-lg);
  background: var(--surface-color);
}
.progress, .headline, .choice, .actions { display: flex; align-items: center; gap: 18rpx; }
.progress { justify-content: space-between; color: var(--muted-color); font-size: 24rpx; }
.track { height: 7rpx; background: var(--border-color); border-radius: 9rpx; }
.track view { height: 100%; background: var(--accent-color); border-radius: 9rpx; }
.title, .group-title { font-size: 36rpx; font-weight: 700; line-height: 1.35; }
.group-title { font-size: 32rpx; }
.headline { margin-top: 12rpx; }
.glyph {
  padding: 14rpx 21rpx;
  background: var(--accent-subtle-color);
  color: var(--accent-color);
  font-size: 54rpx;
  border-radius: var(--radius-lg);
  font-family: 'Songti SC', SimSun, serif;
  flex-shrink: 0;
}
.actions { flex-wrap: wrap; gap: 12rpx; }
.actions:empty { display: none; }
.choice {
  padding: 22rpx;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  cursor: pointer;
}
.choice--flagged, .choice:focus-visible { border-color: var(--accent-color); }
.choice:active { background: var(--accent-subtle-color); }
.choice__content { flex: 1; display: flex; flex-direction: column; gap: 5rpx; }
.body, .answer { font-size: 28rpx; line-height: 1.55; }
.answer { font-weight: 650; }
.rank, .hint, .profile { color: var(--accent-color); font-weight: 650; font-size: 26rpx; }
.profile {
  padding: 20rpx;
  background: var(--accent-subtle-color);
  border-radius: var(--radius-md);
}
.caption { font-size: 25rpx; color: var(--muted-color); line-height: 1.55; }
.probe { align-items: flex-start; }
</style>
