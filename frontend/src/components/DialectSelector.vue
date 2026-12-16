<template>
  <view
    v-if="visible"
    class="dialect-selector"
    role="dialog"
    :aria-label="title"
    @tap="close"
  >
    <view
      class="dialect-selector__sheet"
      @tap.stop
    >
      <view class="dialect-selector__header">
        <view>
          <view class="dialect-selector__title">
            {{ title }}
          </view>
        </view>
        <BaseButton
          size="small"
          variant="ghost"
          text="关闭"
          @click="close"
        />
      </view>

      <view
        v-if="hasHinghwaDialects"
        class="dialect-selector__modes"
        role="group"
        aria-label="选择查找方式"
      >
        <BaseButton
          v-for="item in modes"
          :key="item.key"
          size="small"
          block
          :variant="mode === item.key ? 'primary' : 'ghost'"
          :aria-pressed="mode === item.key"
          :text="item.label"
          @click="showMode(item.key)"
        />
      </view>

      <BaseField
        v-if="mode === 'tree'"
        v-model="query"
        class="dialect-selector__search"
        name="dialect_search"
        label="搜索地区或方言"
        clearable
        placeholder="输入地区或口音名称"
      />
      <BaseField
        v-else-if="mode === 'place' && accentCatalog && !selectedAccentPlace"
        v-model="placeQuery"
        name="accent_place_search"
        label="搜索市、区县或乡镇"
        clearable
        placeholder="输入地区或口音名称"
      />

      <view
        v-if="mode === 'tree' && !query && (resolvedDefaultDialect || recentDialects.length)"
        class="dialect-selector__shortcuts"
      >
        <view class="dialect-selector__section-label">
          默认与最近使用
        </view>
        <view class="dialect-selector__chips">
          <BaseButton
            v-if="resolvedDefaultDialect"
            size="small"
            variant="ghost"
            :text="`默认 · ${labelFor(resolvedDefaultDialect)}`"
            @click="selectNode(resolvedDefaultDialect)"
          />
          <BaseButton
            v-for="dialect in recentDialects"
            :key="dialect.id"
            size="small"
            variant="ghost"
            :text="`最近 · ${labelFor(dialect)}`"
            @click="selectNode(dialect)"
          />
        </view>
      </view>

      <scroll-view
        :key="bodyKey"
        scroll-y
        class="dialect-selector__body"
      >
        <BaseLoading
          v-if="mode !== 'tree' && accentLoading"
          text="正在读取莆仙口音资料"
        />
        <EmptyState
          v-else-if="mode !== 'tree' && !accentCatalog"
          title="暂时读不到莆仙口音资料"
          description="仍可在全部方言里逐级选择。"
          action-text="重试"
          @action="loadAccentData"
        />
        <template v-else-if="mode === 'place'">
          <view class="dialect-selector__panel">
            <BaseButton
              v-if="selectedAccentPlace || (!placeKeyword && placePrefecture)"
              class="dialect-selector__back"
              size="small"
              variant="ghost"
              :text="selectedAccentPlace ? '返回地点列表' : '返回上一级'"
              @click="goBackFromPlace"
            />
            <AccentPlaceChoices
              v-if="selectedAccentPlace"
              :place="selectedAccentPlace"
              :dialects="dialects"
              :value="value"
              @select="selectAccentCode"
            />
            <template v-else>
              <view class="dialect-selector__context">
                {{ placeHeading }}
              </view>
              <BaseButton
                v-for="region in placeRegions"
                :key="region"
                variant="ghost"
                block
                :text="region"
                @click="openPlaceRegion(region)"
              />
              <view
                v-for="place in placeResults"
                :key="place.code"
                class="dialect-selector__result"
              >
                <view class="dialect-selector__result-copy">
                  <view class="dialect-selector__node-name">
                    {{ place.name }}
                  </view>
                  <view class="dialect-selector__path">
                    {{ place.full_name }}
                  </view>
                </view>
                <BaseButton
                  size="small"
                  variant="ghost"
                  text="查看"
                  :aria-label="`查看${place.full_name}的推荐口音`"
                  @click="selectedAccentPlaceCode = place.code"
                />
              </view>
              <view
                v-if="!placeRegions.length && !placeResults.length"
                class="dialect-selector__empty"
              >
                没有找到可选的乡镇
              </view>
            </template>
          </view>
        </template>

        <template v-else-if="mode === 'accent'">
          <view class="dialect-selector__panel">
            <BaseButton
              v-if="currentAccentBranch"
              class="dialect-selector__back"
              size="small"
              variant="ghost"
              text="返回上一级"
              @click="accentBranchPath = accentBranchPath.slice(0, -1)"
            />
            <view class="dialect-selector__context">
              {{ accentHeading }}
            </view>
            <view
              v-if="hasAccentFeatures"
              class="dialect-selector__features"
            >
              <text
                v-if="currentAccentBranch.hint"
                class="dialect-selector__path"
              >
                {{ currentAccentBranch.hint }}
              </text>
              <text
                v-for="feature in currentAccentBranch.features"
                :key="feature"
                class="dialect-selector__path"
              >
                {{ feature }}
              </text>
            </view>
            <BaseButton
              v-if="currentAccentDialect"
              class="dialect-selector__back"
              size="small"
              variant="ghost"
              :text="`选择 ${nodeName(currentAccentDialect)}`"
              @click="selectAccentCode(currentAccentDialect.qualified_code)"
            />
            <BaseButton
              v-if="representativeDialect"
              class="dialect-selector__back"
              size="small"
              variant="ghost"
              :text="`采用代表口音 · ${nodeName(representativeDialect)}`"
              @click="selectAccentCode(representativeDialect.qualified_code)"
            />
            <BaseButton
              v-for="branch in accentBranches"
              :key="branch.key"
              block
              variant="ghost"
              :text="branch.label"
              @click="accentBranchPath = [...accentBranchPath, branch]"
            />
            <view
              v-for="entry in accentEntries"
              :key="entry.code"
              class="dialect-selector__result"
            >
              <view class="dialect-selector__result-copy">
                <view class="dialect-selector__node-name">
                  {{ entry.label }}
                </view>
                <view
                  v-if="entry.detail"
                  class="dialect-selector__path"
                >
                  {{ entry.detail }}
                </view>
              </view>
              <BaseButton
                size="small"
                :variant="isSelected(entry.dialect) ? 'primary' : 'ghost'"
                :text="isSelected(entry.dialect) ? '已选' : '选这个口音'"
                :aria-label="`选择${entry.label}`"
                @click="selectAccentCode(entry.code)"
              />
            </view>
            <view
              v-if="!hasAccentChoices"
              class="dialect-selector__empty"
            >
              暂时没有可选口音
            </view>
          </view>
        </template>

        <template v-else-if="query">
          <view class="dialect-selector__section-label">
            搜索结果
          </view>
          <view
            v-for="dialect in searchResults"
            :key="dialect.id"
            class="dialect-selector__result"
          >
            <view
              class="dialect-selector__result-copy"
              role="button"
              tabindex="0"
              @tap="inspectSearchResult(dialect)"
              @keydown.enter.space.prevent="inspectSearchResult(dialect)"
            >
              <view class="dialect-selector__node-name">
                {{ nodeName(dialect) }}
              </view>
              <view class="dialect-selector__path">
                {{ breadcrumbFor(dialect) }}
              </view>
            </view>
            <BaseButton
              size="small"
              :variant="isSelected(dialect) ? 'primary' : 'ghost'"
              :text="searchItemAction(dialect)"
              @click="selectNode(dialect)"
            />
          </view>
          <view
            v-if="!searchResults.length"
            class="dialect-selector__empty"
          >
            没有找到这个名称，可以返回逐级选择
          </view>
        </template>

        <template v-else>
          <view class="dialect-selector__breadcrumbs">
            <text
              class="dialect-selector__crumb"
              @tap="goToLevel(-1)"
            >
              全部方言
            </text>
            <view
              v-for="(dialect, index) in cursorPath"
              :key="dialect.id"
              class="dialect-selector__crumb-pair"
            >
              <text class="dialect-selector__separator">
                ›
              </text>
              <text
                class="dialect-selector__crumb"
                @tap="goToLevel(index)"
              >
                {{ nodeName(dialect) }}
              </text>
            </view>
          </view>

          <view
            v-if="currentNode"
            class="dialect-selector__current"
          >
            <view>
              <view class="dialect-selector__level">
                <BaseButton
                  size="small"
                  variant="ghost"
                  text="返回上一级"
                  @click="goToLevel(cursorPath.length - 2)"
                />
                <text class="dialect-selector__current-kicker">
                  当前已知范围
                </text>
              </view>
              <view class="dialect-selector__current-name">
                {{ labelFor(currentNode) }}
              </view>
              <view class="dialect-selector__path">
                {{ breadcrumbFor(currentNode) }}
              </view>
            </view>
            <view class="dialect-selector__confirm">
              <text class="dialect-selector__hint">
                不确定更细地点时，可以直接选择当前范围
              </text>
              <BaseButton
                :variant="isSelected(currentNode) ? 'primary' : 'ghost'"
                :text="isSelected(currentNode) ? '已选择这里' : '就选这里'"
                @click="selectNode(currentNode)"
              />
            </view>
          </view>

          <view class="dialect-selector__section-label">
            {{ currentNode ? '继续细分（可选）' : '先选择你确定的大范围' }}
          </view>
          <view
            v-for="dialect in childNodes"
            :key="dialect.id"
            :class="['dialect-selector__node', isSelected(dialect) ? 'is-selected' : '']"
            role="button"
            :aria-label="`${nodeName(dialect)}${dialect.children?.length ? '，继续细分' : '，选择这里'}`"
            @tap="openNode(dialect)"
          >
            <view>
              <view class="dialect-selector__node-name">
                {{ nodeName(dialect) }}
              </view>
              <view class="dialect-selector__node-note">
                {{ nodeNote(dialect) }}
              </view>
            </view>
            <text class="dialect-selector__node-action">
              {{ dialect.children?.length ? '进入 ›' : '选择' }}
            </text>
          </view>
          <view
            v-if="!childNodes.length && !currentNode"
            class="dialect-selector__empty"
          >
            暂时没有可选地区
          </view>
        </template>
      </scroll-view>
    </view>
  </view>
</template>

<script>
import AccentPlaceChoices from '@/components/AccentPlaceChoices.vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseField from '@/components/BaseField.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import {
  buildDialectTree,
  canonicalDialectCode,
  dialectAccentNote,
  dialectBreadcrumb,
  dialectCardLabel,
  findDialectByCode,
  findDialectPath,
  naturalDialectName,
} from '@/utils/dialectTree';
import { loadAccentCatalog } from '@/services/accentCatalog';
import { readAppSession } from '@/services/session';

const MAX_RECENT = 4;
const RECENT_KEY = 'dialect-selector:recent';
const MODES = [
  { key: 'tree', label: '全部方言' },
  { key: 'place', label: '按乡镇找' },
  { key: 'accent', label: '按口音找' },
];

function flatten(nodes = []) {
  return nodes.flatMap((node) => [node, ...flatten(node.children || [])]);
}

export default {
  name: 'DialectSelector',
  components: {
    AccentPlaceChoices, BaseButton, BaseField, BaseLoading, EmptyState,
  },
  props: {
    visible: { type: Boolean, default: false },
    value: { type: [Number, String], default: '' },
    dialects: { type: Array, default: () => [] },
    defaultDialect: { type: Object, default: null },
    title: { type: String, default: '选择地区范围' },
    ownerScope: { type: [Number, String], default: 'guest' },
    initialMode: {
      type: String,
      default: 'tree',
      validator: (value) => MODES.some(({ key }) => value === key),
    },
  },
  emits: ['change', 'close', 'update:visible'],
  data() {
    return {
      cursorId: null,
      query: '',
      recentIds: [],
      modes: MODES,
      mode: 'tree',
      accentCatalog: null,
      accentLoading: false,
      placeQuery: '',
      placePrefecture: '',
      placeCounty: '',
      selectedAccentPlaceCode: '',
      accentBranchPath: [],
    };
  },
  computed: {
    tree() {
      return buildDialectTree(this.dialects);
    },
    flatDialects() {
      return flatten(this.tree);
    },
    allowedByCode() {
      return new Map(this.dialects.map((dialect) => [dialect.qualified_code, dialect]));
    },
    hasHinghwaDialects() {
      return this.dialects.some(({ qualified_code: code }) => (
        code === '闽.莆仙' || code?.startsWith('闽.莆仙.')
      ));
    },
    bodyKey() {
      if (this.mode === 'accent') return `accent:${this.currentAccentBranch?.key || 'root'}`;
      if (this.mode !== 'place') return 'tree';
      return `place:${this.selectedAccentPlaceCode || (this.placeKeyword && 'search')
        || this.placeCounty || this.placePrefecture || 'root'}`;
    },
    accentPlaces() {
      return (this.accentCatalog?.places || []).filter((place) => {
        if (place.level !== 'town') return false;
        return place.sub_areas?.length
          ? place.sub_areas.some(({ dialect_leaf: code }) => this.allowedByCode.has(code))
          : this.allowedByCode.has(place.default_dialect);
      });
    },
    placeKeyword() {
      return this.placeQuery.trim();
    },
    selectedAccentPlace() {
      return this.accentPlaces.find(({ code }) => code === this.selectedAccentPlaceCode) || null;
    },
    placeRegions() {
      if (this.placeKeyword || this.placeCounty) return [];
      const names = this.placePrefecture
        ? this.accentPlaces.filter(({ prefecture }) => prefecture === this.placePrefecture)
          .map(({ county }) => county)
        : this.accentPlaces.map(({ prefecture }) => prefecture);
      return [...new Set(names.filter(Boolean))];
    },
    placeResults() {
      if (this.placeKeyword) {
        return this.accentPlaces.filter(({ full_name: name }) => name.includes(this.placeKeyword));
      }
      if (!this.placeCounty) return [];
      return this.accentPlaces.filter(({ prefecture, county }) => (
        prefecture === this.placePrefecture && county === this.placeCounty
      ));
    },
    placeHeading() {
      if (this.placeKeyword) return '匹配的乡镇或街道';
      if (this.placeCounty) return `${this.placePrefecture} › ${this.placeCounty}`;
      return this.placePrefecture || '先选地市';
    },
    currentAccentBranch() {
      return this.accentBranchPath[this.accentBranchPath.length - 1] || null;
    },
    accentHeading() {
      return this.accentBranchPath.map(({ label }) => label).join(' › ') || '莆仙口音分区';
    },
    accentBranches() {
      return this.currentAccentBranch?.children || this.accentCatalog?.branches || [];
    },
    hasAccentFeatures() {
      return Boolean(this.currentAccentBranch?.features?.length || this.currentAccentBranch?.hint);
    },
    hasAccentChoices() {
      return Boolean(this.accentBranches.length || this.accentEntries.length
        || this.currentAccentDialect || this.representativeDialect);
    },
    accentEntries() {
      if (!this.currentAccentBranch) return [];
      return (this.accentCatalog?.dialects || []).flatMap((entry) => {
        const dialect = this.allowedByCode.get(entry.code);
        if (!dialect || entry.slice_key !== this.currentAccentBranch.key) return [];
        const details = (entry.features || []).filter((feature) => (
          !this.currentAccentBranch.features?.includes(feature)
        ));
        return [{
          ...entry,
          dialect,
          detail: entry.is_unsplit ? entry.hint : details.join(' · '),
        }];
      });
    },
    currentAccentDialect() {
      const code = this.currentAccentBranch?.dialect_code;
      if (this.accentEntries.some((entry) => entry.code === code)) return null;
      return this.allowedByCode.get(code);
    },
    representativeDialect() {
      const code = this.currentAccentBranch?.default_dialect;
      if (code === this.currentAccentDialect?.qualified_code
        || this.accentEntries.some((entry) => entry.code === code)) return null;
      return this.allowedByCode.get(code);
    },
    cursorPath() {
      return findDialectPath(this.tree, this.cursorId);
    },
    currentNode() {
      return this.cursorPath[this.cursorPath.length - 1] || null;
    },
    childNodes() {
      return this.currentNode?.children || this.tree;
    },
    resolvedDefaultDialect() {
      const requested = this.defaultDialect || readAppSession().user?.primary_dialect;
      const requestedCode = canonicalDialectCode(requested?.qualified_code);
      return this.flatDialects.find((item) => {
        const code = canonicalDialectCode(item.qualified_code);
        return String(item.id) === String(requested?.id)
          && (!requestedCode || !code || code === requestedCode);
      }) || null;
    },
    recentDialects() {
      return this.recentIds
        .map((id) => this.flatDialects.find((item) => String(item.id) === String(id)))
        .filter(Boolean)
        .filter((item) => String(item.id) !== String(this.resolvedDefaultDialect?.id));
    },
    searchResults() {
      const keyword = String(this.query || '').trim().toLowerCase();
      if (!keyword) return [];
      const linkedDialect = findDialectByCode(this.flatDialects, keyword);
      const matches = this.flatDialects.filter((dialect) => [
        linkedDialect === dialect ? keyword : '',
        dialect.name,
        dialectBreadcrumb(dialect, this.dialects),
        dialect.qualified_code,
        dialect.code,
      ].filter(Boolean).join(' ').toLowerCase().includes(keyword));
      const exact = (dialect) => dialect === linkedDialect
        || this.nodeName(dialect).toLowerCase() === keyword;
      return [...matches.filter(exact), ...matches.filter((item) => !exact(item))].slice(0, 30);
    },
  },
  watch: {
    hasHinghwaDialects(value) {
      if (!value) this.mode = 'tree';
      else if (this.visible) this.showMode(this.initialMode);
    },
    ownerScope() {
      if (this.visible) this.loadRecent();
    },
    value(next) {
      if (!this.visible) return;
      const path = findDialectPath(this.tree, next);
      this.cursorId = path[path.length - 1]?.id || null;
    },
    visible: {
      immediate: true,
      handler(next) {
        if (!next) return;
        this.query = '';
        this.showMode(this.hasHinghwaDialects ? this.initialMode : 'tree');
        this.placeQuery = '';
        this.placePrefecture = '';
        this.placeCounty = '';
        this.selectedAccentPlaceCode = '';
        this.accentBranchPath = [];
        this.loadRecent();
        const path = findDialectPath(this.tree, this.value);
        this.cursorId = path[path.length - 1]?.id || null;
      },
    },
  },
  methods: {
    showMode(mode) {
      this.mode = mode;
      if (mode !== 'tree' && !this.accentCatalog) this.loadAccentData();
    },
    async loadAccentData() {
      if (this.accentLoading) return;
      this.accentLoading = true;
      try {
        this.accentCatalog = await loadAccentCatalog();
      } catch {
        // The existing dialect tree remains available when the accent catalog cannot load.
        this.accentCatalog = null;
      } finally {
        this.accentLoading = false;
      }
    },
    openPlaceRegion(name) {
      if (this.placePrefecture) this.placeCounty = name;
      else this.placePrefecture = name;
    },
    goBackFromPlace() {
      if (this.selectedAccentPlaceCode) this.selectedAccentPlaceCode = '';
      else if (this.placeCounty) this.placeCounty = '';
      else this.placePrefecture = '';
    },
    selectAccentCode(code) {
      this.selectNode(this.allowedByCode.get(code));
    },
    storageKey() {
      return `${RECENT_KEY}:${this.ownerScope || 'guest'}`;
    },
    loadRecent() {
      try {
        const stored = JSON.parse(uni.getStorageSync(this.storageKey()) || '[]');
        this.recentIds = Array.isArray(stored) ? stored.slice(0, MAX_RECENT) : [];
      } catch (error) {
        this.recentIds = [];
      }
    },
    remember(id) {
      this.recentIds = [
        Number(id),
        ...this.recentIds.filter((item) => String(item) !== String(id)),
      ].slice(0, MAX_RECENT);
      try {
        uni.setStorageSync(this.storageKey(), JSON.stringify(this.recentIds));
      } catch (error) {
        // Recent shortcuts are optional; unavailable storage must not block selection.
      }
    },
    breadcrumbFor(dialect) {
      return dialectBreadcrumb(dialect, this.dialects);
    },
    labelFor(dialect) {
      return dialectCardLabel(dialect, this.dialects);
    },
    nodeName(dialect) {
      return naturalDialectName(dialect?.name);
    },
    nodeNote(dialect) {
      const accent = dialectAccentNote(dialect);
      if (accent) return accent;
      return dialect.children?.length ? `${dialect.children.length} 个可选细分` : '可直接选择';
    },
    isSelected(dialect) {
      return String(dialect?.id) === String(this.value);
    },
    openNode(dialect) {
      if (!dialect?.children?.length) {
        this.selectNode(dialect);
        return;
      }
      this.cursorId = dialect.id;
    },
    inspectSearchResult(dialect) {
      this.query = '';
      this.openNode(dialect);
    },
    searchItemAction(dialect) {
      if (this.isSelected(dialect)) return '已选';
      const name = this.nodeName(dialect);
      if (this.searchResults.length > 1 && name.length <= 4) return `选${name}`;
      return '就选这里';
    },
    goToLevel(index) {
      this.cursorId = index < 0 ? null : this.cursorPath[index]?.id || null;
    },
    selectNode(dialect) {
      if (!dialect?.id) return;
      this.remember(dialect.id);
      this.$emit('change', { value: Number(dialect.id), dialect });
      this.close();
    },
    close() {
      this.$emit('update:visible', false);
      this.$emit('close');
    },
  },
};
</script>

<style scoped>
.dialect-selector {
  position: fixed;
  z-index: 12000;
  inset: 0;
  display: flex;
  align-items: flex-end;
  justify-content: center;
  background: rgba(0, 0, 0, 0.44);
}

.dialect-selector__sheet {
  width: 100%;
  max-width: 920rpx;
  max-height: 88vh;
  box-sizing: border-box;
  padding: 30rpx 28rpx calc(24rpx + env(safe-area-inset-bottom));
  border-radius: var(--radius-xl) var(--radius-xl) 0 0;
  background: var(--surface-color);
  color: var(--text-color);
}

.dialect-selector__header {
  display: flex;
  align-items: flex-start;
  justify-content: space-between;
  gap: 20rpx;
  margin-bottom: 22rpx;
}

.dialect-selector__title {
  font-size: 34rpx;
  font-weight: 800;
}

.dialect-selector__modes {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 8rpx;
  margin-bottom: var(--space-2);
}

.dialect-selector__panel {
  display: grid;
  gap: 12rpx;
  padding: 4rpx 2rpx 18rpx;
}

.dialect-selector__back {
  justify-self: start;
}

.dialect-selector__context {
  margin: 4rpx 0;
  font-size: 27rpx;
  font-weight: 700;
}

.dialect-selector__features {
  display: grid;
  gap: 8rpx;
  padding: 16rpx;
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
}

.dialect-selector__hint,
.dialect-selector__path,
.dialect-selector__node-note,
.dialect-selector__empty {
  color: var(--muted-color);
  font-size: 23rpx;
  line-height: 1.55;
}

.dialect-selector__hint {
  margin-top: 8rpx;
}

.dialect-selector__body {
  height: min(760rpx, 58vh);
  margin-top: 18rpx;
}

.dialect-selector__shortcuts,
.dialect-selector__current {
  margin-top: 18rpx;
  padding: 20rpx;
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
}

.dialect-selector__section-label,
.dialect-selector__current-kicker {
  margin: 22rpx 0 12rpx;
  color: var(--text-secondary-color);
  font-size: 23rpx;
  font-weight: 700;
}

.dialect-selector__shortcuts .dialect-selector__section-label {
  margin-top: 0;
}

.dialect-selector__chips,
.dialect-selector__breadcrumbs {
  display: flex;
  flex-wrap: wrap;
  gap: 10rpx;
}

.dialect-selector__crumb-pair {
  display: inline-flex;
  align-items: center;
  gap: 10rpx;
}

.dialect-selector__breadcrumbs {
  align-items: center;
  padding: 8rpx 0;
  color: var(--accent-color);
  font-size: 24rpx;
}

.dialect-selector__crumb {
  padding: 8rpx 0;
}

.dialect-selector__separator {
  color: var(--muted-color);
}

.dialect-selector__current,
.dialect-selector__result,
.dialect-selector__node {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 18rpx;
}

.dialect-selector__current-kicker {
  margin: 0;
  color: var(--accent-color);
}

.dialect-selector__current-name {
  margin-top: 8rpx;
  font-size: 31rpx;
  font-weight: 800;
}

.dialect-selector__result,
.dialect-selector__node {
  min-height: 92rpx;
  padding: 16rpx 8rpx;
  border-bottom: 1rpx solid var(--border-color);
}

.dialect-selector__result-copy {
  flex: 1;
  min-width: 0;
}

.dialect-selector__node.is-selected {
  color: var(--accent-color);
}

.dialect-selector__node-name {
  font-size: 28rpx;
  font-weight: 700;
}

.dialect-selector__node-action {
  flex: 0 0 auto;
  color: var(--accent-color);
  font-size: 24rpx;
}

.dialect-selector__empty {
  padding: 46rpx 12rpx;
  text-align: center;
}
.dialect-selector__sheet {
  display: flex;
  flex-direction: column;
  overflow: hidden;
  max-height: 88vh;
}
.dialect-selector__body {
  flex: 1 1 auto;
  min-height: 120rpx;
  overflow-y: auto;
}
.dialect-selector__header { margin-bottom: var(--space-2); }
.dialect-selector__shortcuts { padding: var(--space-2); margin-top: var(--space-2); }
.dialect-selector__current { align-items: flex-start; flex-wrap: wrap; }
.dialect-selector__current > view { min-width: 0; overflow-wrap: anywhere; }
.dialect-selector__level {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  flex-wrap: wrap;
}
.dialect-selector__confirm { display: grid; gap: var(--space-2); width: 100%; }
.dialect-selector__confirm :deep(.base-button) { justify-self: end; }
</style>
