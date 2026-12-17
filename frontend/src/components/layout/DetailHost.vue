<template>
  <view
    ref="viewport"
    class="pane-host"
    :class="{ 'pane-host--drawer': target.key === 'record' }"
    @scroll="outerScroll"
  >
    <!-- #ifdef H5 -->
    <component
      :is="view"
      v-if="view"
      ref="content"
      v-bind="bodyProps"
    />
    <BaseLoading
      v-else-if="!failed"
      text="正在打开…"
    />
    <EmptyState
      v-else
      title="暂时无法在此打开"
      action-text="单独打开"
      @action="openSeparate"
    />
    <!-- #endif -->
    <!-- #ifndef H5 -->
    <template v-if="native">
      <EntryDetailBody
        v-if="target.key === 'entry'"
        ref="content"
        :route-params="target.params"
        :route-active="active"
      />
      <RecordingDetailBody
        v-else-if="target.key === 'recording'"
        ref="content"
        :route-params="target.params"
        :route-active="active"
      />
      <ArticleDetailBody
        v-else-if="target.key === 'article'"
        ref="content"
        :route-params="target.params"
        :route-active="active"
      />
      <CollectionDetailBody
        v-else-if="target.key === 'collection'"
        ref="content"
        :route-params="target.params"
        :route-active="active"
      />
      <NativeReadingPane
        v-else
        :target="target"
        @open="openSeparate"
      />
    </template>
    <!-- #endif -->
  </view>
</template>
<script>
import { shallowRef, onBeforeUnmount, provide } from 'vue';
import { openPage } from '@/services/navigation';
import { bindPaneShare } from '@/services/layoutState';
import { publicPageShareMessage } from '@/services/contentShare';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
// #ifndef H5
import NativeReadingPane from './NativeReadingPane.vue';
import EntryDetailBody from '../details/EntryDetailBody.vue';
import RecordingDetailBody from '../details/RecordingDetailBody.vue';
import ArticleDetailBody from '../details/ArticleDetailBody.vue';
import CollectionDetailBody from '../details/CollectionDetailBody.vue';
// #endif

const sharedBodies = ['entry', 'recording', 'article', 'collection'];
// #ifdef H5
const loaders = {
  entry: () => import('@/components/details/EntryDetailBody.vue'),
  article: () => import('@/components/details/ArticleDetailBody.vue'),
  recording: () => import('@/components/details/RecordingDetailBody.vue'),
  collection: () => import('@/components/details/CollectionDetailBody.vue'),
  concept: () => import('@/pages/concepts/details.vue'),
  word: () => import('@/pages/concepts/word.vue'),
  record: () => import('@/pages/recordings/create.vue'),
  sounds: () => import('@/pages/phonology/filter.vue'),
  characters: () => import('@/pages/phonology/characters.vue'),
  accents: () => import('@/pages/phonology/accents.vue'),
};

// Subpackage tools on H5 still have route hooks. Adapt those to the pane
// lifetime, leaving the four shared bodies to their normal component hooks.
function embedded(definition, params) {
  const page = Reflect.get(definition, '__vccOpts') || definition;
  const {
    onLoad, onReady, onShow, onHide, onUnload, created, mounted, beforeUnmount, ...body
  } = page;
  return {
    ...body,
    created() {
      created?.call(this);
      onLoad?.call(this, params);
      onShow?.call(this);
    },
    mounted() {
      mounted?.call(this);
      onReady?.call(this);
    },
    beforeUnmount() {
      onHide?.call(this);
      onUnload?.call(this);
      beforeUnmount?.call(this);
    },
  };
}
// #endif
export default {
  components: {
    BaseLoading,
    EmptyState,
    // #ifndef H5
    NativeReadingPane,
    EntryDetailBody,
    RecordingDetailBody,
    ArticleDetailBody,
    CollectionDetailBody,
    // #endif
  },
  props: {
    target: { type: Object, required: true },
    active: { type: Boolean, default: true },
  },
  setup(props) {
    const { target } = props;
    provide('detailPane', target);
    const view = shallowRef(null);
    const failed = shallowRef(false);
    const content = shallowRef(null);
    const shared = sharedBodies.includes(target.key);
    let native = true;
    let nextAllowed = 0;
    const reachBottom = () => {
      const vm = content.value;
      if (!vm || !props.active || Date.now() < nextAllowed) return;
      // setup() exposes the callback directly, Options API pages may keep
      // it in options. Loading, retry and page cursors belong to the body.
      const callback = vm.onReachBottom || vm.loadNextPage || vm.$options?.onReachBottom;
      if (typeof callback !== 'function') return;
      nextAllowed = Date.now() + 180;
      callback.call(vm);
    };
    provide('detailPaneEnd', reachBottom);
    if (shared) {
      const release = bindPaneShare(target, () => {
        if (!props.active || !content.value) return null;
        return publicPageShareMessage(target.path, target.params, content.value);
      });
      onBeforeUnmount(release);
    }
    // #ifdef H5
    native = false;
    let alive = true;
    onBeforeUnmount(() => { alive = false; });
    const loader = loaders[target.key];
    if (loader) {
      loader().then((module) => {
        if (alive) view.value = shared ? module.default : embedded(module.default, target.params);
      }).catch(() => { failed.value = true; });
    } else failed.value = true;
    // #endif
    return {
      view, failed, content, native, shared, reachBottom,
    };
  },
  computed: {
    bodyProps() {
      return this.shared ? { routeParams: this.target.params, routeActive: this.active } : {};
    },
  },
  methods: {
    openSeparate() { openPage(this.target.path, this.target.params, { standalone: true }); },
    outerScroll(event) {
      // PageShell owns its own scroll. This covers views scrolling the
      // host itself without listening to nested scrolling menus or maps.
      const node = event.currentTarget || this.$refs.viewport?.$el;
      if (node?.clientHeight && node.scrollHeight > node.clientHeight
        && node.scrollHeight - node.scrollTop - node.clientHeight <= 80) this.reachBottom();
    },
  },
};
</script>
<style scoped>
.pane-host {
  width: 100%;
  min-width: 0;
  height: 100%;
  overflow-y: auto;
  background: var(--page-color);
}
.pane-host--drawer {
  position: absolute;
  right: 0;
  top: 0;
  z-index: 9;
  max-width: 610px;
  box-sizing: border-box;
  border-left: 1px solid var(--border-color);
  box-shadow: -12px 0 28px var(--veil-color);
}
</style>
