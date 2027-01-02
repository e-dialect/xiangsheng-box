<template>
  <view
    v-if="visible"
    class="dialect-selector"
    role="dialog"
    :aria-label="inspecting ? '方言介绍' : title"
    @keydown.esc.stop.prevent="backOrClose"
    @tap="close"
  >
    <view
      v-if="inspecting"
      class="dialect-selector__sheet"
      @tap.stop
    >
      <view class="dialect-selector__header">
        <view class="dialect-selector__title">
          {{ nodeName(inspecting) }}
        </view>
        <BaseButton
          ref="backToChoices"
          size="small"
          variant="ghost"
          toolbar
          icon="arrow-left"
          title="返回选择"
          aria-label="返回选择"
          @click="backOrClose"
        />
      </view>
      <scroll-view
        scroll-y
        class="dialect-selector__body"
        tabindex="0"
      >
        <DialectProfile
          :dialect="inspecting"
          :catalog="accentCatalog"
        />
      </scroll-view>
    </view>
    <view
      v-show="!inspecting"
      class="dialect-selector__sheet"
      @tap.stop
    >
      <view class="dialect-selector__header">
        <view>
          <view
            class="dialect-selector__title"
            role="heading"
            aria-level="2"
          >
            {{ title }}
          </view>
          <view
            v-if="purpose"
            class="dialect-selector__purpose"
          >
            当前{{ purpose === 'accent' ? '首选口音' : '查词范围' }} · {{ currentLabel }}
            <view>
              {{ purpose === 'accent' ? '本机优先显示和播放此口音，不改变查词范围或录音归属。'
                : '只筛选查词结果，不改变首选口音。' }}
            </view>
          </view>
          <BaseButton
            v-if="resetLabel"
            size="extra-small"
            variant="text"
            :text="resetLabel"
            @click="resetChoice"
          />
        </view>
        <BaseButton
          size="small"
          variant="ghost"
          toolbar
          icon="close"
          title="关闭"
          aria-label="关闭"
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
        placeholder="输入市县、乡镇或口音名称"
      />
      <BaseField
        v-else-if="mode === 'place' && accentCatalog"
        v-model="placeQuery"
        name="accent_place_search"
        label="搜索区县、乡镇或村社"
        clearable
        placeholder="输入乡镇、街道或村名"
      />

      <view
        v-if="showShortcuts"
        class="dialect-selector__shortcuts"
      >
        <view class="dialect-selector__section-label">
          {{ purpose === 'accent' ? '首选口音' : purpose === 'scope' ? '查词范围' : '默认与最近使用' }}
        </view>
        <view class="dialect-selector__chips">
          <BaseButton
            v-if="resolvedDefaultDialect"
            size="small"
            variant="ghost"
            :text="`${defaultLabel} · ${labelFor(resolvedDefaultDialect)}`"
            @click="selectNode(resolvedDefaultDialect)"
          />
          <BaseButton
            v-for="dialect in recentDialects"
            :key="dialect.id"
            size="small"
            variant="ghost"
            :text="`${recentLabel} · ${labelFor(dialect)}`"
            @click="selectNode(dialect)"
          />
        </view>
      </view>

      <scroll-view
        :key="bodyKey"
        scroll-y
        class="dialect-selector__body"
        :class="{ 'accent-body': mode === 'accent' }"
      >
        <view
          v-if="levelBack"
          class="level-row"
        >
          <BaseButton
            size="small"
            variant="ghost"
            toolbar
            icon="chevron-left"
            :title="levelBack"
            :aria-label="levelBack"
            @click="levelUp"
          />
          <scroll-view
            v-if="peers.length > 1"
            scroll-x
            :show-scrollbar="false"
            :scroll-into-view="'peer-' + peerIndex"
          >
            <view
              class="level-tabs"
              role="group"
              aria-label="切换地点"
            >
              <view
                v-for="(item, index) in peers"
                :id="'peer-' + index"
                :key="index"
              >
                <BaseButton
                  size="extra-small"
                  :variant="peerIndex === index ? 'primary' : 'ghost'"
                  :aria-pressed="String(peerIndex === index)"
                  :text="item.label || item.name"
                  :aria-label="item.full_name || item.label"
                  @click="selectedAccentPlaceCode = item.code"
                />
              </view>
            </view>
          </scroll-view>
          <text
            v-if="mode === 'accent'"
            class="dialect-selector__path"
          >
            {{ accentHeading }}
          </text>
        </view>
        <BaseLoading
          v-if="mode === 'place' && accentLoading"
          text="正在读取莆仙口音资料"
        />
        <EmptyState
          v-else-if="mode === 'place' && !accentCatalog"
          title="暂时读不到莆仙口音资料"
          description="仍可在全部方言里逐级选择。"
          action-text="重试"
          @action="loadAccentData"
        />
        <template v-else-if="mode === 'place'">
          <view class="dialect-selector__panel">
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
                <view
                  class="dialect-selector__result-copy"
                  role="button"
                  tabindex="0"
                  :aria-label="place.full_name"
                  @click="selectedAccentPlaceCode = place.code"
                  @keydown.enter.space.prevent="selectedAccentPlaceCode = place.code"
                >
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
              <BaseLoading v-if="localBusy" />
              <view
                v-else-if="!placeRegions.length && !placeResults.length"
                class="dialect-selector__empty"
              >
                {{ localError ? '村社目录暂不可用，可改搜乡镇' : '没有找到可选地点，可改搜上级地名' }}
              </view>
            </template>
          </view>
        </template>

        <template v-else-if="mode === 'accent'">
          <view
            class="accent-tree"
            role="group"
            aria-label="口音分区"
          >
            <view
              v-for="row in accentRows"
              :key="row.key"
              class="accent-branch"
              :class="['depth-' + row.depth, { 'is-selected': row.selected }]"
            >
              <BaseButton
                class="accent-branch__name"
                size="small"
                shape="rectangle"
                block
                :icon="row.direct ? (row.selected ? 'check' : '')
                  : (row.open ? 'chevron-down' : 'chevron-right')"
                :variant="row.selected ? 'primary' : 'ghost'"
                :aria-pressed="row.direct ? String(row.selected) : undefined"
                :text="row.label"
                :aria-expanded="row.direct ? undefined : row.open"
                :aria-label="(row.direct ? '选择' : (row.open ? '收起' : '展开')) + row.label"
                @click="row.direct ? selectNode(row.dialect) : toggleBranch(row)"
              />
              <BaseButton
                v-if="row.direct && row.hasPlaces"
                class="accent-branch__action"
                shape="rectangle"
                size="small"
                variant="ghost"
                :text="row.open ? '收起' : '地点'"
                :aria-expanded="row.open"
                :aria-label="'查看' + row.label + '的地点'"
                @click="toggleBranch(row)"
              />
              <BaseButton
                v-if="row.dialect && !row.direct"
                class="accent-branch__action"
                shape="rectangle"
                :aria-pressed="String(row.selected)"
                size="small"
                variant="ghost"
                text="选整片"
                :aria-label="'选择' + row.label"
                @click="selectNode(row.dialect)"
              />
              <BaseButton
                v-if="row.dialect"
                size="small"
                variant="ghost"
                toolbar
                icon="info-circle"
                :title="'查看' + row.label + '的方言介绍'"
                :aria-label="'查看' + row.label + '的方言介绍'"
                @click="inspect(row.dialect)"
              />
            </view>
            <view
              v-if="!accentRows.length"
              class="dialect-selector__empty"
            >
              暂时没有可选口音
            </view>
          </view>
        </template>

        <template v-else-if="query || selectedRegion">
          <view class="dialect-selector__result-heading">
            <view class="dialect-selector__section-label">
              {{ selectedRegion ? selectedRegion.label : '搜索结果' }}
            </view>
            <BaseButton
              v-if="selectedRegion"
              size="small"
              variant="ghost"
              text="返回全部方言"
              @click="regionFilter = ''"
            />
          </view>
          <view
            v-if="placeHits.length"
            class="dialect-selector__path"
          >
            同一地名可能有多种口音，请按自己的说法选择。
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
                {{ resultName(dialect) }}
              </view>
              <view class="dialect-selector__path">
                {{ resultPath(dialect) }}
              </view>
            </view>
            <BaseButton
              v-if="hasLocations(dialect)"
              size="small"
              variant="ghost"
              text="地点"
              :aria-label="'查看' + nodeName(dialect) + '的地点'"
              @click="showLocations(dialect)"
            />
            <BaseButton
              size="small"
              variant="ghost"
              toolbar
              icon="info-circle"
              :title="`查看${nodeName(dialect)}的方言介绍`"
              :aria-label="`查看${nodeName(dialect)}的方言介绍`"
              @click="inspect(dialect)"
            />
            <BaseButton
              size="small"
              :variant="isSelected(dialect) ? 'primary' : 'ghost'"
              :text="searchItemAction(dialect)"
              @click="selectNode(dialect)"
            />
          </view>
          <BaseLoading
            v-if="placeLookupBusy && !searchResults.length"
            text="正在查找关联口音"
          />
          <view
            v-else-if="!searchResults.length"
            class="dialect-selector__empty"
          >
            {{ placeLookupFailed ? '地名查询暂不可用，可以返回逐级选择' : '没有找到这个名称，可以返回逐级选择' }}
          </view>
        </template>

        <template v-else>
          <view
            v-if="regionGroups.length && !currentNode"
            class="dialect-selector__panel"
            role="group"
            aria-label="按市县找口音"
          >
            <view class="dialect-selector__section-label">
              按市县找口音
            </view>
            <view class="dialect-selector__chips">
              <BaseButton
                v-for="group in visibleRegions"
                :key="group.label"
                size="small"
                variant="ghost"
                :text="group.label"
                @click="regionFilter = group.label"
              />
              <BaseButton
                v-if="regionGroups.length > 6"
                size="small"
                variant="ghost"
                :text="expandRegions ? '收起' : '更多市县'"
                @click="expandRegions = !expandRegions"
              />
            </view>
          </view>
          <view class="dialect-selector__breadcrumbs">
            <text
              class="dialect-selector__crumb"
              role="button"
              tabindex="0"
              @tap="goToLevel(-1)"
              @keydown.enter.space.prevent="goToLevel(-1)"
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
                role="button"
                tabindex="0"
                @tap="goToLevel(index)"
                @keydown.enter.space.prevent="goToLevel(index)"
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
                  toolbar
                  icon="chevron-left"
                  title="返回上一级"
                  aria-label="返回上一级"
                  @click="goToLevel(cursorPath.length - 2)"
                />
                <text class="dialect-selector__current-kicker">
                  {{ purpose === 'accent' ? '当前查看的口音' : '当前已知范围' }}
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
                {{ purpose === 'accent' ? '不确定更细的口音时，可以选这里' : '不确定更细地点时，可以直接选择当前范围' }}
              </text>
              <BaseButton
                size="small"
                variant="ghost"
                toolbar
                icon="info-circle"
                :title="`查看${nodeName(currentNode)}的方言介绍`"
                :aria-label="`查看${nodeName(currentNode)}的方言介绍`"
                @click="inspect(currentNode)"
              />
              <BaseButton
                :variant="isSelected(currentNode) ? 'primary' : 'ghost'"
                :text="isSelected(currentNode) ? '已选择这里' : '就选这里'"
                @click="selectNode(currentNode)"
              />
            </view>
          </view>

          <view class="dialect-selector__section-label">
            {{ currentNode ? '继续细分（可选）' : firstStep }}
          </view>
          <view
            v-for="dialect in childNodes"
            :key="dialect.id"
            class="dialect-selector__node-row"
          >
            <view
              tabindex="0"
              :class="['dialect-selector__node', isSelected(dialect) ? 'is-selected' : '']"
              role="button"
              :aria-label="`${nodeName(dialect)}${drillable(dialect) ? '，继续细分' : '，选择这里'}`"
              @keydown.enter.space.prevent="openNode(dialect)"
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
                {{ drillable(dialect) ? '进入 ›' : '选择' }}
              </text>
            </view>
            <BaseButton
              v-if="hasLocations(dialect)"
              size="small"
              variant="ghost"
              text="地点"
              :aria-label="'查看' + nodeName(dialect) + '的地点'"
              @click="cursorId = dialect.id"
            />
            <BaseButton
              size="small"
              variant="ghost"
              toolbar
              icon="info-circle"
              :title="`查看${nodeName(dialect)}的方言介绍`"
              :aria-label="`查看${nodeName(dialect)}的方言介绍`"
              @click="inspect(dialect)"
            />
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
import { productProfile } from '@/services/productProfile';
import rawRequest from '@/utils/rawRequest';
import AccentPlaceChoices from '@/components/AccentPlaceChoices.vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseField from '@/components/BaseField.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import DialectProfile from '@/components/DialectProfile.vue';
import EmptyState from '@/components/EmptyState.vue';
import { dialectDisplayDetail, dialectRegionGroups, placeDialectIds } from '@/utils/dialectDisplay';
import { publicDialectNames } from '@/utils/dialectPublicNames';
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
import {
  isZone, taxonomyFor, zoneOrder, zonePath,
} from '@/utils/puxianTaxonomy';
import { loadAccentCatalog } from '@/services/accentCatalog';
import { readAppSession } from '@/services/session';

const MAX_RECENT = 4;
const RECENT_KEY = 'dialect-selector:recent';
const MODES = [
  { key: 'tree', label: '全部方言' },
  { key: 'place', label: '按地名找' },
  { key: 'accent', label: '按口音找' },
];

function zoneRank(node) {
  const index = zoneOrder.indexOf(node.label);
  return index < 0 ? zoneOrder.length : index;
}

function flatten(nodes = []) {
  return nodes.flatMap((node) => [node, ...flatten(node.children || [])]);
}

export default {
  name: 'DialectSelector',
  components: {
    AccentPlaceChoices, BaseButton, BaseField, BaseLoading, DialectProfile, EmptyState,
  },
  props: {
    visible: { type: Boolean, default: false },
    value: { type: [Number, String], default: '' },
    dialects: { type: Array, default: () => [] },
    defaultDialect: { type: Object, default: null },
    allowProfileFallback: { type: Boolean, default: true },
    useRecent: { type: Boolean, default: true },
    purpose: { type: String, default: '', validator: (value) => ['', 'scope', 'accent'].includes(value) },
    currentLabel: { type: String, default: '' },
    resetLabel: { type: String, default: '' },
    title: { type: String, default: '选择地区范围' },
    ownerScope: { type: [Number, String], default: 'guest' },
    initialMode: {
      type: String,
      default: '',
      validator: (value) => !value || MODES.some(({ key }) => value === key),
    },
  },
  emits: ['reset', 'change', 'close', 'update:visible'],
  data() {
    return {
      inspecting: null,
      cursorId: null,
      query: '',
      regionFilter: '',
      expandRegions: false,
      placeHits: [],
      placeLookup: 0,
      placeLookupBusy: false,
      placeLookupFailed: false,
      recentIds: [],
      modes: MODES,
      mode: 'tree',
      accentCatalog: null,
      accentLoading: false,
      placeQuery: '',
      localRows: [],
      localBusy: false,
      localError: false,
      localSearch: 0,
      placePrefecture: '',
      placeCounty: '',
      selectedAccentPlaceCode: '',
      accentKeys: [],
    };
  },
  computed: {
    tree() {
      return buildDialectTree(this.dialects);
    },
    flatDialects() {
      return flatten(this.tree);
    },
    regionGroups() {
      return dialectRegionGroups(this.flatDialects);
    },
    visibleRegions() {
      return this.expandRegions ? this.regionGroups : this.regionGroups.slice(0, 6);
    },
    selectedRegion() {
      if (!this.regionFilter) return null;
      return this.regionGroups.find(({ label }) => label === this.regionFilter);
    },
    firstStep() {
      return this.purpose === 'accent' ? '选择常听的口音' : '先选择你确定的大范围';
    },
    defaultLabel() {
      if (this.purpose === 'scope') return '本站默认范围';
      return this.purpose === 'accent' ? '账号默认口音' : '默认';
    },
    recentLabel() {
      if (this.purpose === 'scope') return '最近范围';
      return this.purpose === 'accent' ? '最近口音' : '最近';
    },
    showShortcuts() {
      return this.mode === 'tree' && !this.query && !this.selectedRegion
        && (this.resolvedDefaultDialect || this.recentDialects.length);
    },
    locations() {
      const points = new Map();
      this.flatDialects.forEach((dialect) => {
        if (isZone(dialect) || !dialect.id) return;
        const zone = taxonomyFor(dialect);
        if (!zone?.micro_code) return;
        if (!points.has(zone.qualified_code)) points.set(zone.qualified_code, []);
        points.get(zone.qualified_code).push(dialect);
      });
      return points;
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
      if (this.mode === 'accent') return 'accent';
      if (this.mode !== 'place') return this.query || this.selectedRegion ? 'results' : 'tree';
      return `place:${this.selectedAccentPlaceCode || (this.placeKeyword && 'search')
        || this.placeCounty || this.placePrefecture || 'root'}`;
    },
    levelBack() {
      if (this.mode === 'place') {
        if (this.selectedAccentPlace) return '返回地点列表';
        if (!this.placeKeyword && this.placePrefecture) return '返回上一级';
      }
      return this.mode === 'accent' && this.accentKeys.length ? '返回上一级' : '';
    },
    peers() {
      return this.mode === 'place' && this.selectedAccentPlace ? this.placeResults : [];
    },
    peerIndex() {
      return this.peers.indexOf(this.selectedAccentPlace);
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
      return this.placeResults.find(({ code }) => code === this.selectedAccentPlaceCode)
        || this.accentPlaces.find(({ code }) => code === this.selectedAccentPlaceCode) || null;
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
        const towns = this.accentPlaces.filter(({ full_name: name }) => (
          name.includes(this.placeKeyword)
        ));
        const byId = new Map(this.dialects.map((d) => [d.id, d]));
        const villages = this.localRows.flatMap((row) => {
          const town = this.accentPlaces.find((item) => item.code === row.town_code);
          const ids = row.dialect_ids || [];
          const areas = ids.map((id) => byId.get(id)).filter(Boolean).map((point) => ({
            key: String(point.id),
            label: dialectBreadcrumb(point),
            dialect_leaf: point.qualified_code,
          }));
          // A recorded locality is not automatically a dialect. Only explicit
          // mappings replace the (clearly identified) town recommendations.
          if (!areas.length && (!town || ids.length)) return [];
          return [{
            ...town,
            code: `local-${row.id}`,
            name: row.name,
            full_name: row.full_name,
            parentHint: areas.length ? '' : town.name,
            sub_areas: areas.length ? areas : town.sub_areas,
          }];
        });
        return [...towns, ...villages];
      }
      if (!this.placeCounty) return [];
      return this.accentPlaces.filter(({ prefecture, county }) => (
        prefecture === this.placePrefecture && county === this.placeCounty
      ));
    },
    placeHeading() {
      if (this.placeKeyword) return '匹配地点';
      if (this.placeCounty) return `${this.placePrefecture} › ${this.placeCounty}`;
      return this.placePrefecture || '先选地市';
    },
    // Several localities can share a microzone. Only caller-provided IDs
    // are selectable, even if the taxonomy contains a matching zone name.
    accentTree() {
      const root = { children: [] };
      this.allowedByCode.forEach((dialect, code) => {
        if (!dialect.id) return;
        const path = zonePath(dialect);
        if (!path.length) return;
        let node = root;
        path.forEach((label) => {
          let branch = node.children.find((item) => item.label === label);
          if (!branch) {
            branch = { label, children: [] };
            node.children.push(branch);
          }
          node = branch;
        });
        if (isZone(code)) node.dialect = dialect;
        else node.children.push({ dialect, label: this.nodeName(dialect), children: [] });
      });
      return root.children;
    },
    accentHeading() {
      return this.accentKeys.join(' › ');
    },
    accentRows() {
      const rows = [];
      const append = (children, parents) => {
        const depth = parents.length;
        [...children].sort((a, b) => zoneRank(a) - zoneRank(b)).forEach((node) => {
          const { dialect, label } = node;
          const path = [...parents, label];
          const open = this.accentKeys[depth] === label;
          rows.push({
            label,
            dialect,
            depth,
            open,
            path,
            key: dialect?.qualified_code || label,
            direct: dialect && (depth >= 2 || !node.children.length),
            hasPlaces: node.children.length > 0,
            selected: Boolean(dialect && this.isSelected(dialect)),
          });
          if (open) append(node.children, path);
        });
      };
      append(this.accentTree, []);
      return rows;
    },
    cursorPath() {
      return findDialectPath(this.tree, this.cursorId);
    },
    currentNode() {
      return this.cursorPath[this.cursorPath.length - 1] || null;
    },
    childNodes() {
      const points = this.locations.get(this.currentNode?.qualified_code);
      if (points) return points;
      const nodes = this.currentNode?.children || this.tree;
      return [...nodes].sort((a, b) => {
        const rank = (node) => (isZone(node) ? zoneOrder.indexOf(this.nodeName(node))
          : zoneOrder.length);
        return rank(a) - rank(b);
      });
    },
    resolvedDefaultDialect() {
      const requested = this.defaultDialect
        || (this.allowProfileFallback ? readAppSession().user?.primary_dialect : null);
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
      if (!keyword) return this.selectedRegion?.members || [];
      const linkedDialect = findDialectByCode(this.flatDialects, keyword);
      const hits = new Set(this.placeHits);
      const rank = (dialect) => {
        if (dialect === linkedDialect) return 0;
        const name = this.nodeName(dialect).toLowerCase();
        if (isZone(dialect) && (name === keyword || name.slice(0, -2) === keyword)) return 1;
        if (name === keyword) return 2;
        const { common, regions } = publicDialectNames(dialect);
        if ([common, ...regions].some((label) => label.toLowerCase() === keyword)) return 3;
        if (hits.has(String(dialect.id))) return 4;
        const labels = [
          common + regions.join(''), dialect.name, dialect.qualified_code, dialect.code,
          ...(Array.isArray(dialect.aliases) ? dialect.aliases : []),
          dialectBreadcrumb(dialect, this.dialects),
        ];
        return labels.some((label) => label?.toLowerCase?.().includes(keyword)) ? 5 : -1;
      };
      return this.flatDialects.map((dialect) => ({ dialect, rank: rank(dialect) }))
        .filter((row) => row.rank >= 0).sort((a, b) => a.rank - b.rank)
        .slice(0, 30)
        .map((row) => row.dialect);
    },
  },
  watch: {
    placeQuery() {
      this.selectedAccentPlaceCode = '';
      this.findLocalNames();
    },
    query() {
      this.regionFilter = '';
      this.findMappedPlaces();
    },
    mode() {
      this.findLocalNames();
      this.findMappedPlaces();
    },
    hasHinghwaDialects() {
      if (this.visible) this.openAtSelection();
    },
    useRecent() {
      if (this.visible) this.loadRecent();
    },
    ownerScope() {
      if (this.visible && this.purpose) this.close();
      else if (this.visible) this.loadRecent();
    },
    value(next) {
      if (!this.visible) return;
      const path = findDialectPath(this.tree, next);
      this.cursorId = path[path.length - 1]?.id || null;
    },
    visible: {
      immediate: true,
      handler(next) {
        this.inspecting = null;
        this.profileOpener = null;
        if (!next) {
          this.findLocalNames();
          this.findMappedPlaces();
          return;
        }
        this.regionFilter = '';
        this.expandRegions = false;
        this.query = '';
        this.placeQuery = '';
        this.placePrefecture = '';
        this.placeCounty = '';
        this.selectedAccentPlaceCode = '';
        this.openAtSelection();
        this.loadRecent();
        const path = findDialectPath(this.tree, this.value);
        this.cursorId = path[path.length - 1]?.id || null;
      },
    },
  },
  beforeUnmount() {
    this.localSearch += 1;
    clearTimeout(this.localTimer);
    this.placeLookup += 1;
    clearTimeout(this.placeTimer);
  },
  methods: {
    findMappedPlaces() {
      clearTimeout(this.placeTimer);
      this.placeLookup += 1;
      this.placeHits = [];
      this.placeLookupFailed = false;
      const q = String(this.query || '').trim();
      this.placeLookupBusy = this.visible && this.mode === 'tree'
        && /^[\u3400-\u9fff]{2,20}$/u.test(q) && !/村|社区|巷|门牌/u.test(q);
      if (!this.placeLookupBusy) return;
      const ticket = this.placeLookup;
      this.placeTimer = setTimeout(async () => {
        try {
          const data = await rawRequest.get('/lexicon/places/', { q, include_mapping: 'true' }, {
            auth: false, visitor: false, loading: false,
          });
          if (ticket !== this.placeLookup) return;
          this.placeHits = placeDialectIds(data?.results, q, this.flatDialects);
        } catch {
          if (ticket === this.placeLookup) this.placeLookupFailed = true;
        } finally {
          if (ticket === this.placeLookup) this.placeLookupBusy = false;
        }
      }, 270);
    },
    findLocalNames() {
      clearTimeout(this.localTimer);
      this.localSearch += 1;
      this.localRows = [];
      this.localError = false;
      const q = this.placeKeyword;
      this.localBusy = this.visible && this.mode === 'place' && q.length >= 2 && q.length <= 80;
      if (!this.localBusy) return;
      const ticket = this.localSearch;
      this.localTimer = setTimeout(async () => {
        try {
          const reply = await rawRequest.get('/recordings/local-places/', { q }, {
            auth: false, visitor: false, loading: false,
          });
          if (ticket !== this.localSearch) return;
          this.localRows = Array.isArray(reply?.results) ? reply.results : [];
        } catch {
          if (ticket === this.localSearch) this.localError = true;
        } finally {
          if (ticket === this.localSearch) this.localBusy = false;
        }
      }, 270);
    },
    // Only initialise on opening or first directory load. Collapsing a branch
    // or switching tabs must not be undone by a computed default.
    openAtSelection() {
      this.accentKeys = [];
      if (!this.hasHinghwaDialects) {
        this.showMode('tree');
        return;
      }
      const chosen = this.dialects.find((row) => this.isSelected(row));
      const tag = taxonomyFor(chosen);
      const target = tag && this.allowedByCode.get(tag.qualified_code);
      if (tag) this.accentKeys = zonePath(chosen).slice(0, target ? 2 : 3);
      else {
        let choices = this.accentTree;
        while (choices.length === 1 && choices[0].children.length) {
          const [only] = choices;
          if (this.accentKeys.length === 2 && only.dialect) break;
          this.accentKeys.push(only.label);
          choices = only.children;
        }
      }
      const single = !chosen && this.accentKeys.length && this.dialects.every(taxonomyFor);
      this.showMode(this.initialMode || (target || single ? 'accent' : 'tree'));
    },
    showMode(mode) {
      this.mode = mode;
      if (mode === 'place' && !this.accentCatalog) this.loadAccentData();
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
    toggleBranch(row) {
      this.accentKeys = row.open ? row.path.slice(0, -1) : row.path;
    },
    levelUp() {
      if (this.mode === 'accent') this.accentKeys = this.accentKeys.slice(0, -1);
      else this.goBackFromPlace();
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
      if (this.purpose) {
        const host = typeof window === 'undefined' ? '' : window.location.host;
        return `${RECENT_KEY}:${productProfile.key}:${host}:${this.purpose}:${this.ownerScope || 'guest'}`;
      }
      return `${RECENT_KEY}:${this.ownerScope || 'guest'}`;
    },
    loadRecent() {
      if (!this.useRecent) { this.recentIds = []; return; }
      try {
        const stored = JSON.parse(uni.getStorageSync(this.storageKey()) || '[]');
        this.recentIds = Array.isArray(stored) ? stored.slice(0, MAX_RECENT) : [];
      } catch (error) {
        this.recentIds = [];
      }
    },
    remember(id) {
      if (!this.useRecent) return;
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
    resultName(dialect) {
      return dialectDisplayDetail(dialect)?.name || this.nodeName(dialect);
    },
    resultPath(dialect) {
      const academic = dialectDisplayDetail(dialect)?.academic;
      return academic ? `学术分片 · ${academic}` : this.breadcrumbFor(dialect);
    },
    labelFor(dialect) {
      return dialectCardLabel(dialect, this.dialects);
    },
    nodeName(dialect) {
      if (isZone(dialect)) return zonePath(dialect).pop();
      return taxonomyFor(dialect) ? dialect.name : naturalDialectName(dialect?.name);
    },
    hasLocations(dialect) {
      return this.locations.has(dialect.qualified_code);
    },
    nodeNote(dialect) {
      const points = this.locations.get(dialect.qualified_code);
      if (points) return `${points.length} 个地点`;
      const accent = dialectAccentNote(dialect);
      if (accent) return accent;
      return dialect.children?.length ? `${dialect.children.length} 个可选细分` : '可直接选择';
    },
    isSelected(dialect) {
      return String(dialect?.id) === String(this.value);
    },
    inspect(dialect) {
      this.inspecting = dialect;
      // #ifdef H5
      this.profileOpener = document.activeElement;
      this.$nextTick(() => this.$refs.backToChoices?.$el?.focus?.());
      // #endif
    },
    backOrClose() {
      if (!this.inspecting) {
        this.close();
        return;
      }
      this.inspecting = null;
      // #ifdef H5
      this.$nextTick(() => this.profileOpener?.focus?.());
      // #endif
    },
    drillable(dialect) {
      return dialect?.children?.length && !(isZone(dialect) && taxonomyFor(dialect).micro_code);
    },
    openNode(dialect) {
      if (!this.drillable(dialect)) {
        this.selectNode(dialect);
        return;
      }
      this.cursorId = dialect.id;
    },
    inspectSearchResult(dialect) {
      this.regionFilter = '';
      this.query = '';
      this.openNode(dialect);
    },
    showLocations(dialect) {
      this.regionFilter = '';
      this.query = '';
      this.cursorId = dialect.id;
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
    resetChoice() {
      this.$emit('reset');
      this.close();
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
  display: flex;
  flex-direction: column;
  width: 100%;
  max-width: min(920rpx, 620px);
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

.level-row {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
  gap: 10rpx;
  align-items: center;
  margin-bottom: 12rpx;
}
.level-tabs {
  display: inline-flex;
  gap: 10rpx;
  white-space: nowrap;
}
.level-tabs > view { flex: none; }
.level-row :deep(.base-button) { margin-inline: 0; }

.dialect-selector__panel {
  display: grid;
  gap: 12rpx;
  padding: 4rpx 2rpx 18rpx;
}

.dialect-selector__body.accent-body { height: 58vh; margin-top: 0; }
.accent-body .level-row { margin: 0; }
.accent-tree { padding: 2px 0 8px; }
.accent-branch {
  position: relative;
  display: flex;
  min-height: 44px;
  align-items: center;
  color: var(--text-color);
  font-size: var(--font-size-base);
  font-weight: 600;
  --toolbar-ink: var(--text-secondary-color);
}
.accent-branch.depth-0 {
  background: var(--surface-subtle-color);
  border-radius: var(--radius-sm);
  font-size: var(--font-size-lg);
  font-weight: 700;
}
.accent-branch + .depth-0 { margin-top: 4px; }
.accent-branch.depth-1 { margin-left: 14px; }
.accent-branch.depth-2 { margin-left: 32px; }
.accent-branch.depth-3 { margin-left: 50px; font-weight: 400; }
.accent-branch:not(.depth-0) {
  padding-left: 8px;
  border-left: 1px solid var(--border-color);
}
.accent-branch:not(.depth-0)::before {
  content: '';
  position: absolute;
  left: 0;
  width: 8px;
  border-top: 1px solid var(--border-color);
}
.accent-branch.is-selected {
  background: var(--accent-subtle-color);
  box-shadow: inset 3px 0 var(--accent-color);
}
.accent-tree .accent-branch :deep(.base-button) {
  margin: 0;
  background: transparent;
  box-shadow: none;
  border: none;
  letter-spacing: normal;
  text-shadow: none;
  animation: none;
}
.accent-branch :deep(.base-button)::after { border: 0; }
.accent-tree .accent-branch .accent-branch__name {
  flex: 1;
  min-width: 0;
  min-height: 44px;
  height: auto;
  padding: 5px 8px;
  gap: 4px;
  justify-content: flex-start;
  text-align: left;
  white-space: normal;
  overflow-wrap: anywhere;
  border-radius: var(--radius-sm);
  font: inherit;
  color: var(--text-color);
}
.accent-branch :deep(.t-button__content) { min-width: 0; }
.accent-tree .accent-branch .accent-branch__action {
  flex: none;
  min-height: 40px;
  padding: 0 8px;
  color: var(--text-secondary-color);
  border-radius: var(--radius-sm);
}
.accent-branch :deep(.base-button):focus-visible {
  outline: 2px solid var(--accent-color);
  outline-offset: -2px;
}
.accent-tree .accent-branch :deep(.base-button):active {
  background: var(--accent-subtle-color);
}
@media (hover: hover) {
  .accent-tree .accent-branch :deep(.base-button):hover {
    background: var(--accent-subtle-color);
    text-decoration: underline;
  }
}

.dialect-selector__context {
  margin: 4rpx 0;
  font-size: 27rpx;
  font-weight: 700;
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
  min-height: 0;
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

.dialect-selector__result-heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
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
.dialect-selector__node-row {
  min-height: 92rpx;
  padding: 16rpx 8rpx;
  border-bottom: 1rpx solid var(--border-color);
}

.dialect-selector__result-copy {
  flex: 1 1 6em;
  overflow-wrap: anywhere;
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
  overflow-y: auto;
  max-height: 88vh;
}
.dialect-selector__body {
  flex: 1 1 auto;
  min-height: 120rpx;
  overflow-y: auto;
}
.dialect-selector__purpose {
  font-size: var(--font-size-sm);
  line-height: 1.4;
  overflow-wrap: anywhere;
}
.dialect-selector__purpose > view { color: var(--muted-color); font-size: var(--font-size-xs); }
.dialect-selector__header { margin-bottom: var(--space-2); flex-shrink: 0; }
.dialect-selector__shortcuts { padding: var(--space-2); margin-top: var(--space-2); }
.dialect-selector__current { align-items: flex-start; flex-wrap: wrap; }
.dialect-selector__current > view { min-width: 0; overflow-wrap: anywhere; }
.dialect-selector__level {
  display: flex;
  align-items: center;
  gap: var(--space-2);
  flex-wrap: wrap;
}
.dialect-selector__confirm,
.dialect-selector__node-row { display: flex; align-items: center; gap: var(--space-2); }
.dialect-selector__confirm { flex-wrap: wrap; justify-content: flex-end; width: 100%; }
.dialect-selector__hint { flex: 1 1 9em; }
.dialect-selector__node { flex: 1; min-width: 0; min-height: 44px; overflow-wrap: anywhere; }
.dialect-selector__node,
.dialect-selector__crumb,
.dialect-selector__result-copy[role="button"] { cursor: pointer; }
.dialect-selector__node:focus-visible,
.dialect-selector__crumb:focus-visible,
.dialect-selector__result-copy:focus-visible { outline: 2px solid var(--accent-color); }
.dialect-selector__result { flex-wrap: wrap; gap: var(--space-2); }
</style>
