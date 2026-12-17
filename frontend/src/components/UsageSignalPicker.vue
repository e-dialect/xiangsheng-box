<template>
  <DialectSelector
    v-if="visible"
    :visible="visible"
    :dialects="dialects"
    :owner-scope="owner"
    :default-dialect="{}"
    title="选一下你的主方言"
    @change="choose"
    @close="settle(null)"
  />
  <FeedbackHost v-else-if="confirming" />
</template>

<script>
import DialectSelector from '@/components/DialectSelector.vue';
import FeedbackHost from '@/components/FeedbackHost.vue';
import { listAllDialects } from '@/services/guantou';
import { membershipSession } from '@/services/circleMembership';
import { readAppSession } from '@/services/session';
import { cancelConfirmation, confirm, notify } from '@/services/feedback';

// Keep the full-screen sheet outside the clipped, backdrop-filtered cards.
export function provideUsagePicker() {
  return { pickUsageDialect: () => this.$refs.usagePicker?.pick() };
}

export default {
  name: 'UsageSignalPicker',
  components: { DialectSelector, FeedbackHost },
  data: () => ({
    visible: false, confirming: false, dialects: [], owner: '',
  }),
  computed: {
    viewer() { return String(readAppSession().id || ''); },
  },
  watch: {
    viewer() { this.cancel(); },
  },
  beforeUnmount() { this.cancel(); },
  methods: {
    async pick() {
      if (this.selecting || !this.viewer) return null;
      this.owner = this.viewer;
      const account = membershipSession();
      this.selecting = account;
      try {
        const options = await listAllDialects();
        if (this.selecting !== account || account !== membershipSession()) return null;
        if (!options.length) throw new Error();
        this.dialects = options;
        this.visible = true;
        const dialect = await new Promise((resolve) => { this.resolvePick = resolve; });
        if (!dialect || this.selecting !== account || account !== membershipSession()) return null;
        // The immersive home feed has no page-level feedback host. Keep this
        // dialog cancellable without registering hosts in retained, inactive tabs.
        this.confirming = true;
        await this.$nextTick();
        if (this.selecting !== account || account !== membershipSession()) return null;
        const agreed = await confirm({
          title: '设为我的主方言？',
          content: `将“${dialect.name}”保存为我的主方言，并对这段录音确认「我也这么说」。`,
          confirmText: '保存并确认',
          owner: this,
        });
        return agreed && this.selecting === account && account === membershipSession()
          ? dialect : null;
      } catch {
        if (this.selecting === account && account === membershipSession()) {
          notify({ title: '暂时无法读取方言列表，请重试' });
        }
        return null;
      } finally {
        if (this.selecting === account) this.cancel();
      }
    },
    choose({ value }) {
      const option = this.dialects.find((row) => String(row.id) === String(value));
      this.settle(this.selecting === membershipSession() ? option : null);
    },
    cancel() {
      if (this.confirming) cancelConfirmation(this);
      this.confirming = false;
      this.selecting = null;
      this.settle(null);
    },
    settle(dialect) {
      this.visible = false;
      this.resolvePick?.(dialect);
      this.resolvePick = null;
    },
  },
};
</script>
