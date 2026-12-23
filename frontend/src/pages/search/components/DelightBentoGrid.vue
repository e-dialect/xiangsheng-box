<template>
  <view
    class="shortcuts"
    role="group"
    aria-label="查词工具"
  >
    <view
      v-if="kinship"
      class="shortcut"
    >
      <BaseButton
        block
        variant="text"
        icon="calculator"
        text="亲属称谓计算器"
        @click="openKinship"
      />
    </view>
    <view class="shortcut">
      <BaseButton
        block
        variant="text"
        icon="chat-double"
        text="各地说法"
        @click="openPage(routes.concepts, { q: keyword.trim() })"
      />
    </view>
    <view class="shortcut shortcut--atlas">
      <BaseButton
        block
        variant="text"
        icon="location"
        aria-label="各地读音 &amp; 有声地图"
        @click="openPage(routes.dialectAtlas)"
      >
        <view class="shortcut__atlas-label">
          <text>各地读音 &amp; 有声地图</text>
        </view>
      </BaseButton>
    </view>
    <view class="shortcut">
      <BaseButton
        block
        variant="text"
        icon="folder-open"
        text="主题集盒"
        @click="goCollections({ shelf: 'official', dialect })"
      />
    </view>
    <view
      v-if="voice"
      class="shortcut"
    >
      <BaseButton
        block
        variant="text"
        icon="earphone"
        text="听音找字"
        @click="openPage(routes.voiceLookup, { dialect })"
      />
    </view>
    <view
      v-if="canTest"
      class="shortcut"
    >
      <BaseButton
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

.shortcut--atlas { grid-column: 2; grid-row: 1; }
.shortcut__atlas-label { white-space: normal; line-height: 1.4; }

.shortcut {
  display: flex;
  flex-direction: column;
  justify-content: center;
  align-items: stretch;
  min-width: 0;
  background: var(--surface-color);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
}

.shortcut :deep(.base-button.base-button--text) {
  min-height: 44px;
  flex: 1 0 auto;
  width: 100%;
  margin: 0;
  font-size: var(--font-size-sm);
  font-weight: 600;
}

.shortcut :deep(.base-button + .base-button) {
  border-top: 1px solid var(--border-color);
  border-top-left-radius: 0;
  border-top-right-radius: 0;
}
</style>
