<template>
  <view class="stream">
    <view
      v-if="scope"
      class="station-tools"
    >
      <text
        v-if="localOnly"
        class="station-note"
      >
        {{ pool.length >= 3 ? '空耳乌龙' : '本地手账' }}
      </text>
      <template v-else-if="pool.length >= 3">
        <BaseButton
          v-for="item in modes"
          :key="item.key"
          size="small"
          :variant="mode === item.key ? 'primary' : 'ghost'"
          :aria-pressed="String(mode === item.key)"
          :text="item.text"
          @click="switchMode(item.key)"
        />
      </template>
      <BaseButton
        size="small"
        variant="ghost"
        :text="'手账 (' + (cards.length + words.length) + ')'"
        :aria-pressed="String(drawer)"
        :expanded="drawer"
        @click="drawer = !drawer"
      />
    </view>
    <DetectiveNotebookDrawer
      v-if="drawer"
      :book="book"
      :cards="cards"
      :words="words"
      @clear="clear"
    />
    <text
      v-if="storageError"
      role="alert"
      class="station-note"
    >
      本机存储不可用，手账暂未更新。
    </text>
    <text
      v-if="localOnly"
      class="station-note"
    >
      暂时连不上本站，真人录音需联网后再听。
    </text>
    <MishearingRoundPanel
      v-if="mode === 'story' && rows.length"
      :key="game"
      :rows="rows"
      :unavailable="unavailable"
      :failed-recording="localOnly || audioFailed"
      @listen="listen"
      @demo="demo"
      @lookup="lookup"
      @restart="restart"
      @answer="save"
      @stop="resetAudio"
    />
    <view
      v-else-if="features.hasAccents"
      class="station-panel"
    >
      <view
        v-if="collection.canChooseDifficulty"
        class="station-tools"
      >
        <BaseButton
          v-for="item in levels"
          :key="item.key"
          size="small"
          :variant="difficulty === item.key ? 'primary' : 'ghost'"
          :aria-pressed="String(difficulty === item.key)"
          :text="item.text"
          @click="changeDifficulty(item.key)"
        />
      </view>
      <text class="station-title">
        {{ collection.puxian ? '听 5 秒，猜乡镇口音' : '听音辨音 · 听 5 秒，猜地点' }}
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
        <ClueCardsBar
          v-if="heard && !answer && round.clues.length"
          :clues="round.clues"
          :opened="opened"
          :unavailable="unavailable"
          @flip="flip"
          @demo="demo"
        />
        <view
          v-if="!heard"
          class="preview"
        >
          <text class="station-note">
            先听录音，再选地点
          </text>
          <text
            v-for="point in round.options"
            :key="point.id"
          >
            {{ point.label }}
          </text>
        </view>
        <view
          v-else-if="!answer"
          class="choices"
          role="group"
          aria-label="选择口音"
        >
          <BaseButton
            v-for="point in round.options"
            :key="point.id"
            :text="point.label"
            shape="rectangle"
            variant="ghost"
            @click="choose(point.id)"
          />
        </view>
        <view
          v-if="answer"
          aria-live="polite"
          class="station-panel"
        >
          <text class="station-title">
            {{ resultText }} · {{ round.point.label }}
          </text>
          <text v-if="round.zone">
            {{ round.zone }}
          </text>
          <view
            v-if="round.entry"
            class="stream station-separator"
          >
            <text v-if="round.entry.headword">
              录音关联词条 · {{ round.entry.headword }}
            </text>
            <text v-if="round.entry.gloss">
              {{ round.entry.gloss }}
            </text>
            <BaseButton
              size="small"
              variant="ghost"
              text="去视觉词典看词条"
              @click="openEntry"
            />
          </view>
          <ClueCardsBar
            v-if="round.clues.length"
            revealed
            :clues="round.clues"
            :opened="opened"
            :unavailable="unavailable"
            @demo="demo"
          />
          <view class="station-tools">
            <BaseButton
              size="small"
              text="顺手录我们村读法"
              @click="record"
            />
            <BaseButton
              size="small"
              variant="ghost"
              text="去对比两地口音"
              @click="compare"
            />
            <BaseButton
              size="small"
              variant="ghost"
              text="完整录音"
              @click="openRecording"
            />
          </view>
        </view>
        <view class="station-tools">
          <BaseButton
            v-if="heard && !answer"
            size="small"
            variant="ghost"
            text="揭晓"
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
import {
  loadCachedAccentCatalog, readNotebook, clearNotebook, recordAnswer,
} from '@/services/challengeProgress';
import { productProfile } from '@/services/productProfile';
import { localChallengeAvailable } from '@/utils/challengeScope';
import { ACCENT_QUESTIONS } from '@/utils/accentClues';
import {
  prepareChallenge, buildTownRound, loadMishearings, drawMishearings,
} from '@/utils/challengeEngine';
import { parseIpa, playEdgeReference, stopEdgeReference } from '@/utils/edgeFormantSynth';
import audioPlayer from '@/services/audioPlayer';
import { browsingCode, useDialectCapabilities } from '@/services/dialectCapabilities';
import { observeStationActions, stationActionEnabled } from '@/services/capabilities';
import {
  goRecord, goAccents, goExams, goRecordingDetail, openPage, ROUTES,
} from '@/services/navigation';
import MishearingRoundPanel from './challenge/MishearingRoundPanel.vue';
import DetectiveNotebookDrawer from './challenge/DetectiveNotebookDrawer.vue';
import ClueCardsBar from './challenge/ClueCardsBar.vue';

let sequence = 0;
function canRender(ipa) {
  try { return parseIpa(ipa).length > 0; } catch { return false; }
}

export default {
  components: {
    BaseButton,
    BaseLoading,
    EmptyState,
    MishearingRoundPanel,
    ClueCardsBar,
    DetectiveNotebookDrawer,
  },
  props: { active: { type: Boolean, default: true } },
  setup() {
    sequence += 1;
    const uid = `challenge-${sequence}`;
    const lifetime = {};
    onHide(() => lifetime.stop?.());
    return {
      uid,
      lifetime,
      code: browsingCode,
      features: useDialectCapabilities(browsingCode, { reuseWhenOffline: true }),
    };
  },
  data() {
    return {
      collection: {},
      mode: 'town',
      modes: [{ key: 'town', text: '听音辨镇' }, { key: 'story', text: '空耳乌龙' }],
      levels: [{ key: 'easy', text: '轻松（跨片）' }, { key: 'hard', text: '老乡（邻镇）' }],
      difficulty: 'easy',
      pool: [],
      rows: [],
      game: 0,
      unavailable: [],
      opened: [],
      used: false,
      drawer: false,
      storageError: false,
      book: readNotebook(),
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
      if (this.answer !== this.round.point.id) return '这次没猜中';
      return this.used ? '循音破案' : '一耳识乡音';
    },
    cards() {
      return this.collection.puxian
        ? ACCENT_QUESTIONS.filter((q) => this.book.unlockedClues.includes(q.key)) : [];
    },
    words() {
      return this.pool.filter((q) => this.book.solvedMishearings.includes(q.id))
        .map((q) => q.headword);
    },
    context() {
      return [this.scope, this.localOnly, productProfile.key, productProfile.default_dialect];
    },
    canTest() { return stationActionEnabled('self_test'); },
    localOnly() {
      return this.active
        && localChallengeAvailable(this.features, this.code, productProfile.default_dialect);
    },
    scope() { return this.active && (this.features.hasAccents || this.localOnly) ? this.code : ''; },
    playLabel() {
      if (this.phase === 'playing') return '停止播放';
      if (this.phase === 'loading') return '取消加载';
      return this.heard ? '再听一次' : '听这段乡音';
    },
  },
  watch: { context: { immediate: true, handler: 'load' } },
  mounted() {
    this.lifetime.stop = this.stop;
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
    stop() {
      clearTimeout(this.timer);
      audioPlayer.stop(this.uid);
      stopEdgeReference(this.uid);
    },
    resetAudio() { this.stop(); this.audioFailed = false; },
    async load() {
      this.version += 1;
      const { version, scope } = this;
      const station = productProfile.default_dialect;
      this.resetAudio();
      this.mode = 'town';
      this.pool = [];
      this.unavailable = [];
      this.rows = [];
      this.drawer = false;
      this.book = readNotebook();
      this.storageError = false;
      this.collection = {};
      this.round = null;
      this.difficulty = 'easy';
      this.failed = false;
      this.loading = Boolean(scope);
      if (!scope) return;
      loadMishearings(scope, station).then((pool) => {
        if (version !== this.version) return;
        this.pool = pool;
        if (this.localOnly && pool.length >= 3) this.switchMode('story');
        this.unavailable.push(...pool.filter((q) => !canRender(q.ipa)).map((q) => q.ipa));
      }).catch(() => { /* The town game works without the optional pack. */ });
      try {
        const catalog = await loadCachedAccentCatalog({ localOnly: this.localOnly });
        if (version !== this.version) return;
        this.collection = prepareChallenge(catalog, scope, station);
        if (!this.localOnly && this.mode === 'town') this.next();
      } catch {
        if (version === this.version) this.failed = true;
      } finally { if (version === this.version) this.loading = false; }
    },
    switchMode(mode) {
      if (this.mode === mode) return;
      this.resetAudio();
      this.mode = mode;
      if (mode === 'story') this.restart();
      else this.next();
    },
    restart() {
      this.resetAudio();
      this.game += 1;
      this.rows = drawMishearings(this.pool, this.book.solvedMishearings);
    },
    changeDifficulty(key) {
      if (this.difficulty === key) return;
      this.difficulty = key;
      this.next();
    },
    next() {
      this.resetAudio();
      this.answer = null;
      this.heard = false;
      this.used = false;
      this.opened = [];
      const { points = [], profiles = [] } = this.collection;
      this.round = buildTownRound(points, profiles, {
        difficulty: this.difficulty, previousId: this.round?.id,
      });
      this.round?.clues.forEach((clue) => {
        if (clue.demoIpa && !canRender(clue.demoIpa)) Object.assign(clue, { demoIpa: '' });
      });
    },
    flip(key) {
      this.used = true;
      this.opened = this.opened.includes(key)
        ? this.opened.filter((k) => k !== key) : [...this.opened, key];
    },
    demo(ipa) {
      if (!this.active) return;
      playEdgeReference(this.uid, ipa, {
        onUnavailable: () => { this.unavailable.push(ipa); },
      });
    },
    play() {
      if (this.round) this.listen(this.round.id);
    },
    listen(recordingId) {
      if (!this.active) return;
      stopEdgeReference(this.uid);
      this.audioFailed = false;
      audioPlayer.togglePlay(this.uid, { recordingId }, () => {
        this.audioFailed = true;
      }, { anonymous: true });
    },
    save(result) {
      this.stop();
      this.storageError = false;
      try { this.book = recordAnswer(result); } catch { this.storageError = true; }
    },
    clear() {
      this.storageError = false;
      try { this.book = clearNotebook(); } catch { this.storageError = true; }
    },
    choose(id) {
      if (!this.heard || this.answer) return;
      this.answer = id;
      this.save({
        correct: id === this.round.point.id,
        zeroClue: !this.used,
        clues: this.round.clues.map((c) => c.key),
      });
    },
    record() { this.stop(); goRecord({ dialect_id: this.round.point.id }); },
    lookup(q) {
      this.stop();
      // Current search pages read keywords. Preserve the challenge's q link as well.
      openPage(ROUTES.search, { q, keywords: q });
    },
    reveal() { this.choose('reveal'); },
    openEntry() {
      if (!this.answer || !this.round?.entry) return;
      this.stop();
      openPage(ROUTES.entryDetail, { id: this.round.entry.id });
    },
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
.choices, .preview {
  display: grid;
  gap: var(--space-2);
  text-align: center;
}
.preview {
  padding: var(--space-2);
  background: var(--surface-subtle-color);
  border-radius: var(--radius-md);
}
</style>
