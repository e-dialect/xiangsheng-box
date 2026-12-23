<template>
  <text
    v-if="label"
    class="writing-hint"
    :title="label"
  >
    {{ label }}
  </text>
</template>

<script>
import { writingHint } from '@/utils/orthography';

export default {
  props: {
    entry: { type: Object, default: null },
    regional: Boolean,
  },
  computed: {
    label() { return writingHint(this.entry, this.regional); },
  },
};
</script>

<style scoped>
.writing-hint {
  display: inline-block;
  min-width: 0;
  max-width: 100%;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
  vertical-align: middle;
  color: var(--text-secondary-color);
  font: 400 var(--font-size-sm)/1.5 'Box Rare Han', sans-serif;
}
</style>
