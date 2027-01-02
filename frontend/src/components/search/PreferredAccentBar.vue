<template>
  <view
    class="preferred-accent-bar"
    role="group"
    aria-label="首选家乡口音"
  >
    <BaseButton
      size="extra-small"
      variant="ghost"
      icon="sound"
      :loading="pendingOpen && dialectsLoading"
      :text="buttonText"
      :aria-label="buttonAriaLabel"
      @click="openPicker"
    />
    <text class="preferred-accent-bar__hint">
      {{ hintText }}
    </text>
    <BaseButton
      v-if="canClearOverride"
      size="extra-small"
      variant="text"
      :text="clearText"
      :aria-label="clearAriaLabel"
      @click="clearAccent"
    />
    <DialectSelector
      v-model:visible="pickerVisible"
      :value="accent ? accent.id : ''"
      :dialects="accentDialects"
      :default-dialect="primaryDialect"
      :allow-profile-fallback="false"
      :owner-scope="resolvedOwnerScope"
      title="选择首选家乡口音"
      @change="onAccentChange"
    />
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import DialectSelector from '@/components/DialectSelector.vue';
import { notify } from '@/services/feedback';
import { taxonomyFor } from '@/utils/puxianTaxonomy';
import { productProfile } from '@/services/productProfile';
import { readAppSession } from '@/services/session';
import {
  canonicalDialectCode,
  naturalDialectName,
  readingLocation,
} from '@/utils/dialectTree';
import {
  clearReadingAccent,
  primaryAccent,
  setReadingAccent,
} from '@/utils/readingPreference';

function stationAllows(dialect) {
  const station = canonicalDialectCode(productProfile.default_dialect);
  const code = canonicalDialectCode(dialect?.qualified_code);
  if (!station || station === 'all') return true;
  if (!code) return false;
  return code === station || code.startsWith(`${station}.`);
}

function safeNotify(options) {
  try {
    notify(options);
  } catch {
    // Ignore missing native toast bindings in isolated unit tests.
  }
}

export default {
  name: 'PreferredAccentBar',
  components: {
    BaseButton,
    DialectSelector,
  },
  props: {
    dialects: { type: Array, default: () => [] },
    dialectsLoading: { type: Boolean, default: false },
    ownerScope: { type: [Number, String], default: '' },
  },
  emits: ['change', 'request-dialects'],
  data() {
    return {
      pickerVisible: false,
      pendingOpen: false,
      loadingResolvers: [],
      unmounted: false,
    };
  },
  computed: {
    resolvedOwnerScope() {
      return this.ownerScope || readAppSession().id || 'guest';
    },
    primaryDialect() {
      const accountDialect = readAppSession().user?.primary_dialect || null;
      return accountDialect && stationAllows(accountDialect) ? accountDialect : null;
    },
    accent: primaryAccent,
    accentLabel() {
      if (!this.accent) return '';
      const zone = taxonomyFor(this.accent);
      const code = this.accent.qualified_code;
      if (zone?.level === 'micro' && code === zone.qualified_code) {
        return `${zone.sub_2char} · ${zone.micro_2char}微片`;
      }
      if (zone?.level === 'micro' && code?.startsWith(`${zone.qualified_code}.`)) {
        return `${zone.micro_2char}微片 · ${this.accent.name}`;
      }
      return readingLocation(this.accent) || naturalDialectName(this.accent.name) || '';
    },
    accentDialects() {
      return (this.dialects || []).filter((dialect) => {
        const id = Number(dialect?.id);
        const code = canonicalDialectCode(dialect?.qualified_code);
        const name = typeof dialect?.name === 'string' ? dialect.name.trim() : '';
        return Number.isSafeInteger(id) && id > 0 && Boolean(code) && Boolean(name)
          && stationAllows(dialect);
      });
    },
    buttonText() {
      return this.accentLabel ? `首选口音 · ${this.accentLabel}` : '选我的家乡口音';
    },
    hintText() {
      return this.accentLabel ? '缺音自动回退' : '优先展示对应读音';
    },
    buttonAriaLabel() {
      return this.accentLabel
        ? `首选口音：${this.accentLabel}，点击切换；缺音自动回退，不缩小查词结果`
        : '选我的家乡口音，优先展示对应读音，缺音自动回退';
    },
    canClearOverride() {
      return Boolean(this.accent && String(this.accent.id) !== String(this.primaryDialect?.id));
    },
    clearText() {
      return this.primaryDialect ? '恢复默认' : '不设首选';
    },
    clearAriaLabel() {
      return this.primaryDialect ? '恢复账号默认家乡口音' : '不设首选家乡口音';
    },
  },
  watch: {
    dialectsLoading(loading) {
      if (!loading) this.flushLoadingResolvers();
    },
  },
  beforeUnmount() {
    this.unmounted = true;
    this.pendingOpen = false;
    this.flushLoadingResolvers();
  },
  methods: {
    flushLoadingResolvers() {
      const resolvers = this.loadingResolvers.splice(0);
      resolvers.forEach((resolve) => resolve());
    },
    async openPicker() {
      if (this.pendingOpen) return;
      if (this.accentDialects.length) {
        this.pickerVisible = true;
        return;
      }
      if (this.dialects.length) {
        safeNotify({ title: '暂无可选口音，请稍后再试' });
        return;
      }
      this.pendingOpen = true;
      if (!this.dialectsLoading) {
        this.$emit('request-dialects');
      }
      await this.$nextTick();
      await Promise.resolve();
      await this.$nextTick();
      if (this.dialectsLoading && !this.unmounted) {
        await new Promise((resolve) => {
          this.loadingResolvers.push(resolve);
        });
        await this.$nextTick();
      }
      if (this.unmounted || !this.pendingOpen) return;
      this.pendingOpen = false;
      if (this.accentDialects.length) {
        this.pickerVisible = true;
        return;
      }
      safeNotify({ title: '暂无可选口音，请稍后再试' });
    },
    onAccentChange(context = {}) {
      const dialect = context.dialect
        || this.accentDialects.find((row) => String(row.id) === String(context.value));
      if (!dialect) return;
      const saved = setReadingAccent(dialect);
      if (!saved) {
        safeNotify({ title: '还没有取得当前身份，请稍后再试' });
        return;
      }
      this.$emit('change', saved);
    },
    clearAccent() {
      clearReadingAccent();
      this.$emit('change', primaryAccent());
    },
  },
};
</script>

<style scoped>
.preferred-accent-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-1);
  min-width: 0;
  max-width: 100%;
}

.preferred-accent-bar__hint {
  min-width: 0;
  color: var(--muted-color);
  font-size: var(--font-size-xs);
  line-height: 1.4;
  overflow-wrap: anywhere;
}

.preferred-accent-bar :deep(.base-button) {
  min-height: 32px;
}
</style>
