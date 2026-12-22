<template>
  <view
    v-if="nodes.length || center"
    class="star"
  >
    <BaseButton
      v-if="!expanded"
      size="small"
      variant="ghost"
      :text="opened ? '收起星盘' : '字族与星盘'"
      :aria-expanded="String(opened)"
      @click="toggle"
    />
    <template v-if="opened">
      <text class="star__hint">
        单击试听 · 双击换中心 · 实线表示公开关联
      </text>
      <scroll-view
        scroll-x
        class="star__scroll"
      >
        <view
          class="star__chart"
          :style="{ minWidth: chart.size + 'px', height: chart.size + 'px' }"
        >
          <DialectTopologyCanvas
            radial
            star
            :nodes="chart.nodes"
          />
          <view class="star__center">
            {{ center?.label || label }}
          </view>
          <view
            v-for="node in chart.nodes"
            :key="node.key"
            class="star__node"
            :style="{ left: node.x * 100 + '%', top: node.y * 100 + '%' }"
          >
            <BaseButton
              size="small"
              :variant="selected?.key === node.key ? 'primary' : 'ghost'"
              :text="node.label"
              :aria-label="[node.label, node.detail].filter(Boolean).join('，')"
              @click="visit(node)"
            />
          </view>
        </view>
      </scroll-view>
      <text
        v-if="selected || note"
        class="star__note"
        role="status"
      >
        {{ caption }}
      </text>
      <view class="star__actions">
        <BaseButton
          v-if="center"
          text="返回原词"
          size="small"
          variant="ghost"
          @click="reset"
        />
        <BaseButton
          v-if="selected"
          text="换到这里"
          size="small"
          variant="ghost"
          @click="move(selected)"
        />
        <BaseButton
          v-if="selected"
          text="查看详情"
          size="small"
          variant="ghost"
          @click="open"
        />
        <BaseButton
          v-if="canRecord"
          text="补录"
          size="small"
          variant="ghost"
          @click="record"
        />
        <BaseButton
          v-if="nodes.length > limit"
          size="small"
          variant="ghost"
          :text="'下一组 ' + (page + 1) + '/' + pages"
          @click="next"
        />
      </view>
    </template>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import rawRequest from '@/utils/rawRequest';
import audioPlayer from '@/services/audioPlayer';
import { CAPABILITIES, isCapabilityEnabled } from '@/services/capabilities';
import { canPlayRecording, forgetUnavailable } from '@/services/playbackAvailability';
import { goEntryDetail, goRecord } from '@/services/navigation';
import {
  getEntryRelations, listExpressions, listRecommendations, openConcept,
} from '@/services/lexicon';
import DialectTopologyCanvas from './DialectTopologyCanvas.vue';
import { starEntryClips, starLayout, starNodes } from './starGraph';

let instance = 0;

export default {
  components: { BaseButton, DialectTopologyCanvas },
  props: {
    label: { type: String, required: true },
    expressions: { type: Array, default: () => [] },
    concepts: { type: Array, default: () => [] },
    expanded: Boolean,
  },
  data() {
    instance += 1;
    return {
      opened: this.expanded,
      center: null,
      selected: null,
      note: '',
      page: 0,
      limit: 23,
      uid: `star-${instance}`,
      request: 0,
      last: 0,
    };
  },
  computed: {
    nodes() { return this.center?.nodes || starNodes(this.expressions, this.concepts); },
    pages() { return Math.ceil(this.nodes.length / this.limit); },
    chart() {
      const start = this.page * this.limit;
      return starLayout(this.nodes.slice(start, start + this.limit));
    },
    caption() {
      return [this.selected?.label, this.selected?.detail, this.note].filter(Boolean).join(' · ');
    },
    canRecord() {
      return this.note === '暂无可试听的公开实录'
        && this.selected?.kind === 'entry' && this.selected.variantId && this.selected.dialectId
        && !this.selected.ids.length && isCapabilityEnabled(CAPABILITIES.RECORDING);
    },
  },
  watch: {
    nodes(rows) {
      if (this.selected && !rows.some(({ key }) => key === this.selected.key)) {
        this.clearSelection();
      }
      if (this.page >= this.pages) this.page = 0;
    },
  },
  beforeUnmount() { this.clearSelection(); },
  methods: {
    clearSelection() {
      this.request += 1;
      audioPlayer.stop(this.uid);
      this.selected = null;
      this.note = '';
      this.last = 0;
    },
    reset() {
      this.clearSelection();
      this.center = null;
      this.page = 0;
    },
    toggle() {
      this.opened = !this.opened;
      if (!this.opened) this.reset();
    },
    next() {
      this.clearSelection();
      this.page = (this.page + 1) % this.pages;
    },
    async visit(node) {
      const now = Date.now();
      if (node.key === this.selected?.key && now - this.last < 350) {
        this.move(node);
        return;
      }
      this.clearSelection();
      const { request } = this;
      this.selected = node;
      this.last = now;
      this.note = '查找公开实录…';
      try {
        let { ids } = node;
        if (node.kind === 'concept') {
          const result = await listExpressions(node.id, 1);
          if (request !== this.request) return;
          ids = starNodes(result.results || [], []).flatMap((item) => item.ids).slice(0, 8);
        }
        if (node.kind === 'entry' && node.variantId && !ids.length) {
          const entry = await rawRequest.get(`/entries/${node.id}/`, {}, {
            auth: false, visitor: false, loading: false,
          });
          if (request !== this.request) return;
          ids = starEntryClips(node, entry);
          this.selected = { ...node, ids };
        }
        const available = await Promise.all(ids.map((id) => canPlayRecording(id)));
        if (request !== this.request) return;
        const recordingId = ids.find((_, i) => available[i]);
        if (!recordingId) {
          this.note = node.kind === 'concept' ? '本次预览未找到可试听的实录' : '暂无可试听的公开实录';
          return;
        }
        this.note = '真人实录';
        audioPlayer.togglePlay(this.uid, { recordingId }, () => {
          forgetUnavailable({ recordingId });
          if (request === this.request) this.note = '录音暂时无法播放';
        }, { shared: true });
      } catch {
        if (request === this.request) this.note = '暂时无法读取实录';
      }
    },
    async move(node) {
      this.clearSelection();
      const { request } = this;
      this.note = '正在读取关联…';
      try {
        let nodes;
        if (node.kind === 'concept') {
          const [expressions, concepts] = await Promise.all([
            listExpressions(node.id, 1), listRecommendations(node.id),
          ]);
          nodes = starNodes(expressions.results || [], concepts.results || []);
        } else {
          const result = await getEntryRelations(node.id, 1);
          const related = (result.results || []).map((row) => row.expression);
          nodes = starNodes(related, result.concepts || []);
        }
        if (request !== this.request) return;
        if (!nodes.length) {
          this.note = '本页未找到其他公开关联';
          return;
        }
        this.page = 0;
        this.note = '';
        this.center = { label: node.label, nodes };
      } catch {
        if (request === this.request) this.note = '暂时无法读取关联';
      }
    },
    open() {
      const { id, kind } = this.selected;
      this.clearSelection();
      if (kind === 'concept') openConcept(id);
      else goEntryDetail(id);
    },
    record() {
      if (!this.canRecord) return;
      const { id, variantId, dialectId } = this.selected;
      this.clearSelection();
      goRecord({ entry_id: id, pron_id: variantId, dialect_id: dialectId });
    },
  },
};
</script>

<style scoped>
.star {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  min-width: 0;
  gap: var(--space-2);
}
.star__scroll { width: 100%; overflow: hidden; }
.star__chart { position: relative; }
.star__center, .star__node {
  position: absolute;
  transform: translate(-50%, -50%);
  background: var(--surface-color);
  border-radius: var(--radius-lg);
}
.star__center {
  top: 50%;
  left: 50%;
  max-width: 70px;
  color: var(--accent-color);
  font-size: var(--font-size-lg);
  font-weight: 700;
  text-align: center;
  overflow-wrap: anywhere;
}
.star__node :deep(.base-button) {
  min-width: 46px;
  max-width: 70px;
  min-height: 44px;
  padding-inline: 6px;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.star__actions { display: flex; gap: var(--space-2); flex-wrap: wrap; }
.star__hint, .star__note { font-size: var(--font-size-sm); color: var(--text-secondary-color); }
</style>
