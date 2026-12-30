<template>
  <view
    class="lexicon-poster"
    @keydown.esc.stop="close"
  >
    <!-- #ifdef MP-WEIXIN || MP-XHS -->
    <canvas
      id="lexicon-poster-canvas"
      class="lexicon-poster__canvas"
      type="2d"
    />
    <!-- #endif -->
    <BaseButton
      class="lexicon-poster__trigger"
      icon="image"
      text="生成词卡"
      size="small"
      variant="ghost"
      shape="round"
      :aria-label="label"
      :title="label"
      :loading="busy && !image"
      @click="make(false)"
    />
    <TPopup
      v-if="image"
      :visible="true"
      placement="bottom"
      @visible-change="visibleChanged"
    >
      <view
        class="lexicon-poster__dialog"
        role="dialog"
        aria-modal="true"
        :aria-label="label"
      >
        <view
          class="lexicon-poster__ratios"
          role="group"
          aria-label="词卡画幅比例"
        >
          <BaseButton
            size="extra-small"
            shape="round"
            :variant="aspectRatio === '4:5' ? 'primary' : 'ghost'"
            text="经典 4:5"
            :aria-pressed="String(aspectRatio === '4:5')"
            :disabled="busy"
            @click="switchAspectRatio('4:5')"
          />
          <BaseButton
            size="extra-small"
            shape="round"
            :variant="aspectRatio === '3:4' ? 'primary' : 'ghost'"
            text="小红书 3:4"
            :aria-pressed="String(aspectRatio === '3:4')"
            :disabled="busy"
            @click="switchAspectRatio('3:4')"
          />
        </view>
        <!-- #ifdef H5 -->
        <img
          v-if="!isMini"
          class="lexicon-poster__image"
          :src="image"
          :alt="description"
        >
        <!-- #endif -->
        <!-- #ifdef MP-WEIXIN || MP-XHS -->
        <image
          v-if="isMini"
          class="lexicon-poster__image"
          :src="image"
          mode="widthFix"
          :aria-label="description"
        />
        <!-- #endif -->
        <view class="box-actions lexicon-poster__actions">
          <BaseButton
            text="保存图片"
            :loading="busy"
            @click="make(true)"
          />
          <BaseButton
            variant="ghost"
            text="复制小红书文案"
            :disabled="busy || !lastFields"
            @click="copyXhsNote"
          />
          <BaseButton
            variant="ghost"
            text="收起"
            @click="close"
          />
        </view>
      </view>
    </TPopup>
  </view>
</template>

<script>
import TPopup from '@tdesign/uniapp/popup/popup.vue';
import BaseButton from '@/components/BaseButton.vue';
import { notify, notifySuccess } from '@/services/feedback';
import lexiconPosterFields from '@/services/lexiconPoster';
import * as platform from '@/services/platform';
import { setClipboard } from '@/utils/clipboard';
import { renderMiniPoster, saveMiniPosterToAlbum } from '@/utils/miniPosterCanvas';
import drawPoster, { buildXhsNoteCopy } from '@/utils/posterCanvas';

function callPlatform(name) {
  return name in platform && typeof platform[name] === 'function'
    ? Boolean(platform[name]())
    : false;
}

function defaultPosterAspectRatio() {
  return callPlatform('isXhsMiniProgram') ? '3:4' : '4:5';
}

export default {
  components: { BaseButton, TPopup },
  props: {
    kind: { type: String, required: true },
    id: { type: Number, required: true },
    reading: { type: Number, default: 0 },
    sense: { type: Number, default: 0 },
  },
  data: () => ({
    image: '',
    preview: '',
    description: '',
    lastFields: null,
    aspectRatio: defaultPosterAspectRatio(),
    busy: false,
    version: 0,
  }),
  computed: {
    isMini() {
      return callPlatform('isMiniProgram')
        || callPlatform('isWechatMiniProgram')
        || callPlatform('isXhsMiniProgram')
        || callPlatform('isQQMiniProgram');
    },
    label() { return this.kind === 'entry' ? '生成词条卡片' : '生成各地说法卡片'; },
  },
  beforeUnmount() { this.close(); },
  methods: {
    posterOrigin() {
      if (this.isMini) return undefined;
      if (typeof window !== 'undefined' && window.location?.origin) {
        return window.location.origin;
      }
      return undefined;
    },
    withAspectRatio(fields) {
      if (!fields) return null;
      return this.aspectRatio === '3:4' ? { ...fields, aspectRatio: '3:4' } : fields;
    },
    visibleChanged({ visible }) {
      if (!visible) this.close();
    },
    close() {
      this.version += 1;
      this.busy = false;
      this.image = '';
      this.preview = '';
      this.description = '';
      this.lastFields = null;
      this.aspectRatio = defaultPosterAspectRatio();
    },
    copyXhsNote() {
      if (!this.lastFields) return;
      const copy = buildXhsNoteCopy(this.lastFields);
      if (!copy) return;
      setClipboard(copy, true, () => {
        notifySuccess('小红书文案已复制');
      });
    },
    async switchAspectRatio(nextRatio) {
      const normalized = nextRatio === '3:4' ? '3:4' : '4:5';
      if (this.busy || normalized === this.aspectRatio) return;
      this.aspectRatio = normalized;
      if (!this.lastFields) return;
      const { version } = this;
      this.busy = true;
      try {
        const payload = this.withAspectRatio(this.lastFields);
        const rendered = this.isMini
          ? await renderMiniPoster(this, '#lexicon-poster-canvas', payload)
          : drawPoster(payload, this.$el);
        if (this.version !== version) return;
        this.image = rendered;
        this.preview = JSON.stringify(payload);
      } catch {
        if (this.version !== version) return;
        notify({ title: '暂时无法切换画幅，请重试' });
      } finally {
        if (version === this.version) this.busy = false;
      }
    },
    async saveCurrentPoster(version) {
      if (this.isMini) {
        const { saved, denied, openedSettings } = await saveMiniPosterToAlbum(this.image);
        if (this.version !== version) return;
        if (saved) notify({ title: '卡片已保存到相册', icon: 'success' });
        else if (denied) {
          notify({
            title: openedSettings ? '仍未开启相册权限，请稍后再试' : '未保存，请允许访问相册后重试',
          });
        } else notify({ title: '保存失败，请重试' });
        return;
      }
      const link = document.createElement('a');
      link.href = this.image;
      const suffix = this.aspectRatio === '3:4' ? '-小红书3x4' : '';
      link.download = `${this.kind === 'entry' ? '词条卡' : '各地说法'}${suffix}.png`;
      link.click();
    },
    async make(save) {
      if (this.busy) return;
      const { version } = this;
      this.busy = true;
      try {
        const fields = await lexiconPosterFields(this.$props, this.posterOrigin());
        if (this.version !== version) return;
        if (!fields) {
          this.close();
          notify({ title: '公开内容不足，暂时无法生成卡片' });
          return;
        }
        const payload = this.withAspectRatio(fields);
        const signature = JSON.stringify(payload);
        if (save && this.preview === signature) {
          await this.saveCurrentPoster(version);
          return;
        }
        const rendered = this.isMini
          ? await renderMiniPoster(this, '#lexicon-poster-canvas', payload)
          : drawPoster(payload, this.$el);
        if (this.version !== version) return;
        this.lastFields = fields;
        this.image = rendered;
        this.preview = signature;
        this.description = [fields.title, fields.dialect, fields.caption].filter(Boolean).join('，');
        if (save) notify({ title: '内容已更新，请确认后再保存' });
      } catch {
        if (this.version !== version) return;
        this.close();
        notify({ title: '暂时无法生成卡片，请重试' });
      } finally {
        if (version === this.version) this.busy = false;
      }
    },
  },
};
</script>

<style scoped>
.lexicon-poster {
  flex: none;
  flex-shrink: 0;
  white-space: nowrap;
}
.lexicon-poster__trigger {
  margin: 0;
  white-space: nowrap;
}
.lexicon-poster__canvas {
  position: fixed;
  left: -10px;
  top: -10px;
  width: 1px;
  height: 1px;
  opacity: 0;
  pointer-events: none;
}
.lexicon-poster__dialog {
  display: grid;
  justify-items: center;
  gap: var(--space-2);
  max-width: 100%;
  box-sizing: border-box;
  padding: var(--space-3) var(--space-3) calc(var(--space-3) + env(safe-area-inset-bottom));
  background: var(--surface-color);
}
.lexicon-poster__ratios {
  display: inline-flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: var(--space-1);
  padding: 4px;
  border-radius: var(--radius-pill);
  background: var(--surface-subtle-color);
}
.lexicon-poster__actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: center;
  gap: var(--space-2);
  max-width: 100%;
}
.lexicon-poster__image {
  width: min(86vw, 390px, 50vh);
  height: auto;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-color);
}
</style>
