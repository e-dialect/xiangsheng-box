<template>
  <text
    v-if="label"
    class="box-publication"
  >
    {{ label }}
  </text>
</template>

<script>
export default {
  props: { label: { type: String, required: true } },
};
</script>

<style scoped>
.box-publication {
  flex: none;
  justify-self: start;
  color: var(--accent-color);
  background: var(--accent-subtle-color);
  border: 1px solid var(--border-color);
  padding: 0 var(--space-1);
  border-radius: var(--radius-sm);
  font-size: var(--font-size-xs);
  line-height: 1.55;
  white-space: nowrap;
}
</style>
