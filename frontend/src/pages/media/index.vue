<template>
  <PageShell
    title="我的文件"
    refreshable
    :refreshing="loading"
    @refresh="refresh"
  >
    <view class="media-page">
      <BaseLoading
        v-if="loading && !files.length"
        text="正在读取文件…"
      />
      <EmptyState
        v-else-if="needsLogin"
        title="登录后查看我的文件"
        action-text="去登录"
        @action="toLoginPage"
      />
      <EmptyState
        v-else-if="failed && !files.length"
        title="暂时无法读取文件"
        action-text="重新加载"
        @action="load()"
      />
      <EmptyState
        v-else-if="!files.length"
        title="还没有文件"
        description="上传的头像图片和录音会显示在这里。"
      />
      <view
        v-else
        class="media-list"
      >
        <view
          v-for="file in files"
          :key="file.id"
          class="media-row"
        >
          <view class="media-row__main">
            <view
              class="media-row__icon"
              aria-hidden="true"
            >
              <TIcon
                :name="file.kind === 'audio' ? 'sound' : 'image'"
                size="40rpx"
              />
            </view>
            <view class="media-row__text">
              <text class="media-row__title">
                {{ titleFor(file) }}
              </text>
              <text class="media-row__detail">
                {{ dateFor(file.created_at) }} · {{ sizeFor(file.size) }}
              </text>
              <text
                v-if="file.state === 'pending' && file.expires_at && mediaState(file) !== 'expired'"
                class="media-row__detail"
              >
                {{ dateFor(file.expires_at) }} 到期
              </text>
            </view>
            <text :class="['media-row__state', `media-row__state--${mediaState(file)}`]">
              {{ stateLabel(file) }}
            </text>
          </view>
          <view
            v-if="mediaActions(file).preview || mediaActions(file).quarantine
              || mediaActions(file).restore"
            class="media-row__actions"
          >
            <BaseButton
              v-if="mediaActions(file).preview"
              :text="file.kind === 'audio' ? '试听' : '查看图片'"
              size="small"
              variant="primary"
              :disabled="loading || Boolean(activeAction)"
              @click="openPreview(file)"
            />
            <BaseButton
              v-if="mediaActions(file).quarantine"
              text="隔离"
              size="small"
              variant="ghost"
              :loading="activeAction === file.id"
              :disabled="loading || Boolean(activeAction)"
              @click="isolate(file)"
            />
            <BaseButton
              v-if="mediaActions(file).restore"
              text="恢复"
              size="small"
              :variant="mediaActions(file).preview ? 'ghost' : 'primary'"
              :loading="activeAction === file.id"
              :disabled="loading || Boolean(activeAction)"
              @click="restore(file)"
            />
          </view>
        </view>
        <view
          v-if="nextOffset !== null || failed"
          class="media-pagination"
        >
          <BaseButton
            :text="failed ? '重新加载' : '加载更多'"
            :loading="loading"
            :disabled="loading || Boolean(activeAction)"
            variant="ghost"
            @click="failed ? load() : load(true)"
          />
        </view>
      </view>
    </view>

    <TPopup
      :visible="Boolean(previewFile)"
      placement="bottom"
      @visible-change="previewVisibility"
    >
      <view
        v-if="previewFile"
        class="media-preview"
      >
        <view class="media-preview__heading">
          <text>{{ titleFor(previewFile) }}</text>
          <BaseButton
            toolbar
            icon="close"
            title="关闭"
            aria-label="关闭"
            size="small"
            variant="ghost"
            @click="closePreview"
          />
        </view>
        <scroll-view
          v-if="previewChoices.length > 1"
          scroll-x
          :show-scrollbar="false"
          :scroll-into-view="'preview-' + previewFile.id"
        >
          <view
            class="media-preview__choices"
            role="group"
            :aria-label="previewFile.kind === 'audio' ? '切换录音' : '切换图片'"
          >
            <view
              v-for="(item, index) in previewChoices"
              :id="'preview-' + item.id"
              :key="item.id"
            >
              <BaseButton
                size="extra-small"
                :text="previewLabel(item, index)"
                :aria-label="titleFor(item) + ' ' + (index + 1) + '，' + dateFor(item.created_at)"
                :variant="item.id === previewFile.id ? 'primary' : 'ghost'"
                :aria-pressed="String(item.id === previewFile.id)"
                @click="openPreview(item)"
              />
            </view>
          </view>
        </scroll-view>
        <BaseLoading
          v-if="previewLoading"
          text="正在加载预览…"
        />
        <text
          v-else-if="previewError"
          class="media-preview__error"
          role="status"
        >
          {{ previewError }}
        </text>
        <image
          v-else-if="previewFile.kind === 'image'"
          class="media-preview__image"
          :src="previewSource"
          mode="aspectFit"
          aria-label="文件图片预览"
          @error="previewError = '这张图片暂时无法显示'"
        />
        <BaseButton
          v-else
          :text="playing ? '暂停' : '播放'"
          @click="toggleAudio"
        />
      </view>
    </TPopup>
  </PageShell>
</template>

<script>
import TIcon from '@tdesign/uniapp/icon/icon.vue';
import TPopup from '@tdesign/uniapp/popup/popup.vue';
import { markRaw } from 'vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import PageShell from '@/components/PageShell.vue';
import { toLoginPage } from '@/routers/login';
import {
  cancelConfirmation, confirm, notifySuccess, notifyError,
} from '@/services/feedback';
import {
  downloadMediaPreview, listMedia, mediaActions, mediaState, quarantineMedia, restoreMedia,
} from '@/services/media';

const stateLabels = {
  pending: '临时文件',
  expired: '已过期',
  attached: '使用中',
  retained: '已留存',
  quarantined: '已隔离',
  purged: '已清除',
};

const pad = (value) => String(value).padStart(2, '0');
const currentToken = () => uni.getStorageSync('token') || '';

export default {
  components: {
    BaseButton, BaseLoading, EmptyState, PageShell, TIcon, TPopup,
  },
  data: () => ({
    files: [],
    nextOffset: null,
    loading: false,
    failed: false,
    needsLogin: false,
    activeAction: '',
    pageVersion: 0,
    previewVersion: 0,
    previewFile: null,
    previewDownload: null,
    previewSource: '',
    previewLoading: false,
    previewError: '',
    audio: null,
    playing: false,
  }),
  computed: {
    previewChoices() {
      return this.files.filter((file) => (
        file.kind === this.previewFile?.kind && mediaActions(file).preview
      ));
    },
  },
  onShow() {
    this.load();
  },
  onHide() {
    this.clearPage();
  },
  onUnload() {
    this.clearPage();
  },
  methods: {
    mediaActions,
    mediaState,
    toLoginPage,
    titleFor(file) {
      if (file.purpose === 'avatar') return '头像图片';
      return file.kind === 'audio' ? '录音' : '图片';
    },
    previewLabel(file, index) {
      const date = this.dateFor(file.created_at);
      return `${index + 1} · ${date.length > 5 ? date.slice(5) : this.sizeFor(file.size)}`;
    },
    stateLabel(file) {
      return stateLabels[mediaState(file)] || '状态未知';
    },
    dateFor(value) {
      const date = new Date(value);
      if (!value || Number.isNaN(date.getTime())) return '时间未知';
      return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
    },
    sizeFor(value) {
      if (value >= 1024 ** 2) return `${(value / 1024 ** 2).toFixed(1)} MB`;
      if (value >= 1024) return `${(value / 1024).toFixed(1)} KB`;
      return `${value || 0} B`;
    },
    clearPage() {
      this.pageVersion += 1;
      this.loading = false;
      this.activeAction = '';
      this.files = [];
      this.nextOffset = null;
      cancelConfirmation(this);
      this.closePreview();
    },
    refresh() {
      if (!this.activeAction) this.load();
    },
    async load(append = false) {
      if (this.loading || (append && this.nextOffset === null)) return;
      const { pageVersion } = this;
      const token = currentToken();
      this.failed = false;
      this.needsLogin = !token;
      if (!token) {
        this.files = [];
        return;
      }
      this.loading = true;
      try {
        const data = await listMedia(append ? this.nextOffset : 0);
        if (this.pageVersion !== pageVersion || currentToken() !== token) return;
        const existing = append ? this.files : [];
        const known = new Set(existing.map((file) => file.id));
        const incoming = Array.isArray(data.results) ? data.results : [];
        this.files = [...existing, ...incoming.filter((file) => !known.has(file.id))];
        this.nextOffset = Number.isInteger(data.next_offset) ? data.next_offset : null;
      } catch (error) {
        if (this.pageVersion !== pageVersion || currentToken() !== token) return;
        this.needsLogin = error.statusCode === 401;
        this.failed = !this.needsLogin;
      } finally {
        if (this.pageVersion === pageVersion) this.loading = false;
      }
    },
    async isolate(file) {
      if (this.activeAction || this.loading) return;
      const token = currentToken();
      const { pageVersion } = this;
      const accepted = await confirm({
        title: '隔离这个文件？',
        content: '隔离后无法预览。未曾使用的文件隔离满 30 天后可以清除。',
        confirmText: '隔离',
        owner: this,
      });
      if (accepted && currentToken() === token && this.pageVersion === pageVersion) {
        await this.changeState(file, true);
      }
    },
    async restore(file) {
      await this.changeState(file, false);
    },
    async changeState(file, isolate) {
      if (this.activeAction || this.loading) return;
      const token = currentToken();
      const { pageVersion } = this;
      this.activeAction = file.id;
      try {
        if (isolate) await quarantineMedia(file.url);
        else await restoreMedia(file.id);
        if (currentToken() !== token || this.pageVersion !== pageVersion) return;
        notifySuccess(isolate ? '已隔离' : '已恢复');
        await this.load();
      } catch (error) {
        if (currentToken() === token && this.pageVersion === pageVersion) {
          notifyError(error, isolate ? '暂时无法隔离文件' : '暂时无法恢复文件');
        }
      } finally {
        if (this.pageVersion === pageVersion) this.activeAction = '';
      }
    },
    async openPreview(selected) {
      const file = this.files.find((item) => item.id === selected.id);
      if (!file || !mediaActions(file).preview) return;
      if (this.loading || this.activeAction || !currentToken()) return;
      if (this.previewFile && (this.previewFile.kind !== file.kind
        || this.previewFile.id === file.id)) return;
      this.closePreview();
      this.previewFile = file;
      this.previewLoading = true;
      const { previewVersion } = this;
      const token = currentToken();
      try {
        const preview = await downloadMediaPreview(file);
        if (this.previewVersion !== previewVersion || currentToken() !== token) {
          preview.release();
          return;
        }
        this.previewDownload = markRaw(preview);
        this.previewSource = preview.source;
      } catch (error) {
        if (this.previewVersion === previewVersion) this.previewError = error.message || '无法预览这个文件';
      } finally {
        if (this.previewVersion === previewVersion) this.previewLoading = false;
      }
    },
    toggleAudio() {
      if (!this.previewSource) return;
      if (!this.audio) {
        const audio = markRaw(uni.createInnerAudioContext());
        this.audio = audio;
        audio.src = this.previewSource;
        audio.onPlay(() => { if (audio === this.audio) this.playing = true; });
        audio.onPause(() => { if (audio === this.audio) this.playing = false; });
        audio.onEnded(() => { if (audio === this.audio) this.playing = false; });
        audio.onError(() => {
          if (audio === this.audio) this.previewError = '这段录音暂时无法播放';
        });
      }
      if (this.playing) this.audio.pause();
      else this.audio.play();
    },
    previewVisibility(event) {
      if ((event.detail || event).visible === false) this.closePreview();
    },
    closePreview() {
      this.previewVersion += 1;
      this.audio?.destroy();
      this.audio = null;
      this.playing = false;
      this.previewDownload?.release();
      this.previewDownload = null;
      this.previewFile = null;
      this.previewSource = '';
      this.previewLoading = false;
      this.previewError = '';
    },
  },
};
</script>

<style scoped>
.media-page {
  max-width: 42rem;
  margin: 0 auto;
}

.media-list {
  display: grid;
  gap: var(--space-2);
}

.media-row {
  padding: var(--space-3);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
}

.media-row__main {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  gap: var(--space-2);
  align-items: center;
}

.media-row__icon {
  display: grid;
  width: 76rpx;
  height: 76rpx;
  place-items: center;
  border-radius: var(--radius-md);
  background: var(--accent-subtle-color);
  color: var(--accent-color);
}

.media-row__text {
  display: grid;
  min-width: 0;
  gap: 4rpx;
}

.media-row__title {
  font-weight: 650;
}

.media-row__detail {
  color: var(--text-secondary-color);
  font-size: var(--font-size-xs);
  line-height: 1.45;
}

.media-row__state {
  max-width: 5em;
  color: var(--text-secondary-color);
  font-size: var(--font-size-xs);
  text-align: right;
}

.media-row__state--attached {
  color: var(--accent-color);
}

.media-row__state--expired,
.media-row__state--quarantined {
  color: var(--warning-color);
}

.media-row__actions {
  display: flex;
  justify-content: flex-end;
  flex-wrap: wrap;
  gap: var(--space-2);
  margin-top: var(--space-2);
}

.media-pagination {
  display: flex;
  justify-content: center;
  margin-top: var(--space-2);
}

.media-preview__choices {
  display: inline-flex;
  gap: var(--space-2);
  white-space: nowrap;
}
.media-preview__choices > view {
  flex: none;
}
.media-preview__choices :deep(.base-button) {
  margin-inline: 0;
}

.media-preview {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-3);
  min-height: 250rpx;
  padding: var(--space-4) var(--space-4) calc(var(--space-4) + env(safe-area-inset-bottom));
  background: var(--surface-color);
  color: var(--text-color);
}

.media-preview__heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  font-size: var(--font-size-lg);
  font-weight: 650;
}

.media-preview__image {
  width: 100%;
  height: min(60vh, 620rpx);
}

.media-preview__error {
  color: var(--danger-color);
}
</style>
