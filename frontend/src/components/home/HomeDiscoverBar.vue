<template>
  <view
    class="home-discover"
    role="region"
    aria-label="快速查词与精选有声图鉴"
  >
    <view
      class="home-discover__search"
      role="button"
      tabindex="0"
      aria-label="快速查词，进入查词页"
      @tap="openSearch"
      @keydown.enter.space.prevent="openSearch"
    >
      <view
        class="home-discover__search-icon"
        aria-hidden="true"
      >
        <TIcon
          name="search"
          size="16px"
          :aria-hidden="true"
        />
      </view>
      <text class="home-discover__search-placeholder">
        搜普通话意思、方言字词或点菜怎么说…
      </text>
      <text
        class="home-discover__search-cta"
        aria-hidden="true"
      >
        查词 ›
      </text>
    </view>

    <scroll-view
      scroll-x
      :show-scrollbar="false"
      class="home-discover__rail"
    >
      <view
        class="home-discover__cards"
        role="group"
        aria-label="精选有声图鉴"
      >
        <view
          v-for="item in showcaseItems"
          :key="item.id"
          class="home-discover__card"
          role="button"
          tabindex="0"
          :aria-label="`打开${item.title}图鉴`"
          @tap="openShowcase(item)"
          @keydown.enter.space.prevent="openShowcase(item)"
        >
          <view
            class="home-discover__badge"
            :class="`home-discover__badge--${item.tone}`"
            aria-hidden="true"
          >
            <TIcon
              :name="item.icon"
              size="16px"
              :aria-hidden="true"
            />
          </view>
          <view class="home-discover__copy">
            <text class="home-discover__title">
              {{ item.title }}
            </text>
            <text class="home-discover__subtitle">
              {{ item.subtitle }}
            </text>
          </view>
        </view>
      </view>
    </scroll-view>
  </view>
</template>

<script>
import TIcon from '@tdesign/uniapp/icon/icon.vue';
import { useDialectCapabilities } from '@/services/dialectCapabilities';
import { notify } from '@/services/feedback';
import { listAllDialects } from '@/services/guantou';
import {
  goCollectionDetail, goCollections, openPage, ROUTES,
} from '@/services/navigation';
import { enabledLocalTools, productProfile } from '@/services/productProfile';
import { findDialectById } from '@/utils/dialectTree';

function normalizeDialect(value) {
  return typeof value === 'string' ? value.trim() : '';
}

function resolveListenScopeCode(explicitScope, listenScope) {
  const direct = String(explicitScope || listenScope?.qualified_code || '').trim();
  if (direct) return direct;
  if (listenScope?.id != null && listenScope.id !== '') {
    const matched = findDialectById(listenScope.id);
    if (matched?.qualified_code) return matched.qualified_code.trim();
  }
  return String(productProfile.default_dialect || '').trim() || 'all';
}

export default {
  name: 'HomeDiscoverBar',
  components: { TIcon },
  props: {
    caps: { type: Object, default: null },
    listenScope: { type: Object, default: null },
    scope: { type: String, default: '' },
  },
  setup(props) {
    const liveCaps = props.caps
      ? null
      : useDialectCapabilities(() => resolveListenScopeCode(props.scope, props.listenScope));
    return { liveCaps };
  },
  computed: {
    resolvedCaps() {
      return this.caps || this.liveCaps || {};
    },
    scopeCode() {
      return resolveListenScopeCode(this.scope, this.listenScope);
    },
    dialectParam() {
      return normalizeDialect(this.scopeCode);
    },
    hasKinship() {
      return enabledLocalTools(this.resolvedCaps).some((tool) => tool.id === 'kinship');
    },
    showcaseItems() {
      const caps = this.resolvedCaps;
      const items = [
        {
          id: 'topics',
          title: '主题集盒',
          subtitle: '按场景逛',
          tone: 'craft',
          icon: 'folder-open',
        },
      ];
      if (caps.hasHeritage) {
        items.push({
          id: 'daily-expressions',
          title: '日常短语',
          subtitle: '点菜寒暄',
          tone: 'food',
          icon: 'chat-bubble-smile',
        });
      }
      if (this.hasKinship) {
        items.push({
          id: 'kinship',
          title: '亲戚称谓',
          subtitle: '关系速算',
          tone: 'kin',
          icon: 'usergroup',
        });
      }
      items.push(
        {
          id: 'atlas',
          title: '有声地图',
          subtitle: '各地读音',
          tone: 'earth',
          icon: 'earth',
        },
        {
          id: 'concepts',
          title: '各地说法',
          subtitle: '同义对照',
          tone: 'sky',
          icon: 'chat-double',
        },
      );
      return items;
    },
  },
  methods: {
    openSearch() {
      openPage(ROUTES.search, { focus: '1' });
    },
    async openShowcase(item) {
      if (item.id === 'atlas') {
        openPage(ROUTES.dialectAtlas);
        return;
      }
      if (item.id === 'concepts') {
        openPage(ROUTES.concepts);
        return;
      }
      const id = this.listenScope?.id;
      const requiresLookup = () => !normalizeDialect(this.scope)
        && !normalizeDialect(this.listenScope?.qualified_code) && id != null && id !== '';
      if (requiresLookup() && !normalizeDialect(findDialectById(id)?.qualified_code)) {
        await listAllDialects(() => this.listenScope?.id === id, { silent: true }).catch(() => []);
      }
      if (this.listenScope?.id !== id) return;
      const dialect = requiresLookup()
        ? normalizeDialect(findDialectById(id)?.qualified_code) : this.dialectParam;
      if (requiresLookup() && !dialect) {
        notify({ title: '暂时无法确认所选地区，请重试' });
        return;
      }
      const dialectQuery = dialect ? { dialect } : {};
      if (item.id === 'topics') {
        goCollections({ shelf: 'official', ...dialectQuery });
        return;
      }
      if (item.id === 'daily-expressions') {
        goCollectionDetail({ preset: 'daily-expressions', ...dialectQuery });
        return;
      }
      if (item.id === 'kinship') {
        goCollectionDetail({ preset: 'kinship', mode: 'calculator', ...dialectQuery });
      }
    },
  },
};
</script>

<style scoped>
.home-discover {
  display: flex;
  flex-direction: column;
  gap: 8px;
  width: 100%;
  min-width: 0;
  max-width: 100%;
  padding: 10px var(--space-3) 4px;
  box-sizing: border-box;
  overflow: hidden;
}

.home-discover__search {
  display: flex;
  align-items: center;
  gap: 8px;
  width: 100%;
  min-width: 0;
  max-width: 100%;
  min-height: 40px;
  padding: 0 12px;
  box-sizing: border-box;
  overflow: hidden;
  border-radius: var(--radius-pill);
  border: 1px solid var(--immersive-border-color);
  background: var(--immersive-surface-color);
  color: var(--on-immersive-color);
  cursor: pointer;
}

.home-discover__search-icon {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  color: var(--immersive-accent-color);
}

.home-discover__search-placeholder {
  flex: 1 1 0;
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  color: var(--on-immersive-muted-color);
  font-size: var(--font-size-sm);
  line-height: 1.35;
}

.home-discover__search-cta {
  flex: none;
  white-space: nowrap;
  color: var(--immersive-accent-color);
  font-size: var(--font-size-xs);
  font-weight: 700;
  line-height: 1;
}

.home-discover__rail {
  display: block;
  width: 100%;
  min-width: 0;
  max-width: 100%;
  box-sizing: border-box;
  overflow: hidden;
  white-space: nowrap;
  line-height: 0;
}

.home-discover__cards {
  display: inline-flex;
  align-items: stretch;
  gap: 8px;
  vertical-align: top;
}

.home-discover__card {
  flex: none;
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-height: 52px;
  padding: 6px 11px 6px 9px;
  box-sizing: border-box;
  border-radius: var(--radius-md);
  border: 1px solid var(--immersive-border-color);
  background: var(--immersive-surface-color);
  color: var(--on-immersive-color);
  cursor: pointer;
}

.home-discover__badge {
  flex: none;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  width: 32px;
  height: 32px;
  border-radius: var(--radius-sm);
  background: var(--immersive-surface-strong-color);
  color: var(--on-immersive-color);
}

.home-discover__badge--craft {
  background: var(--topic-tone-craft-bg);
  color: var(--topic-tone-craft-ink);
}

.home-discover__badge--food {
  background: var(--topic-tone-food-bg);
  color: var(--topic-tone-food-ink);
}

.home-discover__badge--kin {
  background: var(--topic-tone-kin-bg);
  color: var(--topic-tone-kin-ink);
}

.home-discover__badge--earth {
  background: var(--topic-tone-earth-bg);
  color: var(--topic-tone-earth-ink);
}

.home-discover__badge--sky {
  background: var(--topic-tone-sky-bg);
  color: var(--topic-tone-sky-ink);
}

.home-discover__copy {
  display: flex;
  flex-direction: column;
  justify-content: center;
  gap: 2px;
  min-width: 0;
}

.home-discover__title {
  color: var(--on-immersive-color);
  font-size: var(--font-size-sm);
  font-weight: 700;
  line-height: 1.25;
  white-space: nowrap;
}

.home-discover__subtitle {
  color: var(--on-immersive-muted-color);
  font-size: var(--font-size-xs);
  line-height: 1.2;
  white-space: nowrap;
}

.home-discover__search:focus-visible,
.home-discover__card:focus-visible {
  outline: 2px solid var(--immersive-accent-color);
  outline-offset: -2px;
}

.home-discover__search:active,
.home-discover__card:active {
  background: var(--immersive-surface-strong-color);
  border-color: var(--immersive-accent-color);
}

@media (hover: hover) {
  .home-discover__search:hover,
  .home-discover__card:hover {
    border-color: var(--immersive-accent-color);
  }
}

@media screen and (max-height: 500px) and (orientation: landscape) {
  .home-discover {
    padding: 6px var(--space-3) 2px;
    gap: 0;
  }

  .home-discover__search {
    min-height: 34px;
  }

  .home-discover__rail {
    display: none;
  }
}

/* #ifdef H5 */
@media screen and (min-width: 600px) and (max-height: 500px) and (orientation: landscape) {
  .home-discover {
    padding-inline: 24px;
  }
}
/* #endif */
</style>
