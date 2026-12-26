<template>
  <canvas
    ref="drawing"
    type="2d"
    :hidpi="false"
    class="topology-canvas"
    aria-hidden="true"
  />
</template>

<script>
// Only the background is rasterized. Labels, hit targets and keyboard focus
// remain in the ordinary accessible layer above this canvas.
export default {
  props: {
    nodes: { type: Array, required: true },
    radial: Boolean,
    star: Boolean,
  },
  watch: {
    nodes() { this.draw(); },
    radial() { this.draw(); },
  },
  mounted() {
    // #ifdef H5
    const element = this.$refs.drawing?.$el || this.$refs.drawing;
    this.canvas = element?.querySelector('canvas') || element;
    if (!this.canvas) return;
    if (typeof ResizeObserver !== 'undefined') {
      this.observer = new ResizeObserver(() => this.draw());
      this.observer.observe(this.canvas);
    }
    this.draw();
    // #endif
    // #ifdef MP-WEIXIN || MP-XHS
    if (typeof uni !== 'undefined' && typeof uni.createSelectorQuery === 'function') {
      uni.createSelectorQuery().in(this).select('.topology-canvas')
        .fields({ node: true })
        .exec(([result]) => {
          this.canvas = result?.node;
          this.draw();
        });
    }
    // #endif
  },
  beforeUnmount() { this.observer?.disconnect(); },
  methods: {
    draw() {
      // #ifdef H5
      if (!this.canvas?.clientWidth || !this.canvas.clientHeight) return;
      // #endif
      const context = this.canvas?.getContext?.('2d');
      if (!context) return;
      const size = 800;
      // #ifdef H5
      this.canvas.width = this.canvas.clientWidth;
      this.canvas.height = this.canvas.clientHeight;
      context.setTransform(this.canvas.width / size, 0, 0, this.canvas.height / size, 0, 0);
      // #endif
      // #ifdef MP-WEIXIN || MP-XHS
      this.canvas.width = size;
      this.canvas.height = size;
      // #endif
      context.strokeStyle = 'rgba(162, 134, 92, 0.32)';
      context.lineWidth = 2;
      context.beginPath();
      if (this.radial) {
        if (!this.star) {
          const rings = new Set(this.nodes.map(({ ring }) => ring));
          rings.forEach((radius) => {
            context.moveTo((0.5 + radius) * size, size / 2);
            context.arc(size / 2, size / 2, radius * size, 0, 2 * Math.PI);
          });
        }
        this.nodes.forEach(({ x, y }) => {
          context.moveTo(size / 2, size / 2);
          context.lineTo(x * size, y * size);
        });
      } else {
        // Use the supplied projection. A graticule, never a guessed boundary.
        for (let i = 0; i <= size; i += size / 10) {
          context.moveTo(i, 0);
          context.lineTo(i, size);
          context.moveTo(0, i);
          context.lineTo(size, i);
        }
        this.nodes.forEach(({ x, y }) => {
          context.moveTo(x * size + 12, y * size);
          context.arc(x * size, y * size, 12, 0, 2 * Math.PI);
        });
      }
      context.stroke();
    },
  },
};
</script>

<style scoped>
.topology-canvas {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
}
</style>
