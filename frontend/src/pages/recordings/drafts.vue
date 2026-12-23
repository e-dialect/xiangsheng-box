<template>
  <PageShell
    title="录音草稿"
    refreshable
    :refreshing="loading"
    @refresh="refresh"
  >
    <view class="box-stack">
      <view
        v-if="guest"
        class="draft-notice"
      >
        <text class="box-heading">
          正在使用游客空间
        </text>
        <text>本次访问最多保留 24 小时。登录或结束访问后，这些草稿会被隔离，无法再打开，也不会并入账号。借出设备前请结束访问。</text>
        <BaseButton
          variant="ghost"
          text="结束本次游客访问"
          @click="endVisit"
        />
      </view>
      <text
        v-else
        class="draft-storage-note"
      >
        草稿仅保存在当前设备，退出账号后仍会保留。
      </text>
      <view
        v-if="legacyCount"
        class="draft-notice draft-notice--legacy"
      >
        <text class="box-heading">
          发现旧版草稿
        </text>
        <text>
          有 {{ legacyCount }} 条旧版录音草稿格式不同，暂未导入。清理旧版草稿不会影响当前的录音草稿。
        </text>
        <BaseButton
          variant="ghost"
          :loading="cleaningLegacy"
          text="清理旧版草稿"
          @click="clearLegacy"
        />
      </view>
      <view
        v-if="invalidAudioCount"
        class="draft-notice draft-notice--audio"
      >
        <text class="box-heading">
          有 {{ invalidAudioCount }} 条录音已失效
        </text>
        <text>文字字段仍保留，可以继续编辑并重新录音。</text>
        <BaseButton
          variant="ghost"
          :loading="cleaningAudio"
          text="清理失效音频"
          @click="clearInvalidAudio"
        />
      </view>
      <BaseLoading
        v-if="loading"
        text="正在检查草稿音频…"
      />
      <EmptyState
        v-else-if="loadFailed"
        title="暂时读不到草稿"
        action-text="重新读取草稿"
        role="alert"
        @action="refresh"
      />
      <EmptyState
        v-else-if="!items.length"
        title="还没有草稿"
        action-text="录一段乡音"
        @action="goRecord"
      />
      <view
        v-for="item in items"
        :key="item.id"
        class="box-panel draft-card"
        @click="goRecord({ draft_id: item.id })"
      >
        <text class="box-heading">
          {{ item.form.original_gloss || '未命名乡音' }}
        </text>
        <text>{{ item.audio?.available ? '已保存音频' : '音频不可用，文字仍保留，可继续补录' }}</text>
        <view
          class="box-actions"
          @click.stop
          @keydown.stop
        >
          <BaseButton
            text="继续录制"
            icon="microphone"
            @click="goRecord({ draft_id: item.id })"
          /><BaseButton
            variant="danger-ghost"
            text="删除"
            @click="remove(item.id)"
          />
        </view>
      </view>
      <view
        v-if="!loading && !loadFailed && (cleanup.sessions || cleanup.files || cleanup.blocked)"
        class="draft-notice"
      >
        <text class="box-heading">
          本机空间
        </text>
        <text v-if="cleanup.sessions || cleanup.files">
          已结束的游客访问有 {{ cleanup.drafts }} 条草稿，另有 {{ cleanup.files }} 份超过一天未关联草稿的录音。
        </text>
        <text v-if="cleanup.blocked">
          部分存储无法核实，已保留未识别的资料并暂停清理音频。
        </text>
        <BaseButton
          v-if="cleanup.sessions || cleanup.files"
          variant="danger-ghost"
          text="清理本机残留"
          :loading="cleaningStorage"
          @click="clearStorage"
        />
      </view>
    </view>
  </PageShell>
</template>
<script>
import planDraftCleanup from '@/services/draftMaintenance';
import PageShell from '@/components/PageShell.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import BaseButton from '@/components/BaseButton.vue';
import EmptyState from '@/components/EmptyState.vue';
import {
  clearInvalidRecordingDraftAudio,
  deleteRecordingDraft,
  discardLegacyRecordingDrafts,
  draftOwner,
  endGuestDraftSession,
  listLegacyRecordingDrafts,
  listRecordingDraftsWithAudioStatus,
  migrateLegacyRecordingDrafts,
} from '@/services/recordingDrafts';
import { goRecord } from '@/services/navigation';
import { confirm, notify } from '@/services/feedback';

export default {
  components: {
    BaseLoading,
    PageShell,
    BaseButton,
    EmptyState,
  },
  data: () => ({
    items: [],
    loading: false,
    loadFailed: false,
    owner: '',
    cleanup: {},
    cleaningStorage: false,
    generation: 0,
    legacyCount: 0,
    cleaningAudio: false,
    cleaningLegacy: false,
  }),
  computed: {
    guest() { return this.owner.startsWith('guest:'); },
    invalidAudioCount() {
      return this.items.filter((item) => item.audio && item.audio.available === false).length;
    },
  },
  onShow() {
    this.load();
  },
  onHide() {
    this.generation += 1;
    this.items = [];
    this.legacyCount = 0;
    this.owner = '';
    this.stopWatching();
  },
  onUnload() { this.stopWatching(); },
  methods: {
    stopWatching() {
      clearTimeout(this.expiryTimer);
      // #ifdef H5
      window.removeEventListener('storage', this.checkOwner);
      // #endif
    },
    checkOwner() {
      if (this.owner && this.owner !== draftOwner()) this.load();
    },
    goRecord(options) {
      if (this.owner !== draftOwner()) { this.load(); return; }
      goRecord(options?.draft_id ? options : {});
    },
    async endVisit() {
      const { owner } = this;
      if (!this.guest || !(await confirm({
        title: '结束本次游客访问？',
        content: '将开始新的游客访问，当前草稿和查词历史将无法再打开。账号草稿不受影响。',
        danger: true,
      }))) return;
      if (owner === draftOwner()) endGuestDraftSession();
      await this.load();
    },
    async clearStorage() {
      if (this.cleaningStorage) return;
      this.cleaningStorage = true;
      const { owner } = this;
      try {
        const { summary, clean } = await planDraftCleanup(owner);
        if (!(summary.sessions || summary.files)) return;
        if (!(await confirm({
          title: '清理本机残留？',
          content: `将删除已结束的游客访问中的 ${summary.drafts} 条草稿和可安全清理的录音，以及 ${summary.files} 份未关联录音。账号草稿与本次访问不受影响，删除后无法撤销。`,
          danger: true,
        }))) return;
        if (owner !== this.owner) return;
        const failed = await clean();
        notify({ title: failed ? '部分录音未能清理，请稍后重试' : '本机清理完成' });
      } catch {
        notify({ title: '存储或身份已变化，请重新检查' });
      } finally {
        this.cleaningStorage = false;
        if (this.owner) await this.load();
      }
    },
    refresh() {
      if (this.loading || this.cleaningAudio || this.cleaningLegacy) return;
      this.load();
    },
    async load() {
      this.stopWatching();
      this.cleanup = {};
      this.generation += 1;
      const { generation } = this;
      this.loading = true;
      this.loadFailed = false;
      this.items = [];
      this.legacyCount = 0;
      this.owner = '';
      try {
        const owner = draftOwner();
        this.owner = owner;
        // #ifdef H5
        window.addEventListener('storage', this.checkOwner);
        // #endif
        if (this.guest) {
          const created = Number(owner.split('_')[1]);
          const delay = Math.max(1, created + 86400000 - Date.now());
          this.expiryTimer = setTimeout(this.checkOwner, delay);
        }
        await migrateLegacyRecordingDrafts(owner);
        const items = await listRecordingDraftsWithAudioStatus(owner);
        const legacyWarnings = listLegacyRecordingDrafts().filter(
          (draft) => !draft.legacyOwner || draft.legacyOwner === owner,
        );
        if (generation === this.generation && draftOwner() === owner) {
          this.items = items;
          this.legacyCount = legacyWarnings.length;
          const plan = await planDraftCleanup(owner).catch(() => null);
          if (generation === this.generation && draftOwner() === owner) {
            this.cleanup = plan?.summary || { blocked: true };
          }
        }
      } catch (error) {
        if (generation === this.generation) this.loadFailed = true;
      } finally { if (generation === this.generation) this.loading = false; }
    },
    async clearInvalidAudio() {
      if (this.cleaningAudio || this.owner !== draftOwner()) return;
      this.cleaningAudio = true;
      try {
        const count = await clearInvalidRecordingDraftAudio(this.owner);
        notify({ title: count ? `已清理 ${count} 条失效音频` : '没有需要清理的失效音频' });
        await this.load();
      } catch (error) {
        notify({ title: '失效音频清理失败，请重试' });
      } finally { this.cleaningAudio = false; }
    },
    async clearLegacy() {
      if (this.cleaningLegacy) return;
      const { owner } = this;
      if (!(await confirm({
        title: '清理旧版草稿',
        content: '将删除这些未导入的旧版录音草稿。当前的录音草稿会保留。',
        danger: true,
      }))) return;
      if (owner !== this.owner || owner !== draftOwner()) { await this.load(); return; }
      this.cleaningLegacy = true;
      try {
        const count = discardLegacyRecordingDrafts({ owner: this.owner, includeUnscoped: true });
        notify({ title: count ? `已清理 ${count} 条旧版草稿` : '没有需要清理的旧版草稿' });
        await this.load();
      } catch (error) {
        notify({ title: '旧版草稿清理失败，请重试' });
      } finally { this.cleaningLegacy = false; }
    },
    async remove(id) {
      const { owner } = this;
      if (!(await confirm({
        title: '删除草稿？',
        content: '此设备保存的文字和录音将被删除。',
        danger: true,
      }))) return;
      try {
        if (draftOwner() !== owner) { await this.load(); return; }
        await deleteRecordingDraft(id, owner);
        await this.load();
      } catch (error) {
        notify({
          title: '删除失败，请重试',
        });
      }
    },
  },
};
</script>
<style src="@/styles/collections.scss" lang="scss"></style>
<style scoped>
.draft-card { cursor: pointer; }
.draft-storage-note {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}
.draft-notice {
  display: grid;
  gap: 14rpx;
  padding: 24rpx;
  border: 1rpx solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
  color: var(--text-secondary-color);
  line-height: 1.55;
}

.draft-notice--legacy {
  border-color: var(--warning-color);
}

.draft-notice--audio {
  border-color: var(--danger-color);
}
</style>
