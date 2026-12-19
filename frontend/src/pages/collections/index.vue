<template>
  <PageShell
    :title="pageTitle"
    :refreshable="!mine && !official"
    :refreshing="refreshing"
    @refresh="refresh"
  >
    <view class="box-stack">
      <view
        v-if="!mine"
        class="box-modes"
        role="group"
        aria-label="选择集盒类型"
      >
        <BaseButton
          v-for="tab in shelfTabs"
          :key="tab.key"
          :text="tab.title"
          :aria-pressed="shelf === tab.key"
          :variant="shelf === tab.key ? 'primary' : 'ghost'"
          @click="selectShelf(tab.key)"
        />
      </view>
      <view
        v-if="!mine"
        class="box-panel box-search"
      >
        <BaseField
          :model-value="searchInput"
          name="collection-search"
          aria-role="searchbox"
          aria-label="找集盒"
          placeholder="例如：拜年、称呼"
          confirm-type="search"
          clearable
          @update:model-value="updateSearchInput"
          @confirm="searchCollections"
        />
        <BaseButton
          icon="search"
          title="查找集盒"
          aria-label="查找集盒"
          @click="searchCollections"
        />
      </view>
      <view
        v-if="!creating"
        class="box-actions box-list-actions"
      >
        <BaseButton
          v-if="mine"
          size="small"
          text="创建集盒"
          @click="openMode(true, 'create')"
        />
        <BaseButton
          v-else
          size="small"
          variant="ghost"
          text="我的集盒"
          @click="openMode(true)"
        />
      </view>
      <OfficialShelf
        v-if="official"
        :filter="searchTerm"
        :dialect="dialect"
      />
      <BaseForm
        v-if="creating"
        ref="form"
        class="box-panel"
        :data="form"
        :rules="rules"
      >
        <BaseField
          v-model="form.title"
          name="title"
          label="新集盒名称"
          placeholder="例如：灶边的乡音"
        />
        <BaseButton
          text="创建私有集盒"
          :loading="busy"
          @click="create"
        />
      </BaseForm>
      <template v-if="!creating && !official">
        <text
          v-if="refreshError"
          class="box-note"
          role="status"
          aria-live="polite"
        >
          {{ refreshError }}
        </text>
        <BaseLoading
          v-if="loading && !boxes.length"
          text="正在打开集盒…"
        />
        <EmptyState
          v-else-if="error"
          :title="error"
          action-text="重试"
          @action="load"
        />
        <template v-else>
          <EmptyState
            v-if="!boxes.length"
            :title="emptyTitle"
            :action-text="!mine && searchTerm ? '查看全部集盒' : ''"
            @action="clearSearch"
          />
          <view
            v-if="boxes.length"
            class="custom-shelf"
          >
            <CollectionBoxCard
              v-for="(box, index) in boxes"
              :key="box.id"
              :box="box"
              :index="index + 1"
              @open="goCollectionDetail(box.id)"
            />
          </view>
          <text
            v-if="loadMoreError"
            class="box-note"
            role="status"
            aria-live="polite"
          >
            {{ loadMoreError }}
          </text>
          <BaseButton
            v-if="next"
            variant="ghost"
            :text="loadMoreError ? '重试加载更多' : '更多集盒'"
            :loading="loading"
            @click="load('append')"
          />
        </template>
      </template>
    </view>
  </PageShell>
</template>
<script>
import PageShell from '@/components/PageShell.vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseForm from '@/components/BaseForm.vue';
import BaseField from '@/components/BaseField.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import { listCollections, createCollection } from '@/services/collections';
import { pageResults } from '@/services/entryRecording';
import { goCollectionDetail, goCollections } from '@/services/navigation';
import { requireAuth } from '@/services/authGuard';
import { readAppSession } from '@/services/session';
import { notify } from '@/services/feedback';
import CollectionBoxCard from '@/components/collections/CollectionBoxCard.vue';
import OfficialShelf from '@/components/collections/OfficialShelf.vue';

export default {
  components: {
    PageShell,
    CollectionBoxCard,
    OfficialShelf,
    BaseButton,
    BaseForm,
    BaseField,
    BaseLoading,
    EmptyState,
  },
  data: () => ({
    shelf: 'official',
    dialect: '',
    shelfTabs: [{ key: 'official', title: '官方集盒' }, { key: 'custom', title: '自定义集盒' }],
    mine: false,
    creating: false,
    boxes: [],
    next: null,
    page: 1,
    loading: false,
    refreshing: false,
    busy: false,
    error: '',
    loadMoreError: '',
    refreshError: '',
    searchInput: '',
    searchTerm: '',
    loadRequest: 0,
    form: {
      title: '',
    },
    rules: {
      title: [{
        required: true,
        message: '请填写名称',
      }],
    },
  }),
  computed: {
    official() { return !this.mine && this.shelf === 'official'; },
    viewerId() { return String(readAppSession().id || ''); },
    pageTitle() {
      if (this.creating) return '创建集盒';
      if (this.mine) return '我的集盒';
      return '集盒';
    },
    emptyTitle() {
      if (this.mine) return '还没有自己的集盒';
      return this.searchTerm ? '没有找到相关集盒' : '还没有公开集盒';
    },
  },
  watch: {
    viewerId(id) {
      if (!this.mine) return;
      this.clearPersonalList();
      if (id && !this.creating) this.load();
    },
  },
  onLoad(options = {}) {
    this.mine = options.mine === 'true';
    this.shelf = options.shelf === 'custom' || options.search ? 'custom' : 'official';
    this.dialect = options.dialect || '';
    this.searchInput = options.search || '';
    this.searchTerm = this.searchInput;
    this.creating = this.mine && options.mode === 'create';
  },
  onShow() {
    if (this.mine && !requireAuth('manage_collection')) {
      this.clearPersonalList();
      return;
    }
    if (!this.creating && !this.official) this.load();
  },
  onUnload() { this.loadRequest += 1; },
  methods: {
    clearPersonalList() {
      this.loadRequest += 1;
      this.boxes = [];
      this.next = null;
      this.form.title = '';
      this.loading = false;
      this.busy = false;
      this.error = '';
      this.loadMoreError = '';
    },
    selectShelf(key) {
      if (key === this.shelf) return;
      this.shelf = key;
      this.searchInput = '';
      this.searchTerm = '';
      if (!this.official) this.load();
    },
    goCollectionDetail,
    openMode(mine, mode) {
      if (mine && !requireAuth('manage_collection')) return;
      goCollections({ mine: mine ? 'true' : '', mode });
    },
    updateSearchInput(value) {
      this.searchInput = value;
      if (this.official) this.searchTerm = value.trim();
      if (!value && this.searchTerm) this.searchCollections();
    },
    searchCollections() {
      this.searchTerm = String(this.searchInput || '').trim();
      if (this.official) return;
      this.load();
    },
    clearSearch() {
      this.searchInput = '';
      this.searchCollections();
    },
    async refresh() {
      if (this.mine || this.loading) return;
      await this.load('refresh');
    },
    async load(mode = 'replace') {
      const append = mode === 'append';
      if (append && (this.loading || !this.next)) return;
      this.loadRequest += 1;
      const requestId = this.loadRequest;
      this.loading = true;
      this.refreshing = mode === 'refresh';
      this.error = '';
      this.loadMoreError = '';
      this.refreshError = '';
      const page = append ? this.page + 1 : 1;
      if (mode === 'replace') {
        this.boxes = [];
        this.next = null;
      }
      try {
        const response = await listCollections({
          ...(this.mine ? { mine: true } : {}),
          ...(!this.mine && this.searchTerm ? { search: this.searchTerm } : {}),
          page,
        });
        if (requestId !== this.loadRequest) return;
        this.boxes = page === 1 ? pageResults(response) : [...this.boxes, ...pageResults(response)];
        this.page = page;
        this.next = response?.next || null;
      } catch (error) {
        if (requestId !== this.loadRequest) return;
        if (append) this.loadMoreError = '更多集盒暂时没加载出来，请重试。';
        else if (mode === 'refresh' && this.boxes.length) {
          this.refreshError = '刷新失败，仍显示上次加载的集盒。';
        } else this.error = '集盒暂时无法读取';
      } finally {
        if (requestId === this.loadRequest) {
          this.loading = false;
          this.refreshing = false;
        }
      }
    },
    async create() {
      const request = this.loadRequest;
      if (this.busy || (await this.$refs.form.validate()) !== true
        || request !== this.loadRequest) return;
      this.busy = true;
      try {
        const box = await createCollection({ ...this.form });
        if (request !== this.loadRequest) return;
        this.form.title = '';
        goCollectionDetail(box.id);
      } catch (error) {
        if (request !== this.loadRequest) return;
        notify({
          title: error.message || '创建失败',
        });
      } finally {
        if (request === this.loadRequest) this.busy = false;
      }
    },
  },
};
</script>
<style src="@/styles/collections.scss" lang="scss"></style>
<style scoped lang="scss">
.box-search {
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto;
  align-items: center;
  gap: var(--space-2);
}

.box-modes, .custom-shelf {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: 12px;
}
.custom-shelf {
  grid-template-columns: repeat(auto-fill, minmax(min(230px, 100%), 1fr));
  gap: 18px;
}
</style>
