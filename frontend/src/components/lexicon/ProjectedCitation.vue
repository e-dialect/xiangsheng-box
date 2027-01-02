<template>
  <view
    v-if="selection?.inferred && selection.speech"
    class="projected-citation"
    @click.stop
  >
    <text class="projected-citation__title">
      {{ selection.dialect.name }} · 规则推导 {{ selection.spelling }}
    </text>
    <InlinePhonetic
      ref="preview"
      :label="selection.dialect.name + ' · 规则推导 ' + selection.spelling"
      :ipa="selection.ipa"
      :tts-payload="selection.speech"
      source-type="synthetic"
      show-play-label
      @availability="available = $event"
    />
    <text class="projected-citation__basis">
      {{ selection.basis }} · 近似试音，待本地听辨
    </text>
    <text
      v-if="available === false"
      role="status"
    >
      合成试听暂不可用
    </text>
    <text>
      原读 {{ selection.source.dialect.name }} {{ selection.source.variant.plan_romanization }}
    </text>
  </view>
</template>
<script>
import InlinePhonetic from './InlinePhonetic.vue';

export default {
  components: { InlinePhonetic },
  props: { selection: { type: Object, default: null } },
  data: () => ({ available: null }),
  methods: { stopPlayback() { this.$refs.preview?.stopPlayback(); } },
};
</script>
<style scoped>
.projected-citation {
  display: flex;
  gap: var(--space-2);
  align-items: center;
  flex-wrap: wrap;
  border-radius: var(--radius-md);
  background: var(--accent-subtle-color);
  padding: var(--space-3);
  font-size: var(--font-size-sm);
}
.projected-citation__title { font-weight: 650; font-size: var(--font-size-base); }
.projected-citation__basis { width: 100%; color: var(--text-secondary-color); }
</style>
