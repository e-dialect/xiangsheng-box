<template>
  <text :class="['dialect-label', `dialect-label--${mode}`]">
    {{ text }}
    <text
      v-if="detail?.academic"
      class="dialect-label__academic"
    >
      学术分片 · {{ detail.academic }}
    </text>
  </text>
</template>

<script>
import { dialectBreadcrumb, dialectCardLabel } from '@/utils/dialectTree';
import { dialectDisplayDetail } from '@/utils/dialectDisplay';

export default {
  name: 'DialectLabel',
  props: {
    dialect: { type: Object, default: () => ({}) },
    dialects: { type: Array, default: () => [] },
    mode: {
      type: String,
      default: 'card',
      validator: (value) => ['card', 'detail'].includes(value),
    },
  },
  computed: {
    detail() { return this.mode === 'detail' && dialectDisplayDetail(this.dialect); },
    text() {
      if (this.detail) return this.detail.name;
      return this.mode === 'detail'
        ? dialectBreadcrumb(this.dialect, this.dialects)
        : dialectCardLabel(this.dialect, this.dialects);
    },
  },
};
</script>

<style scoped>
.dialect-label {
  overflow-wrap: anywhere;
}

.dialect-label--detail {
  line-height: 1.6;
}
.dialect-label__academic {
  display: block;
  color: var(--text-secondary-color);
  font-size: var(--font-size-xs);
}
</style>
