<template>
  <BaseButton
    v-if="allowedPath()"
    size="small"
    variant="text"
    icon="setting"
    text="后台深度处理 ↗"
    :title="kind === 'entry' ? '在新窗口处理此词条' : '在新窗口处理此录音'"
    @click="openAdmin"
  />
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import { BASE_URL } from '@/const/urls';
import { membershipSession } from '@/services/circleMembership';
import { readAppSession } from '@/services/session';

// Bind the server's link to the login that made the detail request. Do not
// pass a bearer token to the view or infer access from a cached profile.
export function detailAdminViewer() {
  const { id } = readAppSession();
  return id ? { id, session: membershipSession() } : null;
}

// A direct H5 landing can fetch the detail before the startup login refresh.
// Discard that reply and request the current permissions with the new session.
export const watchDetailLogin = {
  created() {
    this.$watch(detailAdminViewer, (next, previous) => {
      if (!this.routeActive || !this.routeParams || !previous || !next
        || String(previous.id) !== String(next.id) || previous.session === next.session) return;
      this.load();
    });
  },
};

export default {
  name: 'DetailAdminLink',
  components: { BaseButton },
  props: {
    kind: { type: String, required: true },
    item: { type: Object, required: true },
    route: { type: Object, default: null },
    viewer: { type: Object, required: true },
  },
  methods: {
    allowedPath() {
      const {
        kind, item, route, viewer,
      } = this;
      const { id, admin_url: path } = item;
      if (!route || route.share_kind || route.box_share || !Number.isSafeInteger(id) || id < 1
        || (route.id !== id && route.id !== String(id))
        || (kind !== 'entry' && kind !== 'recording')
        || (path !== `/admin/guantou/${kind}/${id}/change/`
          && path !== `/admin/guantou/usagesignalgroup/?${kind}_id=${id}`)) return '';
      const current = detailAdminViewer();
      return current && current.id === viewer.id && current.session === viewer.session ? path : '';
    },
    openAdmin() {
      const path = this.allowedPath();
      if (path) window.open(BASE_URL.replace(/\/$/u, '') + path, '_blank', 'noopener,noreferrer');
    },
  },
};
</script>
