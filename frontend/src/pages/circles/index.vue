<template>
  <PageShell title="方言圈广场">
    <view
      v-if="!openingCircle"
      class="search-panel"
    >
      <BaseField
        v-model="search"
        name="circle-search"
        aria-role="searchbox"
        aria-label="搜索地区或方言"
        placeholder="搜索方言圈"
        :disabled="loading"
        @blur="captureSearch"
        @confirm="refresh"
      />
      <BaseButton
        block
        text="搜索"
        :disabled="loading"
        @click="refresh"
      />
    </view>

    <BaseLoading
      v-if="openingCircle"
      text="正在进入方言圈…"
    />
    <BaseLoading
      v-else-if="loading && !circles.length"
      text="正在加载方言圈…"
    />
    <EmptyState
      v-else-if="error"
      :title="error"
      description="检查网络后再试，已经输入的搜索词会保留。"
      action-text="重新加载"
      @action="refresh"
    />
    <EmptyState
      v-else-if="!circles.length"
      title="还没有匹配的方言圈"
      description="换一个地区或方言名称，也可以先去听公开乡音。"
      action-text="去听乡音"
      @action="toListen"
    />
    <view
      v-else
      class="circle-directory"
      data-circle-state="results"
    >
      <view class="circle-directory__heading">
        <view>
          <view class="circle-directory__title">
            {{ appliedSearch ? '搜索结果' : '全部方言圈' }}
          </view>
        </view>
        <view class="circle-directory__count">
          {{ total }} 个
        </view>
      </view>
      <view class="circle-list">
        <view
          v-for="circle in circles"
          :key="circle.id"
          class="circle-card"
          role="button"
          tabindex="0"
          :aria-label="`查看圈子：${circle.name}`"
          @tap="toDetail(circle.id)"
          @keydown.enter.space.prevent="toDetail(circle.id)"
        >
          <view class="circle-card__heading">
            <view>
              <view class="circle-card__title">
                {{ circle.name }}
              </view>
              <view
                v-if="circle.dialect?.name && circle.dialect.name !== circle.name"
                class="circle-card__dialect"
              >
                {{ circle.dialect.name }}
              </view>
            </view>
            <view
              v-if="circle.is_member"
              class="circle-card__membership"
            >
              已加入
            </view>
          </view>
          <view
            v-if="circle.description"
            class="circle-card__description"
          >
            {{ circle.description }}
          </view>
          <view class="circle-card__stats">
            <text v-if="circle.member_count > 0">
              {{ circle.member_count }} 位成员
            </text>
            <text>{{ circle.recording_count }} 段公开录音</text>
            <view class="circle-card__intro">
              方言介绍 ›
            </view>
          </view>
        </view>
      </view>
      <view
        v-if="next"
        class="circle-pagination"
      >
        <text
          v-if="moreError"
          role="status"
        >
          更多地区暂时没加载出来，已显示的圈子仍可打开。
        </text>
        <BaseButton
          variant="ghost"
          :loading="loading"
          :text="moreError ? '重试加载更多地区' : '查看更多地区'"
          @click="loadMore"
        />
      </view>
    </view>
  </PageShell>
</template>

<script>
import {
  membershipSession, membershipRevision, reconcileMembership,
  subscribeMembership,
} from '@/services/circleMembership';
import EmptyState from '@/components/EmptyState.vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseField from '@/components/BaseField.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import PageShell from '@/components/PageShell.vue';
import { pageResults } from '@/services/entryRecording';
import {
  goCircleDetail, goHome, openPage, ROUTES,
} from '@/services/navigation';
import { readListenScope } from '@/services/listenFeed';
import { hasStationDialect, loadProductProfile } from '@/services/productProfile';
import { readAppSession } from '@/services/session';
import { circleRootForDialect } from '@/const/branding';
import { listCircles, resolveDialect } from '@/services/guantou';

export default {
  components: {
    BaseButton, BaseField, BaseLoading, EmptyState, PageShell,
  },
  data() {
    return {
      circles: [],
      openingCircle: false,
      membershipAccount: membershipSession(),
      membershipVersion: membershipRevision(),
      disposed: false,
      loadGeneration: 0,
      error: '',
      loading: false,
      search: '',
      appliedSearch: '',
      total: 0,
      page: 1,
      next: false,
      moreError: false,
    };
  },
  created() {
    this.unsubscribeMembership = subscribeMembership(() => this.syncMembership());
  },
  beforeUnmount() {
    this.disposed = true;
    this.unsubscribeMembership?.();
  },
  async onLoad(options = {}) {
    if (options.view === 'all') {
      this.refresh();
      return;
    }
    const account = membershipSession();
    // A deep link may arrive before the shared H5 client resolves its host.
    await loadProductProfile();
    if (this.disposed || account !== membershipSession()) return;
    const local = hasStationDialect();
    const selected = local ? null : readListenScope();
    const root = !local && !selected
      && circleRootForDialect(readAppSession().user?.primary_dialect);
    if (selected || local || root) {
      this.openingCircle = true;
      try {
        // On the shared client resolve a registered broad dialect, never an
        // inferred parent or the user's exact accent as a directory default.
        const anchor = selected || (root && await resolveDialect(root));
        if (this.disposed || account !== membershipSession()) return;
        if (!local && !anchor?.id) throw new Error('方言圈暂不可用');
        const filters = anchor ? { dialect_id: anchor.id } : { station_root: true };
        const result = await listCircles({ ...filters, page_size: 1 }, true);
        if (this.disposed || account !== membershipSession()) return;
        const [circle] = pageResults(result);
        if (circle) {
          openPage(ROUTES.circleDetail, { id: circle.id }, { replace: true });
          return;
        }
      } catch {
        // A missing or temporarily unavailable circle still leaves the directory accessible.
      } finally {
        this.openingCircle = false;
      }
    }
    this.refresh();
  },
  onShow() {
    if (this.membershipAccount !== membershipSession()) {
      this.membershipAccount = membershipSession();
      this.loadGeneration += 1;
      this.loading = false;
      this.refresh();
      return;
    }
    this.syncMembership();
  },
  onUnload() {
    this.disposed = true;
    this.unsubscribeMembership?.();
  },
  methods: {
    syncMembership() {
      this.circles = this.circles.map(
        (circle) => reconcileMembership(circle, this.membershipVersion),
      );
      this.membershipVersion = membershipRevision();
    },
    captureSearch(event) {
      const value = typeof event === 'string' ? event : event?.value;
      if (typeof value === 'string') this.search = value;
    },
    async refresh(event) {
      this.captureSearch(event);
      await this.$nextTick();
      if (this.loading) return;
      this.appliedSearch = this.search.trim();
      this.circles = [];
      this.next = false;
      await this.load(1);
    },
    loadMore() {
      if (this.next) return this.load(this.page + 1);
      return undefined;
    },
    async load(page) {
      if (this.loading) return;
      this.loadGeneration += 1;
      const generation = this.loadGeneration;
      const account = membershipSession();
      const version = membershipRevision();
      const more = page > 1;
      this.loading = true;
      this.error = '';
      this.moreError = false;
      try {
        const response = await listCircles({ page, search: this.appliedSearch }, true);
        if (this.disposed || generation !== this.loadGeneration
          || account !== membershipSession()) return;
        const loadedIds = new Set(this.circles.map((circle) => circle.id));
        this.circles = [
          ...this.circles, ...pageResults(response)
            .map((circle) => reconcileMembership(circle, version))
            .filter((circle) => !loadedIds.has(circle.id)),
        ];
        this.total = Number(response.count ?? this.circles.length);
        this.page = page;
        this.next = Boolean(response.next);
      } catch (error) {
        if (generation !== this.loadGeneration || account !== membershipSession()) return;
        if (more) this.moreError = true;
        else this.error = error.message || '方言圈加载失败';
      } finally {
        if (generation === this.loadGeneration) this.loading = false;
      }
    },
    toDetail(id) {
      goCircleDetail(id);
    },
    toListen() {
      goHome(true);
    },
  },
};
</script>

<style scoped>
.circle-pagination {
  display: grid;
  justify-items: center;
  gap: var(--space-2);
  margin-top: var(--space-3);
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}

.search-panel,
.circle-card {
  padding: var(--space-3);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
}

.search-panel {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: var(--space-2);
  background: var(--surface-color);
}

.circle-directory {
  margin-top: var(--space-4);
}

.circle-directory__heading,
.circle-card__heading,
.circle-card__stats {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
}

.circle-directory__title {
  margin-top: 4rpx;
  font-size: var(--font-size-lg);
}

.circle-directory__count,
.circle-card__membership,
.circle-card__dialect,
.circle-card__stats text {
  padding: 6rpx 12rpx;
  border-radius: var(--radius-pill);
  background: var(--surface-subtle-color);
  color: var(--muted-color);
  font-size: 22rpx;
}

.circle-list {
  display: grid;
  gap: var(--space-2);
  margin-top: var(--space-2);
}

.circle-card__intro {
  color: var(--accent-color);
  font-size: var(--font-size-sm);
  margin-left: auto;
}

.circle-card {
  cursor: pointer;
  background: var(--surface-color);
}

.circle-card__title {
  color: var(--text-color);
  font-size: var(--font-size-lg);
  font-weight: 800;
}

.circle-card__dialect {
  display: inline-flex;
  margin-top: var(--space-1);
}

.circle-card__membership {
  background: var(--accent-subtle-color);
  color: var(--accent-color);
  font-weight: 700;
}

.circle-card__description {
  margin-top: var(--space-2);
  color: var(--text-secondary-color);
  line-height: 1.6;
}

.circle-card__stats {
  justify-content: flex-start;
  flex-wrap: wrap;
  margin-top: var(--space-2);
}

.circle-card:focus-visible {
  outline: 2px solid var(--accent-color);
  outline-offset: 2px;
}

.search-panel + :deep(.base-loading),
.search-panel + :deep(.empty-state) {
  margin-top: var(--space-4);
}
</style>
