import { readAppSession } from '@/services/session';
import { syncContentShareMenu } from '@/services/contentShare';

function account() {
  return String(readAppSession().id || '');
}

export default {
  data() {
    return { mailOwner: '', mailVersion: 0, mailVisible: false };
  },
  computed: {
    mailAccount() { return String(readAppSession().id || ''); },
  },
  watch: {
    mailAccount: {
      flush: 'sync',
      handler() {
        if (this.mailVisible) this.syncMailOwner();
      },
    },
  },
  methods: {
    showMailbox() {
      this.mailVisible = true;
      syncContentShareMenu(this, false);
      this.syncMailOwner(true);
    },
    hideMailbox() {
      this.mailVisible = false;
      this.mailVersion += 1;
      this.mailOwner = '';
      this.clearMail();
    },
    syncMailOwner(force = false) {
      const owner = account();
      if (!force && owner === this.mailOwner) return;
      this.mailVersion += 1;
      this.mailOwner = owner;
      this.clearMail();
      if (owner) this.loadMail();
    },
    currentMailRequest(version = this.mailVersion) {
      return this.mailVisible && Boolean(this.mailOwner)
        && this.mailOwner === account() && version === this.mailVersion;
    },
  },
};
