<template>
  <PageShell :title="history ? '积分记录' : '积分与兑换'">
    <view class="station-paper">
      <BaseLoading
        v-if="!features.ready && !features.failed"
        text="正在读取积分…"
      />
      <EmptyState
        v-else-if="!features.hasRewards"
        title="当前方言暂未开放积分"
      />
      <EmptyState
        v-else-if="!owner || expired"
        title="登录后查看自己的积分"
        action-text="去登录"
        @action="signIn"
      />
      <EmptyState
        v-else-if="error"
        title="暂时无法获取积分"
        action-text="重试"
        @action="refresh"
      />
      <BaseLoading
        v-else-if="!account"
        text="正在对账…"
      />
      <template v-else-if="!history">
        <view class="station-panel">
          <text class="station-note">
            可用积分
          </text>
          <text class="station-title">
            {{ account.balance }}
          </text>
          <text class="station-note">
            {{ account.title }} · 等级 {{ account.level }} · 累计获得 {{ account.total }} 分
          </text>
          <BaseButton
            size="small"
            variant="ghost"
            text="查看积分记录"
            @click="openHistory"
          />
        </view>
        <text class="station-title">
          可兑换
        </text>
        <EmptyState
          v-if="!account.products.length"
          title="暂时没有上架的礼物"
        />
        <view
          v-for="item in account.products"
          :key="item.id"
          class="station-panel"
        >
          <text>{{ item.name }} · {{ item.points }} 分</text>
          <text class="station-note">
            {{ item.details }} · 剩余 {{ item.quantity }} 份
          </text>
          <BaseButton
            text="兑换一份"
            :disabled="!!busy || !item.quantity || item.points > account.balance"
            @click="redeem(item)"
          />
        </view>
      </template>
      <template v-else>
        <text
          v-if="account.orders.length"
          class="station-title"
        >
          最近兑换
        </text>
        <view
          v-for="order in account.orders"
          :key="order.id"
          class="station-separator"
        >
          #{{ order.id }} · {{ order.name }} · {{ order.status }}
        </view>
        <view class="ledger-heading">
          <text class="station-title">
            收支明细
          </text>
          <text
            v-if="events.length"
            class="station-note"
          >
            北京时间
          </text>
        </view>
        <BaseLoading
          v-if="loading && !events.length"
          text="正在读取积分记录…"
        />
        <EmptyState
          v-else-if="!events.length"
          title="还没有积分收支"
        />
        <view
          v-for="day in ledgerDays"
          :key="day.date"
          class="ledger-day"
        >
          <text class="ledger-date">
            {{ day.date || '日期未记录' }}
          </text>
          <view
            v-for="line in day.lines"
            :key="line.event.id"
            class="ledger-row"
          >
            <text class="ledger-time">
              {{ line.clock || '时间未记录' }}
            </text>
            <text class="ledger-reason">
              {{ line.event.reason || '未注明事由' }}
            </text>
            <text
              class="ledger-amount"
              :class="{ 'ledger-amount--credit': line.event.points > 0 }"
            >
              {{ line.event.points > 0 ? '+' : '' }}{{ line.event.points ?? '—' }}
            </text>
          </view>
        </view>
        <BaseButton
          v-if="more"
          variant="ghost"
          :text="moreError ? '重新加载更早的记录' : '更早的记录'"
          :loading="loading"
          @click="load(page + 1)"
        />
      </template>
    </view>
  </PageShell>
</template>
<script>
import { useDialectCapabilities } from '@/services/dialectCapabilities';
import PageShell from '@/components/PageShell.vue';
import BaseButton from '@/components/BaseButton.vue';
import EmptyState from '@/components/EmptyState.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import { cancelConfirmation, confirm, notifySuccess } from '@/services/feedback';
import { signedIn, orderKey } from '@/services/heritage';
import { readAppSession } from '@/services/session';
import { request } from '@/utils/httpClient';
import { openPage, ROUTES } from '@/services/navigation';

// The station uses Beijing time. A date-only record has no known clock time.
function ledgerStamp(value) {
  const parts = typeof value === 'string' && value.trim().match(
    /^(\d{4}-\d{2}-\d{2})(?:[T ](\d{2}:\d{2}(?::\d{2})?)(?:\.\d+)?(Z|[+-]\d{2}:\d{2})?)?$/u,
  );
  if (!parts) return {};
  const [, day, clock, zone] = parts;
  const date = new Date(`${day}T00:00:00Z`);
  if (!Number.isFinite(date.getTime()) || date.toISOString().slice(0, 10) !== day) return {};
  if (!clock) return { date: day };
  const time = Date.parse(`${day}T${clock}${zone || '+08:00'}`);
  if (!Number.isFinite(time)) return {};
  const local = new Date(time + 8 * 3600000).toISOString();
  return { date: local.slice(0, 10), clock: local.slice(11, 11 + clock.length) };
}

export default {
  components: {
    PageShell, BaseButton, BaseLoading, EmptyState,
  },
  setup() { return { features: useDialectCapabilities() }; },
  data() {
    return {
      visible: false,
      prompted: false,
      owner: '',
      version: 0,
      expired: false,
      refreshing: false,
      retryOwner: '',
      account: null,
      history: false,
      events: [],
      page: 0,
      more: false,
      moreError: false,
      busy: false,
      loading: false,
      error: false,
      retry: {},
    };
  },
  computed: {
    sessionId() { return readAppSession().id; },
    ledgerDays() {
      const groups = new Map();
      this.events.forEach((event) => {
        const { date = '', clock } = ledgerStamp(event.created);
        if (!groups.has(date)) groups.set(date, { date, lines: [] });
        groups.get(date).lines.push({ event, clock });
      });
      return [...groups.values()];
    },
  },
  watch: {
    'features.hasRewards': {
      flush: 'sync',
      handler(allowed) {
        if (allowed) this.syncOwner();
        else { this.clearView(); this.owner = ''; }
      },
    },
    sessionId: { flush: 'sync', handler() { this.syncOwner(); } },
  },
  onLoad({ mode } = {}) { this.history = mode === 'history'; },
  onShow() {
    this.visible = true;
    // #ifdef H5
    window.addEventListener('storage', this.syncOwner);
    // #endif
    this.syncOwner();
    if (!this.owner && !this.prompted && !uni.getStorageSync('token')) this.signIn();
  },
  onHide() { this.leave(); },
  onUnload() { this.leave(); },
  methods: {
    signIn() {
      this.prompted = true;
      signedIn('rewards');
    },
    leave() {
      this.visible = false;
      // #ifdef H5
      window.removeEventListener('storage', this.syncOwner);
      // #endif
      this.clearView();
      this.owner = '';
      this.viewToken = '';
    },
    clearView() {
      this.version += 1;
      cancelConfirmation(this);
      this.account = null;
      this.events = [];
      this.page = 0;
      this.more = false;
      this.moreError = false;
      this.busy = false;
      this.refreshing = false;
      this.loading = false;
      this.expired = false;
      this.error = false;
    },
    syncOwner() {
      if (!this.visible || !this.features.hasRewards) return;
      const owner = String(readAppSession().id || '');
      const token = owner ? uni.getStorageSync('token') : '';
      if (owner === this.owner && token === (this.viewToken || '')) return;
      this.clearView();
      this.owner = owner;
      this.viewToken = token;
      if (this.retryOwner !== owner) {
        this.retry = {};
        this.retryOwner = owner;
      }
      if (owner) {
        this.prompted = false;
        this.refresh();
      }
    },
    current(version) {
      return this.visible && version === this.version && Boolean(this.owner)
        && this.owner === String(readAppSession().id || '')
        && this.viewToken === uni.getStorageSync('token');
    },
    async pointsRequest(version, path, data = {}, method = 'GET') {
      try {
        return await request(method, `/heritage/${path}/`, data, {
          loading: false,
          authIntent: { action: 'resume_page', context: { section: 'rewards' } },
          canPresent: () => this.current(version),
        });
      } catch (error) {
        if (error?.statusCode === 401 && this.current(version)) {
          this.expired = true;
          cancelConfirmation(this);
          this.account = null;
          this.events = [];
        }
        throw error;
      }
    },
    openHistory() {
      openPage(ROUTES.rewards, { mode: 'history' });
    },
    async refresh() {
      const { version } = this;
      if (!this.current(version) || this.expired || this.refreshing) return;
      this.error = false;
      this.refreshing = true;
      try {
        const account = await this.pointsRequest(version, 'points');
        if (!this.current(version) || this.expired) return;
        this.account = account;
        if (this.history) await this.load(1);
      } catch {
        if (this.current(version)) this.error = true;
      } finally {
        if (this.current(version)) this.refreshing = false;
      }
    },
    async load(page) {
      const { version } = this;
      if (!this.current(version) || this.expired || !this.account || this.loading) return;
      this.loading = true;
      this.moreError = false;
      try {
        const data = await this.pointsRequest(version, 'points/events', { page });
        if (!this.current(version) || this.expired) return;
        const previous = page === 1 ? [] : this.events;
        const loaded = new Set(previous.map((event) => event.id));
        this.events = previous.concat(data.results.filter((event) => !loaded.has(event.id)));
        this.page = page;
        this.more = Boolean(data.next);
      } catch {
        if (this.current(version)) {
          if (page === 1) this.error = true;
          else this.moreError = true;
        }
      } finally {
        if (this.current(version)) this.loading = false;
      }
    },
    async redeem(item) {
      const { version } = this;
      const available = () => this.current(version) && !this.expired && !this.history
        && this.account?.products.includes(item) && item.quantity > 0
        && item.points <= this.account.balance;
      if (this.busy || this.refreshing || !available()) return;
      this.busy = true;
      try {
        const ok = await confirm({
          owner: this, title: '确认兑换', content: `使用 ${item.points} 积分兑换一份「${item.name}」？`,
        });
        if (!ok || !available()) return;
        this.retry[item.id] ||= orderKey();
        await this.pointsRequest(version, `products/${item.id}/redeem`, {
          request_key: this.retry[item.id],
        }, 'POST');
        if (!this.current(version) || this.expired) return;
        delete this.retry[item.id];
        notifySuccess('兑换成功');
        await this.refresh();
      } catch { /* A retry by this owner keeps the same order key. */ } finally {
        if (this.current(version)) this.busy = false;
      }
    },
  },
};
</script>
<style scoped>
@import '@/components/home/stream.css';
.ledger-heading {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: var(--space-2);
}
.ledger-day { min-width: 0; }
.ledger-date {
  display: block;
  padding-bottom: var(--space-1);
  color: var(--text-color);
  font-weight: 650;
}
.ledger-row {
  display: grid;
  grid-template-columns: 8ch minmax(0, 1fr) auto;
  align-items: baseline;
  gap: var(--space-2);
  padding: var(--space-2) 0;
  border-top: 1px solid var(--border-color);
  font-variant-numeric: tabular-nums;
}
.ledger-time {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}
.ledger-amount {
  text-align: right;
  font-weight: 650;
}
.ledger-amount--credit { color: var(--accent-color); }
</style>
