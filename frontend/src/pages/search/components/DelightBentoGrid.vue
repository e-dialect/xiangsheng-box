<template>
  <view
    class="shortcuts"
    role="group"
    aria-label="查词工具"
  >
    <view
      v-if="kinship"
      class="shortcut shortcut--primary"
    >
      <view
        class="shortcut__ornament shortcut__ornament--seal"
        aria-hidden="true"
      />
      <BaseButton
        block
        variant="text"
        icon="calculator"
        text="亲属称谓计算器"
        @click="openKinship"
      />
    </view>
    <view class="shortcut shortcut--atlas">
      <view
        class="shortcut__ornament shortcut__ornament--corner"
        aria-hidden="true"
      />
      <BaseButton
        block
        variant="text"
        icon="chat-double"
        text="各地说法"
        @click="openPage(routes.concepts, { q: keyword.trim() })"
      />
      <BaseButton
        v-if="caps.hasAtlas"
        size="small"
        variant="text"
        icon="location"
        text="方言地图"
        @click="openPage(routes.dialectAtlas)"
      />
    </view>
    <view class="shortcut shortcut--shelf">
      <view
        class="shortcut__ornament shortcut__ornament--corner"
        aria-hidden="true"
      />
      <BaseButton
        block
        variant="text"
        icon="folder-open"
        text="主题集盒"
        @click="goCollections({ shelf: 'official', dialect })"
      />
    </view>
    <view
      v-if="voice || canTest"
      class="shortcut shortcut--tools"
    >
      <view
        class="shortcut__ornament shortcut__ornament--seal"
        aria-hidden="true"
      />
      <BaseButton
        v-if="voice"
        block
        variant="text"
        icon="earphone"
        text="听音找字"
        @click="openPage(routes.voiceLookup, { dialect })"
      />
      <BaseButton
        v-if="canTest"
        block
        variant="text"
        icon="education"
        text="方言自测"
        @click="openPage(routes.exams)"
      />
    </view>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import { stationActionEnabled } from '@/services/capabilities';
import {
  goCollectionDetail, goCollections, openPage, ROUTES,
} from '@/services/navigation';
import { enabledLocalTools } from '@/services/productProfile';

export default {
  components: { BaseButton },
  props: {
    keyword: { type: String, default: '' },
    dialect: { type: String, required: true },
    caps: { type: Object, required: true },
    kinshipTopic: { type: Object, default: null },
  },
  computed: {
    routes() { return ROUTES; },
    voice() { return this.caps.hasVoiceLookup || this.caps.hasVoiceModel; },
    canTest() { return this.caps.hasSelfTest && stationActionEnabled('self_test'); },
    kinship() {
      const official = this.dialect === 'all' && this.kinshipTopic?.presentation?.dialect;
      return enabledLocalTools(this.caps, { kinship: official }).some(({ id }) => id === 'kinship');
    },
  },
  methods: {
    openPage,
    goCollections,
    openKinship() {
      const topic = this.dialect === 'all' ? this.kinshipTopic : null;
      goCollectionDetail({
        topic_id: topic?.id,
        preset: 'kinship',
        mode: 'calculator',
        dialect: topic?.presentation?.dialect || this.dialect,
      });
    },
  },
};
</script>

<style scoped>
.shortcuts {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--space-2);
}

.shortcut {
  position: relative;
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: stretch;
  min-width: 0;
  overflow: hidden;
  background: var(--surface-color);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  box-shadow: var(--bento-card-shadow);
  transition: transform 0.16s ease, box-shadow 0.16s ease, border-color 0.16s ease;
}

.shortcut--primary {
  background: var(--bento-highlight-bg);
  border-color: var(--bento-highlight-border);
  box-shadow: inset 0 3px 0 var(--accent-color), var(--bento-card-shadow);
}

.shortcut--atlas {
  background: var(--bento-gilt-bg);
  border-color: var(--bento-gilt-border);
  box-shadow: inset 3px 0 0 var(--gilt-color), var(--bento-card-shadow);
}

.shortcut--shelf {
  background: var(--bento-highlight-bg);
  border-color: var(--bento-gilt-border);
  box-shadow: inset 0 3px 0 var(--gilt-color), var(--bento-card-shadow);
}

.shortcut--tools {
  background: var(--surface-color);
  border-color: var(--border-color);
  box-shadow: inset 3px 0 0 var(--accent-color), var(--bento-card-shadow);
}

.shortcut__ornament {
  position: absolute;
  pointer-events: none;
  z-index: 0;
}

.shortcut__ornament--seal {
  right: -12px;
  bottom: -12px;
  width: 44px;
  height: 44px;
  border-radius: 50%;
  border: 1px solid var(--bento-decor-color);
  box-shadow: inset 0 0 0 6px var(--accent-subtle-color);
  opacity: 0.7;
}

.shortcut__ornament--corner {
  top: 7px;
  right: 7px;
  width: 14px;
  height: 14px;
  border-top: 1.5px solid var(--bento-decor-color);
  border-right: 1.5px solid var(--bento-decor-color);
  border-top-right-radius: 4px;
}

.shortcut :deep(.base-button.base-button--text) {
  position: relative;
  z-index: 1;
  min-height: 44px;
  flex: 1 0 auto;
  width: 100%;
  margin: 0;
  font-size: var(--font-size-sm);
  font-weight: 600;
  --td-button-primary-text-color: var(--text-color);
  --td-button-small-icon-size: 20px;
  --td-button-medium-icon-size: 21px;
}

.shortcut :deep(.t-icon) {
  color: var(--accent-color);
}

.shortcut--atlas :deep(.t-icon),
.shortcut--shelf :deep(.t-icon) {
  color: var(--gilt-color);
}

.shortcut--primary :deep(.base-button.base-button--text) {
  --td-button-primary-text-color: var(--accent-color);
}

.shortcut :deep(.base-button + .base-button) {
  border-top: 1px solid var(--border-color);
  border-top-left-radius: 0;
  border-top-right-radius: 0;
}

@media (hover: hover) {
  .shortcut:hover {
    border-color: var(--accent-color);
    box-shadow: var(--bento-card-shadow-hover);
    transform: translateY(-1px);
  }
}

@media (prefers-reduced-motion: reduce) {
  .shortcut {
    transition: none;
  }
  .shortcut:hover {
    transform: none;
  }
}
</style>
