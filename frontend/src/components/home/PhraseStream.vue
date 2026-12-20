<template>
  <view
    v-if="enabled"
    class="stream"
  >
    <view
      v-if="!limit"
      class="stream__search"
    >
      <BaseForm :data="filter">
        <BaseField
          v-model="filter.q"
          name="q"
          :maxlength="100"
          aria-role="searchbox"
          aria-label="搜短语、释义或拼音"
          placeholder="短语、释义或拼音"
          confirm-type="search"
          clearable
          @confirm="load()"
        />
      </BaseForm>
      <BaseButton
        icon="search"
        title="查询"
        aria-label="查询"
        size="small"
        :loading="busy"
        @click="load()"
      />
    </view>
    <view
      v-for="row in phrases"
      :key="row.id"
      class="station-panel"
    >
      <text
        v-if="row.daily"
        class="stream__daily"
      >
        每日一句
      </text>
      <text class="station-title">
        {{ row.character }}
      </text>
      <InlinePhonetic
        v-if="row.pinyin || row.ipa || row.plan_romanization"
        ref="readings"
        :romanization="row.plan_romanization || row.pinyin"
        :ipa="row.ipa"
        :tts-payload="row.preview"
      />
      <text v-if="row.mandarin">
        {{ row.mandarin }}
      </text>
      <text
        v-if="row.english"
        class="station-note"
      >
        {{ row.english }}
      </text>
    </view>
    <BaseLoading
      v-if="busy && !items.length"
      text="正在读取…"
    />
    <EmptyState
      v-else-if="error"
      title="暂时无法读取"
      action-text="重试"
      @action="load(more)"
    />
    <EmptyState
      v-else-if="empty && !limit"
      title="暂时没有匹配的内容"
    />
    <BaseButton
      v-else-if="more"
      text="加载更多"
      :loading="busy"
      variant="ghost"
      @click="load(true)"
    />
  </view>
  <EmptyState
    v-else-if="!limit && (features.ready || features.failed)"
    title="日常短语暂不可用"
  />
</template>

<script>
import { computed } from 'vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseForm from '@/components/BaseForm.vue';
import BaseField from '@/components/BaseField.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import { useDialectCapabilities } from '@/services/dialectCapabilities';
import InlinePhonetic from '@/components/lexicon/InlinePhonetic.vue';
import { CITY_DIALECT, CITY_SPEECH_LIMIT } from '@/services/citySpeech';
import publicStream from './publicStream';

export default {
  components: {
    BaseButton, BaseForm, BaseField, BaseLoading, EmptyState, InlinePhonetic,
  },
  props: { limit: { type: Number, default: 0 }, showToday: { type: Boolean, default: true } },
  setup(props) {
    const features = useDialectCapabilities();
    const enabled = computed(() => features.hasHeritage);
    const stream = publicStream('expressions', props, enabled);
    const phrases = computed(() => {
      const daily = stream.today.value;
      const items = stream.items.value;
      const rows = daily && !stream.filter.q.trim() && items.length
        ? [{ ...daily, daily: true }, ...items.filter((row) => row.id !== daily.id)] : items;
      return rows.map((row) => ({
        ...row,
        preview: features.hasCityTts && row.character?.length <= CITY_SPEECH_LIMIT
          ? { dialect: CITY_DIALECT, text: row.character, style: 'connected' } : null,
      }));
    });
    return {
      features, enabled, phrases, ...stream,
    };
  },
  methods: {
    stopPlayback() {
      const { readings } = this.$refs;
      const players = Array.isArray(readings) ? readings : [readings];
      players.forEach((player) => player?.stopPlayback?.());
    },
  },
};
</script>
<style scoped>
@import './stream.css';
.stream__daily { color: var(--accent-color); font-size: var(--font-size-sm); font-weight: 650; }
</style>
