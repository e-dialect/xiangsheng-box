<template>
  <view class="stream">
    <view
      v-if="features.hasAccents"
      class="station-panel"
    >
      <text class="station-title">
        听 5 秒，猜口音
      </text>
      <BaseLoading
        v-if="loading"
        text="正在挑选公开录音…"
      />
      <EmptyState
        v-else-if="failed"
        title="暂时无法读取口音"
        action-text="再试一次"
        @action="load"
      />
      <template v-else-if="round">
        <BaseButton
          class="challenge-audio"
          shape="circle"
          size="large"
          :title="playLabel"
          :aria-label="playLabel"
          :icon="phase === 'playing' || phase === 'loading' ? 'stop-circle' : 'play-circle'"
          @click="play"
        />
        <text
          v-if="audioFailed"
          class="station-note"
          role="alert"
        >
          这段录音暂不可用，可以跳过。
        </text>
        <view
          class="choices"
          role="group"
          aria-label="选择口音"
        >
          <BaseButton
            v-for="point in round.options"
            :key="point.id"
            :text="point.label"
            shape="rectangle"
            :variant="answer && point.id === round.point.id ? 'primary' : 'ghost'"
            :disabled="!heard || Boolean(answer)"
            @click="choose(point.id)"
          />
        </view>
        <view
          v-if="answer"
          aria-live="polite"
          class="result"
        >
          <text>{{ resultText }} · {{ round.point.label }}</text>
          <BaseButton
            size="small"
            variant="ghost"
            text="完整录音"
            @click="openRecording"
          />
        </view>
        <view class="station-tools">
          <BaseButton
            v-if="!answer"
            size="small"
            variant="ghost"
            text="揭晓"
            :disabled="!heard"
            @click="reveal"
          />
          <BaseButton
            size="small"
            variant="ghost"
            :text="answer ? '下一题' : '跳过'"
            @click="next"
          />
        </view>
      </template>
      <text
        v-else
        class="station-note"
      >
        这个范围暂时凑不齐两个有公开录音的口音点。
      </text>
    </view>
    <view class="station-tools">
      <BaseButton
        v-if="features.hasAccents"
        variant="ghost"
        text="比较两地口音"
        @click="compare"
      />
      <BaseButton
        v-if="features.hasSelfTest && canTest"
        text="20 题水平自测"
        @click="test"
      />
      <BaseButton
        v-if="features.hasHeritage"
        variant="ghost"
        text="查验证书"
        @click="certificate"
      />
    </view>
  </view>
</template>

<script>
import { onHide } from '@dcloudio/uni-app';
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import { loadAccentCatalog } from '@/services/accentCatalog';
import audioPlayer from '@/services/audioPlayer';
import { browsingCode, useDialectCapabilities } from '@/services/dialectCapabilities';
import { observeStationActions, stationActionEnabled } from '@/services/capabilities';
import {
  goAccents, goExams, goRecordingDetail, openPage, ROUTES,
} from '@/services/navigation';

let sequence = 0;
function shuffle(rows) {
  const result = [...rows];
  for (let i = result.length - 1; i > 0; i -= 1) {
    const j = Math.floor(Math.random() * (i + 1));
    [result[i], result[j]] = [result[j], result[i]];
  }
  return result;
}

export default {
  components: { BaseButton, BaseLoading, EmptyState },
  props: { active: { type: Boolean, default: true } },
  setup() {
    sequence += 1;
    const uid = `challenge-${sequence}`;
    onHide(() => audioPlayer.stop(uid));
    return { uid, features: useDialectCapabilities(), code: browsingCode };
  },
  data() {
    return {
      points: [],
      round: null,
      loading: false,
      failed: false,
      version: 0,
      answer: null,
      heard: false,
      phase: 'idle',
      audioFailed: false,
    };
  },
  computed: {
    resultText() {
      if (this.answer === 'reveal') return '答案';
      return this.answer === this.round.point.id ? '答对了' : '这次没猜中';
    },
    canTest() { return stationActionEnabled('self_test'); },
    scope() { return this.active && this.features.hasAccents ? this.code : ''; },
    playLabel() {
      if (this.phase === 'playing') return '停止播放';
      if (this.phase === 'loading') return '取消加载';
      return this.heard ? '再听一次' : '听这段乡音';
    },
  },
  watch: { scope: { immediate: true, handler: 'load' } },
  mounted() {
    this.stopObserving = observeStationActions();
    this.detach = audioPlayer.subscribe(({ uid, phase }) => {
      clearTimeout(this.timer);
      this.phase = uid === this.uid ? phase : 'idle';
      if (this.phase === 'playing') {
        this.heard = true;
        this.timer = setTimeout(() => this.stop(), 5000);
      }
    });
  },
  beforeUnmount() {
    this.version += 1;
    this.stop();
    this.detach?.();
    this.stopObserving?.();
  },
  methods: {
    stop() { clearTimeout(this.timer); audioPlayer.stop(this.uid); },
    async load() {
      this.version += 1;
      const { version, scope } = this;
      this.stop();
      this.points = [];
      this.round = null;
      this.failed = false;
      this.loading = Boolean(scope);
      if (!scope) return;
      try {
        const { dialects } = await loadAccentCatalog();
        if (version !== this.version) return;
        const labels = new Set();
        this.points = dialects.filter((point) => {
          if (!point.id || !point.label || labels.has(point.label)
            || !point.sample_recording_ids?.some((id) => Number.isSafeInteger(id) && id > 0)
            || (scope !== 'all' && !point.code?.startsWith(`${scope}.`) && scope !== point.code)) return false;
          labels.add(point.label);
          return true;
        });
        if (this.points.length > 1) this.next();
      } catch {
        if (version === this.version) this.failed = true;
      } finally { if (version === this.version) this.loading = false; }
    },
    next() {
      this.stop();
      this.audioFailed = false;
      this.answer = null;
      this.heard = false;
      const previous = this.round?.id;
      const choices = shuffle(this.points.flatMap((point) => point.sample_recording_ids
        .filter((id) => Number.isSafeInteger(id) && id > 0 && id !== previous)
        .map((id) => ({ id, point }))));
      const [round] = choices;
      if (!round) { this.round = null; return; }
      const other = shuffle(this.points.filter((point) => point.id !== round.point.id)).slice(0, 2);
      this.round = { ...round, options: shuffle([round.point, ...other]) };
    },
    play() {
      if (!this.round || !this.active) return;
      this.audioFailed = false;
      audioPlayer.togglePlay(this.uid, { recordingId: this.round.id }, () => {
        this.audioFailed = true;
      });
    },
    choose(id) {
      if (this.heard && !this.answer) { this.stop(); this.answer = id; }
    },
    reveal() { this.choose('reveal'); },
    openRecording() { this.stop(); goRecordingDetail(this.round.id); },
    compare() { this.stop(); goAccents(); },
    test() { this.stop(); goExams(); },
    certificate() { this.stop(); openPage(ROUTES.examCertificate); },
  },
};
</script>
<style scoped>
@import './stream.css';
.challenge-audio { justify-self: center; }
.choices { display: grid; gap: var(--space-2); }
.result {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-2);
  color: var(--accent-color);
  font-weight: 650;
}
</style>
