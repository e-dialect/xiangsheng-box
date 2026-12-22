<template>
  <view
    class="usage-signal"
    :class="{ 'usage-signal--feed': surface === 'listen' }"
    @click.stop
    @keydown.stop
  >
    <view
      v-if="target && (!row.loaded || row.available)"
      class="usage-signal__toggle"
      role="button"
      tabindex="0"
      :aria-pressed="String(!!row.mine)"
      :aria-busy="String(preparing || row.busy)"
      :aria-label="row.mine ? label + '，再次点按撤销' : label"
      :title="row.mine ? '再次点按撤销' : label"
      @click.stop="submit()"
      @keydown.enter.space.stop.prevent="submit()"
    >
      <text aria-hidden="true">
        {{ row.mine ? '✓' : '👋' }}
      </text>
      <text>{{ compactLabel }}</text>
    </view>
    <slot />
    <view
      v-if="expand && row.mine?.kind === 'same_word_and_sound'"
      class="usage-signal__choices"
    >
      <BaseButton
        size="small"
        variant="light"
        text="读音略不同？"
        :disabled="row.busy"
        @click="submit('same_word_diff_sound')"
      />
      <BaseButton
        size="small"
        variant="light"
        text="我们换个词？"
        :disabled="row.busy"
        @click="submit('different_word')"
      />
    </view>
    <view
      v-else-if="row.mine?.kind === 'same_word_diff_sound' && canRecord"
      class="usage-signal__record"
      role="link"
      tabindex="0"
      @click.stop="record"
      @keydown.enter.space.stop.prevent="record"
    >
      已记下异读线索 · 方便时录 3 秒真声 ›
    </view>
    <text
      v-else-if="resumed && row.available && !row.mine"
      class="usage-signal__hint"
      aria-live="polite"
    >
      已登录，请点按「我也这么说」确认
    </text>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import { requireAuth, takeResumedEditor } from '@/services/authGuard';
import { isCapabilityEnabled, CAPABILITIES, ensureCapability } from '@/services/capabilities';
import { notify } from '@/services/feedback';
import { goRecord } from '@/services/navigation';
import { readAppSession } from '@/services/session';
import { changeUserInfo } from '@/services/user';
import {
  currentSignal, observeSignal, readSignal, releaseSignal, signalOwner, writeSignal,
} from '@/services/usageSignals';

export default {
  name: 'UsageSignalAction',
  components: { BaseButton },
  inject: { pickUsageDialect: { default: null } },
  props: {
    target: { type: Object, default: null },
    surface: { type: String, required: true },
  },
  data: () => ({
    row: {}, preparing: false, expand: false, resumed: false,
  }),
  computed: {
    identity() {
      return this.target && [this.target.entryId, this.target.recordingId, signalOwner()].join(':');
    },
    canRecord() { return isCapabilityEnabled(CAPABILITIES.RECORDING); },
    compactLabel() {
      if (this.surface !== 'listen' || this.row.mine || !this.row.count) return this.label;
      return `我也这么说 (${this.row.count})`;
    },
    label() {
      const { mine, primary, count } = this.row;
      let text = '我也这么说';
      if (mine?.kind === 'different_word') text = '我用别的词';
      else if (mine?.kind === 'same_word_diff_sound') text = '我的读音略不同';
      else if (mine && Number(primary?.id) === mine.dialectId && primary?.name) {
        text = `我在${primary.name}也这么说`;
      }
      return count ? `${text} · ${count} 人认可这段录音` : text;
    },
  },
  watch: {
    identity: { immediate: true, handler: 'bind' },
  },
  beforeUnmount() { this.unbind(); },
  methods: {
    unbind() {
      clearTimeout(this.timer);
      if (this.handle) {
        releaseSignal(this.handle);
        this.handle = null;
      }
      this.expand = false;
      this.resumed = false;
    },
    bind() {
      this.unbind();
      this.handle = this.target && observeSignal(this.target);
      this.row = this.handle?.state || {};
      if (this.target && this.surface === 'recording' && readAppSession().id) {
        this.resumed = Boolean(takeResumedEditor('attest_usage', this.target));
      }
    },
    owns(handle) { return this.handle === handle && currentSignal(handle); },
    async choosePrimary(handle) {
      const { id } = readAppSession();
      const dialect = await this.pickUsageDialect?.();
      if (!dialect?.id || !this.owns(handle)) return null;
      const result = await changeUserInfo(id, { primary_dialect_id: dialect.id });
      // Saving the profile can rotate the session and replace the shared row.
      await this.$nextTick();
      if (!this.handle || this.handle.key !== handle.key || readAppSession().id !== id
          || String(result.user?.id) !== String(id)
          || Number(result.user?.primary_dialect?.id) !== Number(dialect.id)) return null;
      if (!currentSignal(this.handle)) this.bind();
      const saved = this.handle;
      await readSignal(saved);
      if (!this.owns(saved) || saved.state.mine) return null;
      if (Number(saved.state.primary?.id) !== Number(dialect.id)) {
        throw new Error('主方言尚未更新，请稍后重试');
      }
      return saved;
    },
    async submit(variation) {
      if (!this.target || this.preparing || this.row.busy
          || !requireAuth('attest_usage', { page: this.surface, ...this.target })
          || !ensureCapability(CAPABILITIES.USAGE_ATTESTATION, this.surface)) return;
      if (!currentSignal(this.handle)) {
        this.bind();
        return;
      }
      let { handle } = this;
      const previous = this.row.mine;
      this.preparing = true;
      try {
        await readSignal(handle);
        if (!this.owns(handle) || previous !== this.row.mine) return;
        if (!this.row.loaded) throw new Error('暂时无法读取反馈状态，请重试');
        if (!this.row.available) return;
        if (variation && previous?.kind !== 'same_word_and_sound') return;
        const kind = variation || (previous ? 'withdraw' : 'same_word_and_sound');
        if (kind !== 'withdraw' && !this.row.primary) {
          handle = await this.choosePrimary(handle);
          if (!handle) return;
        }
        if (!await writeSignal(handle, kind, this.surface) || !this.owns(handle)) return;
        this.resumed = false;
        this.expand = kind === 'same_word_and_sound';
        clearTimeout(this.timer);
        if (this.expand) this.timer = setTimeout(() => { this.expand = false; }, 4000);
      } catch (error) {
        if (this.owns(handle)) notify({ title: error?.message || '未能确认，请稍后再试' });
      } finally {
        this.preparing = false;
      }
    },
    record() {
      if (!currentSignal(this.handle) || !this.row.mine || this.row.busy) return;
      const { entryId } = this.target;
      const { dialectId } = this.row.mine;
      if (requireAuth('record_recording', { page: this.surface, entryId, dialectId })) {
        goRecord({ entry_id: entryId, dialect_id: dialectId });
      }
    },
  },
};
</script>

<style scoped>
.usage-signal {
  --signal-color: var(--accent-color);
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 4px 10px;
  width: 100%;
  min-width: 0;
  overflow-wrap: anywhere;
}
.usage-signal--feed { --signal-color: var(--immersive-accent-color); }
.usage-signal__toggle, .usage-signal__record {
  display: flex;
  align-items: center;
  gap: 4px;
  min-height: 44px;
  cursor: pointer;
  color: var(--signal-color);
  font-size: var(--font-size-sm);
  font-weight: 600;
}
.usage-signal__toggle[aria-pressed=true] {
  font-weight: 700;
  text-decoration: underline;
  text-underline-offset: 4px;
}
.usage-signal__toggle[aria-busy=true] { cursor: progress; }
.usage-signal__toggle:focus-visible, .usage-signal__record:focus-visible {
  outline: 2px solid var(--signal-color);
}
.usage-signal__choices, .usage-signal__record, .usage-signal__hint {
  flex: 1 0 100%;
  font-size: var(--font-size-xs);
  line-height: 1.6;
}
.usage-signal__choices {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
}
</style>
