<template>
  <view
    class="pane-host"
    :class="{ 'pane-host--drawer': target.key === 'record' }"
  >
    <!-- #ifdef H5 -->
    <component
      :is="view"
      v-if="view"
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
    <NativeReadingPane
      :target="target"
      @open="openSeparate"
    />
    <!-- #endif -->
  </view>
</template>
<script>
import { shallowRef, onBeforeUnmount, provide } from 'vue';
import { openPage } from '@/services/navigation';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
// #ifndef H5
import NativeReadingPane from './NativeReadingPane.vue';
// #endif

// #ifdef H5
const loaders = {
  entry: () => import('@/pages/entries/details.vue'),
  concept: () => import('@/pages/concepts/details.vue'),
  word: () => import('@/pages/concepts/word.vue'),
  article: () => import('@/pages/articles/details.vue'),
  collection: () => import('@/pages/collections/details.vue'),
  recording: () => import('@/pages/recordings/details.vue'),
  record: () => import('@/pages/recordings/create.vue'),
};

// A pane loads the exact same SFC as its standalone page. Uni only fires
// page hooks on the outer route, so adapt them to this pane's lifetime.
function embedded(definition, params) {
  const page = Reflect.get(definition, '__vccOpts') || definition;
  const {
    onLoad, onShow, onHide, onUnload, created, beforeUnmount, ...body
  } = page;
  return {
    ...body,
    created() {
      created?.call(this);
      onLoad?.call(this, params);
      onShow?.call(this);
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
    // #endif
  },
  props: { target: { type: Object, required: true } },
  setup(props) {
    provide('detailPane', props.target);
    const view = shallowRef(null);
    const failed = shallowRef(false);
    // #ifdef H5
    let alive = true;
    onBeforeUnmount(() => { alive = false; });
    const { target } = props;
    const loader = loaders[target.key];
    if (loader) {
      loader().then((module) => {
        if (alive) view.value = embedded(module.default, target.params);
      }).catch(() => { failed.value = true; });
    } else failed.value = true;
    // #endif
    return { view, failed };
  },
  methods: {
    openSeparate() { openPage(this.target.path, this.target.params, { standalone: true }); },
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
  border-left: 1px solid var(--border-color);
  box-shadow: -12px 0 28px var(--veil-color);
}
</style>
