/* eslint-env browser */
import { pendingLoginProfileKey } from '@/services/login';
import { isH5Runtime } from '@/services/platform';
import { clearUserInfo } from '@/services/user';

export default {
  data() {
    return { profileKey: '', forwardingProfile: false };
  },
  methods: {
    onProfilePending(key) {
      this.profileKey = key;
      if (isH5Runtime()) {
        window.history.replaceState({ ...window.history.state, authProfileKey: key }, '');
      }
    },
    onProfileRetry(key) {
      this.forwardingProfile = this.profileKey === key;
    },
    claimProfileRetry(query) {
      const current = pendingLoginProfileKey();
      if (!current) return false;
      const key = query?.profile_retry || (isH5Runtime() && window.history.state?.authProfileKey);
      if (current !== key && !(key === '1' && current.startsWith('legacy:'))) return false;
      this.profileKey = current;
      return true;
    },
    cancelOwnedProfile() {
      if (this.forwardingProfile || !this.profileKey) return;
      if (this.profileKey === pendingLoginProfileKey()) clearUserInfo();
    },
  },
};
