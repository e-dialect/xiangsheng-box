// A page owns its route and visibility. The content can move between a
// standalone page and a pane without pretending to be a Uni page instance.
export const detailRoute = {
  data: () => ({ detailParams: null, detailActive: false }),
  onLoad(options) { this.detailParams = options || {}; },
  onShow() { this.detailActive = true; },
  onHide() { this.detailActive = false; },
  onReachBottom() { this.$refs.detailBody?.onReachBottom?.(); },
};

export const detailBody = {
  props: {
    routeParams: { type: Object, default: null },
    routeActive: { type: Boolean, default: true },
  },
  created() {
    if (!this.routeParams) return;
    this.loadDetail(this.routeParams);
    if (this.routeActive) this.showDetail();
  },
  watch: {
    routeActive(active) {
      if (!this.routeParams) return;
      if (active) this.showDetail();
      else this.hideDetail();
    },
  },
  beforeUnmount() {
    if (!this.routeParams) return;
    if (this.routeActive) this.hideDetail();
    this.disposeDetail();
  },
};

// Only public, resolved content gets a native share card. Never rebuild a
// link from the incoming query when the object is still loading or private.
export const detailShare = {
  // #ifdef MP-WEIXIN || MP-QQ || MP-XHS
  onShareAppMessage() { return this.$refs.detailBody?.shareAppMessage?.(); },
  // #endif
  // #ifdef MP-WEIXIN
  onShareTimeline() { return this.$refs.detailBody?.shareTimeline?.(); },
  // #endif
};
