<template>
  <view class="activity">
    <view
      v-if="caps.hasRewards"
      class="activity-main"
    >
      <view class="points">
        <text class="points-amount">
          {{ value('balance') }}
        </text>
        <text>可用积分</text>
      </view>
      <BaseButton
        text="我的积分"
        variant="ghost"
        size="small"
        @click="go('rewards')"
      />
    </view>
    <view
      v-if="caps.hasRewards && rewardNote"
      class="activity-note"
    >
      {{ rewardNote }}
    </view>
    <BaseButton
      v-if="error"
      variant="ghost"
      size="small"
      text="暂时读不到统计，点击重试"
      @click="refresh"
    />
    <view
      v-if="destinations.length"
      class="activity-nav"
    >
      <t-cell
        v-for="item in destinations"
        :key="item.tab"
        :title="item.label"
        :note="item.note"
        :aria-label="[item.label, item.note].filter(Boolean).join('，')"
        arrow
        hover
        role="button"
        tabindex="0"
        custom-style="padding: var(--space-3); background: transparent;"
        @click="go(item.tab)"
        @keydown.enter.space.prevent="go(item.tab)"
      />
    </view>
  </view>
</template>

<script>
import TCell from '@tdesign/uniapp/cell/cell.vue';
import BaseButton from '@/components/BaseButton.vue';
import { useDialectCapabilities } from '@/services/dialectCapabilities';
import { heritage } from '@/services/heritage';
import { stationActionEnabled } from '@/services/capabilities';
import { openPage, ROUTES } from '@/services/navigation';
import { readAppSession } from '@/services/session';

export default {
  name: 'AccountActivity',
  components: { TCell, BaseButton },
  props: {
    owner: { type: [Number, String], required: true },
    entries: { type: Number, default: 0 },
    recordings: { type: Number, default: 0 },
  },
  setup() { return { caps: useDialectCapabilities() }; },
  data() {
    return { summary: null, error: false, revision: 0 };
  },
  computed: {
    rewardNote() {
      const s = this.summary;
      return [
        s?.title, s?.level != null ? `${s.level} 级` : '',
        s?.total != null ? `累计 ${s.total} 分` : '',
      ].filter(Boolean).join(' · ');
    },
    destinations() {
      const s = this.summary;
      const links = [];
      if (!this.caps.hasHeritage) return links;
      if (this.caps.hasArticleRead && stationActionEnabled('article_read')) {
        links.push(
          { tab: 'liked', label: '赞过的文章', note: s?.liked != null ? `${s.liked} 篇` : '' },
          {
            tab: 'articles',
            label: '我的文章',
            note: [
              s?.articles != null ? `${s.articles} 篇` : '',
              s?.article_views != null ? `${s.article_views} 次阅读` : '',
            ].filter(Boolean).join(' · '),
          },
        );
        if (this.caps.hasCommentRead && stationActionEnabled('comment_read')) {
          links.push({
            tab: 'comments',
            label: '我的评论',
            note: s?.comments != null ? `${s.comments} 条` : '',
          });
        }
      }
      links.push(
        { tab: 'recordings', label: '我的录音', note: `${s?.recordings ?? this.recordings} 段` },
        { tab: 'words', label: '我的词条', note: `${s?.words ?? this.entries} 条` },
      );
      if (this.caps.hasCorrections) links.push({ tab: 'corrections', label: '补词与纠错', note: '查看进度' });
      const held = ['held_recordings', 'held_files', 'held_words', 'held_comment_likes']
        .reduce((total, key) => total + Number(s?.[key] || 0), 0);
      if (held > 0) links.push({ tab: 'private', label: '未公开记录', note: `${held} 份` });
      return links;
    },
  },
  watch: {
    owner: { immediate: true, handler: 'refresh' },
    'caps.hasHeritage': 'refresh',
  },
  beforeUnmount() {
    this.revision += 1;
  },
  methods: {
    value(field) {
      return this.summary?.[field] ?? (this.error || this.summary ? '—' : '…');
    },
    async refresh() {
      this.revision += 1;
      const version = this.revision;
      const owner = String(this.owner);
      const current = () => version === this.revision && owner === String(readAppSession().id);
      this.summary = null;
      this.error = false;
      if (!owner || !current() || (!this.caps.hasHeritage && !this.caps.hasRewards)) return;
      try {
        const summary = await heritage('mine', { tab: 'overview' });
        if (current()) this.summary = summary;
      } catch {
        if (current()) this.error = true;
      }
    },
    go(tab) {
      if (String(readAppSession().id) !== String(this.owner)) return;
      if (tab === 'rewards' && this.caps.hasRewards) openPage(ROUTES.rewards);
      else if (this.destinations.some((item) => item.tab === tab)) {
        openPage(ROUTES.records, { tab });
      }
    },
  },
};
</script>

<style scoped>
.activity {
  border-radius: var(--radius-lg);
  background: var(--accent-subtle-color);
  overflow: hidden;
}
.activity-main, .points {
  display: flex;
  align-items: center;
  gap: var(--space-2);
}
.activity-main {
  padding: var(--space-3);
  flex-wrap: wrap;
  justify-content: space-between;
}
.points {
  flex-wrap: wrap;
  color: var(--accent-color);
  font-size: var(--font-size-sm);
}
.points-amount {
  font-size: 26px;
  font-weight: 800;
  font-variant-numeric: tabular-nums;
}
.activity-note {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
  padding: 0 var(--space-3) var(--space-3);
}
.activity-nav {
  background: var(--surface-color);
  border-radius: var(--radius-md);
  border: 1px solid var(--border-color);
  overflow: hidden;
}
</style>
