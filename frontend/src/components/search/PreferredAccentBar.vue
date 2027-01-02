<template>
  <view
    class="preferred-accent-bar"
    role="group"
    aria-label="读音偏好"
  >
    <text class="preferred-accent-bar__label">
      首选口音 · {{ accentLabel || '未设置' }}
    </text>
    <BaseButton
      size="extra-small"
      variant="ghost"
      :loading="pendingOpen && dialectsLoading"
      text="设置"
      :aria-label="'设置首选口音，当前' + (accentLabel || '未设置')"
      @click="openPicker"
    />
    <DialectSelector
      v-model:visible="pickerVisible"
      :value="accent ? accent.id : ''"
      :dialects="accentDialects"
      :default-dialect="primaryDialect"
      :allow-profile-fallback="false"
      :owner-scope="resolvedOwnerScope"
      title="设置首选口音"
      purpose="accent"
      :current-label="accentLabel || '未设置'"
      :reset-label="canClearOverride ? clearText : ''"
      @reset="clearAccent"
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
import { captureSessionCheck, readAppSession } from '@/services/session';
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
  emits: ['change', 'request-dialects', 'picker-change'],
  data() {
    return {
      pickerVisible: false,
      sessionCurrent: null,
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
    canClearOverride() {
      return Boolean(this.accent && String(this.accent.id) !== String(this.primaryDialect?.id));
    },
    clearText() {
      return this.primaryDialect ? '恢复账号默认口音' : '不设首选';
    },
  },
  watch: {
    pickerVisible(visible) { this.$emit('picker-change', visible); },
    resolvedOwnerScope() {
      this.pickerVisible = false;
      this.pendingOpen = false;
      this.sessionCurrent = null;
      this.flushLoadingResolvers();
    },
    dialectsLoading(loading) {
      if (!loading) this.flushLoadingResolvers();
    },
  },
  beforeUnmount() {
    if (this.pickerVisible) this.$emit('picker-change', false);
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
      const current = captureSessionCheck();
      this.sessionCurrent = current;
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
      if (this.unmounted || !this.pendingOpen || this.sessionCurrent !== current) return;
      this.pendingOpen = false;
      if (!current()) return;
      if (this.accentDialects.length) {
        this.pickerVisible = true;
        return;
      }
      safeNotify({ title: '暂无可选口音，请稍后再试' });
    },
    onAccentChange(context = {}) {
      if (!this.pickerVisible || !this.sessionCurrent?.()) return;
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
      if (!this.pickerVisible || !this.sessionCurrent?.()) return;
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

.preferred-accent-bar__label {
  min-width: 0;
  color: var(--muted-color);
  font-size: var(--font-size-sm);
  line-height: 1.4;
  overflow-wrap: anywhere;
}

.preferred-accent-bar :deep(.base-button) {
  min-height: 32px;
}
</style>
