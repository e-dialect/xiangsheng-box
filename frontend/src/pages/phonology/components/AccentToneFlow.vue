<template>
  <view class="flow">
    <view
      v-for="sample in measured"
      :key="sample.key"
      class="flow-summary"
    >
      <text class="flow-title">
        {{ sample.label }} · 实测字音
      </text>
      <view
        v-for="metric in sample.metrics"
        :key="metric.label"
        class="flow-stat"
      >
        <text>{{ metric.label }} {{ metric.count }}/{{ sample.common }}</text>
        <text>{{ metric.percent }}</text>
        <view
          class="flow-track"
          aria-hidden="true"
        >
          <view
            class="flow-fill"
            :style="{ width: metric.percent }"
          />
        </view>
      </view>
      <text>{{ sample.source }} · 限两个采点共有的读项</text>
    </view>
    <view class="flow-actions">
      <text class="flow-title">
        单字本调对应
      </text>
      <BaseButton
        variant="ghost"
        size="small"
        :text="editing ? '收起' : '自选例字'"
        :aria-expanded="String(editing)"
        @click="editing = !editing"
      />
    </view>
    <template v-if="editing">
      <BaseField
        v-model="input"
        name="characters"
        aria-label="自选例字"
        placeholder="输入 1～32 个汉字"
        :maxlength="64"
        :error="error"
        @confirm="lookup"
      />
      <view class="flow-actions">
        <BaseButton
          size="small"
          :loading="busy"
          text="查两地本调"
          @click="lookup"
        />
        <BaseButton
          v-if="custom"
          size="small"
          variant="text"
          text="清除自选"
          @click="reset"
        />
      </view>
    </template>
    <template v-if="flows.length">
      <text>{{ custom ? '自选' : '本站' }}例字中有 {{ count }} 字可比，按方案调号连线。仅取两地各有一条本调且读音层次标记一致的字。</text>
      <view class="flow-sides">
        <text>{{ names[0] }}</text>
        <text>{{ names[1] }}</text>
      </view>
      <!-- #ifdef H5 -->
      <view class="flow-canvas">
        <svg
          class="flow-graph"
          viewBox="0 0 300 196"
          preserveAspectRatio="none"
          aria-hidden="true"
        >
          <g
            v-for="line in links"
            :key="line.key"
            :class="{ 'flow-selected': selected?.key === line.key }"
            class="flow-link"
            @click.stop="select(line.key)"
          >
            <path
              :d="line.path"
              fill="none"
              stroke="currentColor"
              :stroke-width="line.weight"
            />
            <path
              :d="line.path"
              fill="none"
              stroke="transparent"
              stroke-width="14"
            />
          </g>
        </svg>
        <text
          v-for="label in labels"
          :key="label.key"
          class="flow-mark"
          :style="label.style"
        >
          {{ label.tone }}
        </text>
      </view>
      <!-- #endif -->
      <view
        class="flow-actions"
        role="group"
        aria-label="选择两地调号对应"
      >
        <BaseButton
          v-for="flow in flows"
          :key="flow.key"
          size="small"
          :variant="selected?.key === flow.key ? 'primary' : 'ghost'"
          :aria-pressed="String(selected?.key === flow.key)"
          :text="flow.label + ' · ' + flow.examples.length + ' 字'"
          @click="select(flow.key)"
        />
      </view>
      <view
        v-if="selected"
        class="flow-examples"
      >
        <view
          v-for="example in selected.examples"
          :key="example.char"
          class="flow-example"
        >
          <text>{{ example.a }}</text>
          <text class="flow-char">
            {{ example.char }}
          </text>
          <text>{{ example.b }}</text>
        </view>
        <BaseButton
          v-if="queue.length || playing"
          size="small"
          variant="ghost"
          :text="playing ? '停止连播' : '左右交替听词条实录'"
          @click="toggle"
        />
        <text
          role="status"
          aria-live="polite"
        >
          {{ notice }}
        </text>
      </view>
    </template>
    <text v-else-if="custom || rows.length">
      暂无两地都能确定单字本调的例字，可换一组字试试。
    </text>
    <text v-else>
      选择例字，对照两地的单字本调。
    </text>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseField from '@/components/BaseField.vue';
import { lookupCharacterReadings } from '@/services/entryRecording';
import { canPlayRecording, forgetUnavailable } from '@/services/playbackAvailability';
import audioPlayer from '@/services/audioPlayer';
import { isHan } from '@/utils/pronunciationAlignment';
import { surveyMetrics, toneFlows } from '../services/toneCorrespondence';

let sequence = 0;

export default {
  components: { BaseButton, BaseField },
  props: {
    catalog: { type: Object, required: true },
    left: { type: Object, required: true },
    right: { type: Object, required: true },
    names: { type: Array, required: true },
    rows: { type: Array, required: true },
    active: Boolean,
  },
  data() {
    sequence += 1;
    return {
      editing: false,
      input: '',
      busy: false,
      error: '',
      custom: null,
      request: 0,
      chosen: '',
      available: {},
      playing: '',
      prefix: `tone-flow-${sequence}-`,
      checking: false,
      check: 0,
      failed: false,
    };
  },
  computed: {
    measured() { return surveyMetrics(this.catalog, this.left.code, this.right.code); },
    flows() { return toneFlows(this.custom || this.rows, this.left, this.right); },
    count() { return this.flows.reduce((sum, row) => sum + row.examples.length, 0); },
    selected() { return this.flows.find((flow) => flow.key === this.chosen) || this.flows[0]; },
    labels() {
      return ['left', 'right'].flatMap((side, i) => (
        [...new Set(this.flows.map((flow) => flow[side]))].sort().map((tone) => ({
          key: side + tone,
          tone,
          style: { left: i ? '96%' : '4%', top: `${(this.height(side, tone) * 100) / 196}%` },
        }))
      ));
    },
    links() {
      return this.flows.map((flow) => {
        const y = this.height('left', flow.left);
        const end = this.height('right', flow.right);
        return {
          key: flow.key,
          weight: Math.min(7, 1 + Math.sqrt(flow.examples.length)),
          path: `M26 ${y} C144 ${y} 156 ${end} 274 ${end}`,
        };
      }).sort((a, b) => (
        Number(a.key === this.selected?.key) - Number(b.key === this.selected?.key)
      ));
    },
    queue() {
      return (this.selected?.examples || []).flatMap(({ char, recordings }) => (
        recordings.every((id) => this.available[id])
          ? recordings.map((recordingId, i) => ({
            uid: this.prefix + recordingId, recordingId, label: `${char} · ${this.names[i]}`,
          })) : []
      ));
    },
    notice() {
      if (this.failed) return '有实录暂时不能播放，已跳过。';
      if (this.checking) return '正在核对公开实录…';
      if (!this.queue.length) return '暂无可成对播放的词条实录。';
      const current = this.queue.find((item) => item.uid === this.playing);
      return current ? current.label : `有 ${this.queue.length / 2} 字可听两地的词条录音。`;
    },
  },
  watch: {
    flows: {
      immediate: true,
      async handler(flows) {
        this.stop();
        this.chosen = '';
        this.failed = false;
        this.available = {};
        this.check += 1;
        const { check } = this;
        const clips = flows.flatMap((flow) => flow.examples.flatMap((e) => e.recordings));
        const ids = [...new Set(clips)];
        this.checking = ids.length > 0;
        const results = await Promise.all(ids.map(async (id) => [id, await canPlayRecording(id)]));
        if (check !== this.check) return;
        this.available = Object.fromEntries(results);
        this.checking = false;
      },
    },
    active(value) { if (!value) this.stop(); },
  },
  mounted() {
    this.unsubscribe = audioPlayer.subscribe(({ uid }) => {
      this.playing = uid.startsWith(this.prefix) ? uid : '';
    });
  },
  beforeUnmount() {
    this.request += 1;
    this.check += 1;
    this.stop();
    this.unsubscribe?.();
  },
  methods: {
    height(side, tone) {
      const values = [...new Set(this.flows.map((flow) => flow[side]))].sort();
      return ((values.indexOf(tone) + 0.5) * 196) / values.length;
    },
    async lookup() {
      const chars = [...this.input.trim()];
      if (!chars.length || chars.length > 32 || !chars.every(isHan)) {
        this.error = '请输入 1～32 个汉字。';
        return;
      }
      this.request += 1;
      this.stop();
      const { request } = this;
      this.busy = true;
      this.error = '';
      try {
        const rows = await lookupCharacterReadings([...new Set(chars)].join(''));
        if (this.request === request) this.custom = rows;
      } catch {
        if (this.request === request) this.error = '字音读取失败，请重试。';
      } finally {
        if (this.request === request) this.busy = false;
      }
    },
    reset() {
      this.request += 1;
      this.busy = false;
      this.custom = null;
      this.input = '';
      this.error = '';
    },
    select(key) {
      this.stop();
      this.failed = false;
      this.chosen = key;
      if (this.queue.length) this.toggle();
    },
    stop() {
      this.cancel?.();
      this.cancel = null;
      this.playing = '';
    },
    toggle() {
      if (this.playing || !this.active) {
        this.stop();
        return;
      }
      this.failed = false;
      const { queue } = this;
      this.cancel = audioPlayer.playQueue(queue, (error, uid) => {
        this.failed = true;
        const item = queue.find((clip) => clip.uid === uid);
        if (!item) return;
        forgetUnavailable(item);
        this.available[item.recordingId] = false;
      }, { shared: true });
    },
  },
};
</script>

<style scoped>
.flow, .flow-summary, .flow-examples {
  display: grid;
  min-width: 0;
  gap: var(--space-2);
  font-size: var(--font-size-sm);
  color: var(--text-secondary-color);
  overflow-wrap: anywhere;
}
.flow { border-top: 1px solid var(--border-color); padding-top: var(--space-3); }
.flow-title { font-weight: 650; color: var(--text-color); }
.flow-stat, .flow-sides, .flow-actions, .flow-example {
  display: flex; flex-wrap: wrap; justify-content: space-between; gap: 6px; align-items: center;
}
.flow-sides, .flow-example {
  display: grid; grid-template-columns: 1fr 1fr; color: var(--text-color);
}
.flow-example { grid-template-columns: 1fr auto 1fr; }
.flow-sides > :last-child, .flow-example > :last-child { text-align: end; }
.flow-actions { justify-content: flex-start; }
.flow-track { flex-basis: 100%; height: 5px; background: var(--border-color); border-radius: 6px; }
.flow-fill { background: var(--accent-color); height: 100%; border-radius: 6px; }
.flow-char { font-size: var(--font-size-lg); font-weight: 650; }
.flow-canvas { position: relative; }
.flow-mark { position: absolute; transform: translate(-50%, -50%); color: var(--text-color); }
.flow-graph { display: block; width: 100%; height: 160px; color: var(--text-color); }
.flow-link { color: var(--muted-color); cursor: pointer; }
.flow-selected { color: var(--accent-color); }
</style>
