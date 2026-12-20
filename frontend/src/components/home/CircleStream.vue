<template>
  <view class="stream">
    <view class="station-tools">
      <text class="station-title">
        {{ scopeName }}的方言圈
      </text>
      <BaseButton
        size="small"
        variant="ghost"
        :text="localCircles ? '全部乡音' : '搜索全部地区'"
        @click="all"
      />
    </view>
    <view
      v-for="circle in circles"
      :key="circle.id"
      class="station-panel circle"
      role="link"
      :title="circle.name"
      tabindex="0"
      @tap="open(circle.id)"
      @keydown.enter.space.stop.prevent="open(circle.id)"
    >
      <text
        v-if="!localCircles && circle.dialect?.name !== circle.name"
        class="station-note"
      >
        {{ location(circle.dialect) }}
      </text>
      <view class="circle__heading">
        <text class="station-title">
          {{ circle.name }}
        </text>
        <text
          v-if="circle.is_member"
          class="circle__member"
        >
          已加入
        </text>
      </view>
      <text v-if="circle.description && circle.description !== circle.name">
        {{ circle.description }}
      </text>
      <text class="station-note">
        <text v-if="circle.member_count">
          {{ circle.member_count }} 位成员 ·
        </text>
        {{ circle.recording_count }} 段公开录音
      </text>
    </view>
    <BaseLoading
      v-if="busy"
      text="正在加载方言圈…"
    />
    <EmptyState
      v-else-if="error"
      title="方言圈暂时无法读取"
      action-text="重试"
      @action="load"
    />
    <EmptyState
      v-else-if="!circles.length"
      title="这个地区还没有方言圈"
      action-text="浏览其他地区"
      @action="all"
    />
    <BaseButton
      v-else-if="more"
      text="更多方言圈"
      variant="ghost"
      @click="load"
    />
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import { readingLocation } from '@/utils/dialectTree';
import { listCircles } from '@/services/guantou';
import { listenDialectParams } from '@/services/listenFeed';
import {
  membershipRevision, membershipSession, reconcileMembership, subscribeMembership,
} from '@/services/circleMembership';
import { goCircleDetail, openPage, ROUTES } from '@/services/navigation';

export default {
  components: { BaseButton, BaseLoading, EmptyState },
  props: {
    scope: { type: Object, default: null },
    scopeName: { type: String, required: true },
    localCircles: Boolean,
  },
  data() {
    return {
      circles: [], page: 0, more: false, busy: false, error: false,
    };
  },
  mounted() {
    this.unsubscribe = subscribeMembership(() => {
      this.circles = this.circles.map((circle) => reconcileMembership(circle, 0));
    });
    this.load();
  },
  beforeUnmount() {
    this.disposed = true;
    this.unsubscribe?.();
  },
  methods: {
    location: readingLocation,
    open: goCircleDetail,
    all() { openPage(ROUTES.circleList, this.localCircles ? {} : { view: 'all' }); },
    async load() {
      if (this.busy) return;
      const owner = membershipSession();
      const revision = membershipRevision();
      this.busy = true;
      this.error = false;
      try {
        const data = await listCircles({
          page: this.page + 1, ...listenDialectParams(this.scope),
        }, true);
        if (this.disposed || membershipSession() !== owner) return;
        const seen = new Set(this.circles.map((row) => row.id));
        const fresh = (data.results || data).filter((row) => !seen.has(row.id));
        this.circles.push(...fresh.map((row) => reconcileMembership(row, revision)));
        this.more = !!data.next;
        this.page += 1;
      } catch { this.error = true; } finally { this.busy = false; }
    },
  },
};
</script>

<style scoped>
@import './stream.css';
.circle { cursor: pointer; gap: var(--space-1); }
.circle__heading { display: flex; align-items: center; gap: var(--space-2); }
.circle__member { font-size: var(--font-size-sm); color: var(--accent-color); }
.circle:focus-visible { outline: 2px solid var(--accent-color); }
</style>
