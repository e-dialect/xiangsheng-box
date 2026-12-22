// Both responsive navigation surfaces use the same touch and keyboard behavior.
import { jumpToShortcut, switchAxis } from '@/services/axisNavigation';

export default {
  data: () => ({ quickAxis: '' }),
  methods: {
    showShortcuts(axis) {
      this.quickAxis = axis;
    },
    finishShortcutHold(event) {
      // H5 synthesizes a click at the release point, now covered by TPopup's mask.
      if (this.quickAxis) event.preventDefault?.();
    },
    closeShortcuts() {
      const axis = this.quickAxis;
      this.quickAxis = '';
      // #ifdef H5
      this.$nextTick(() => this.$el?.querySelector?.(`[data-axis="${axis}"]`)?.focus());
      // #endif
    },
    pickShortcut(path) {
      const axis = this.quickAxis;
      this.closeShortcuts();
      jumpToShortcut(axis, path);
    },
    openAxis(axis) {
      // Some touch platforms dispatch tap on release after longpress.
      if (!this.quickAxis) switchAxis(axis);
    },
  },
};
