<template>
  <view
    v-if="visible"
    class="cultural-media"
    :class="`cultural-media--${variant}`"
    @tap.stop
    @click.stop
    @keydown.stop
  >
    <view
      class="cultural-media__trigger"
      role="button"
      tabindex="0"
      :aria-label="ariaLabel"
      @tap.stop.prevent="open"
      @click.stop.prevent="open"
      @keydown.enter.space.stop.prevent="open"
    >
      <view class="cultural-media__frame">
        <image
          class="cultural-media__image"
          :src="thumbSrc"
          mode="aspectFill"
          :alt="altText"
          lazy-load
          @error="handleThumbError"
        />
        <text
          v-if="variant === 'thumb' && shortCredit"
          class="cultural-media__badge"
        >
          {{ shortCredit }}
        </text>
        <text
          v-else-if="variant === 'cover' && coverCredit"
          class="cultural-media__pill"
        >
          {{ coverCredit }}
        </text>
      </view>
      <view
        v-if="variant !== 'thumb' && variant !== 'cover'"
        class="cultural-media__meta"
      >
        <text class="cultural-media__caption">
          {{ altText }}
        </text>
        <text
          v-if="metaLine"
          class="cultural-media__credit"
        >
          {{ metaLine }}
        </text>
      </view>
    </view>

    <TPopup
      v-if="dialogOpen"
      :visible="true"
      placement="center"
      @visible-change="handleVisibleChange"
    >
      <view
        class="cultural-media__dialog"
        role="dialog"
        aria-modal="true"
        :aria-label="dialogLabel"
        @keydown.esc.stop="close"
      >
        <image
          v-if="fullSrc && !fullFailed"
          class="cultural-media__full"
          :src="fullSrc"
          mode="aspectFit"
          :alt="altText"
          @error="fullFailed = true"
        />
        <text
          v-else-if="fullFailed"
          class="cultural-media__unavailable"
        >
          图片暂时无法显示
        </text>
        <view class="cultural-media__details">
          <text class="cultural-media__dialog-alt">
            {{ altText }}
          </text>
          <text
            v-if="creditText"
            class="cultural-media__dialog-line"
          >
            来源：{{ creditText }}
          </text>
          <text
            v-if="licenseLabel"
            class="cultural-media__dialog-line"
          >
            许可：{{ licenseLabel }}
          </text>
          <text
            v-if="licenseNote"
            class="cultural-media__dialog-note"
          >
            {{ licenseNote }}
          </text>
        </view>
        <view class="cultural-media__actions">
          <BaseButton
            v-if="fullSrc && !fullFailed"
            size="small"
            text="查看原图"
            @click="previewOriginal"
          />
          <BaseButton
            size="small"
            variant="ghost"
            text="关闭"
            @click="close"
          />
        </view>
      </view>
    </TPopup>
  </view>
</template>

<script>
import TPopup from '@tdesign/uniapp/popup/popup.vue';
import { downloadMediaPreview } from '@/services/media';
import BaseButton from '@/components/BaseButton.vue';

export default {
  name: 'CulturalMediaFigure',
  components: { BaseButton, TPopup },
  props: {
    restricted: Boolean,
    media: { type: Object, default: null },
    variant: {
      type: String,
      default: 'inline',
      validator: (value) => ['thumb', 'banner', 'inline', 'cover'].includes(value),
    },
  },
  emits: ['unavailable'],
  data: () => ({
    loadingFull: false,
    imageGeneration: 0,
    privateThumb: null,
    privateFull: null,
    failed: false,
    fullFailed: false,
    dialogOpen: false,
  }),
  computed: {
    mediaKey() {
      return `${this.restricted}|${this.media?.url || ''}|${this.media?.thumb_url || ''}`;
    },
    visible() {
      return Boolean(this.thumbSrc && !this.failed);
    },
    thumbSrc() {
      if (this.restricted) return this.privateThumb?.source || '';
      return this.media?.thumb_url || this.media?.url || '';
    },
    fullSrc() {
      if (this.restricted) return this.privateFull?.source || '';
      return this.media?.url || this.thumbSrc;
    },
    altText() {
      return String(this.media?.alt || '').trim() || '风物配图';
    },
    creditText() {
      return String(this.media?.credit || '').trim();
    },
    shortCredit() {
      if (!this.creditText) return '配图';
      return this.creditText.length > 6 ? `${this.creditText.slice(0, 5)}…` : this.creditText;
    },
    licenseLabel() {
      return String(this.media?.license_label || this.media?.license || '').trim();
    },
    licenseNote() {
      return String(this.media?.license_note || '').trim();
    },
    metaLine() {
      return [this.creditText, this.licenseLabel].filter(Boolean).join(' · ');
    },
    coverCredit() {
      return this.metaLine || this.shortCredit;
    },
    ariaLabel() {
      return ['查看风物配图', this.altText, this.creditText].filter(Boolean).join('，');
    },
    dialogLabel() {
      return `风物配图详情：${this.altText}`;
    },
  },
  watch: {
    mediaKey: {
      immediate: true,
      handler() {
        this.releaseImages();
        this.failed = false;
        this.fullFailed = false;
        this.dialogOpen = false;
        if (this.restricted && this.media?.url) this.loadImage(true);
      },
    },
  },
  beforeUnmount() {
    this.releaseImages();
  },
  methods: {
    releaseImages() {
      this.privateThumb?.release();
      this.privateFull?.release();
      this.privateThumb = null;
      this.privateFull = null;
      this.loadingFull = false;
      this.imageGeneration += 1;
    },
    async loadImage(thumb) {
      const generation = this.imageGeneration;
      // Rebuild the URL on the configured API host. Never send credentials to a supplied URL.
      const id = this.media.url.match(/\/files\/assets\/([a-f0-9-]{36})\/$/i)?.[1];
      try {
        const file = await downloadMediaPreview({ kind: 'image', id }, { thumb });
        if (generation !== this.imageGeneration) file.release();
        else if (thumb) this.privateThumb = file;
        else this.privateFull = file;
      } catch {
        if (generation !== this.imageGeneration) return;
        if (thumb) this.handleThumbError();
        else this.fullFailed = true;
      }
    },
    open() {
      if (!this.visible || this.dialogOpen) return;
      if (this.restricted && !this.privateFull && !this.loadingFull) {
        this.loadingFull = true;
        const generation = this.imageGeneration;
        this.loadImage(false).finally(() => {
          if (generation === this.imageGeneration) this.loadingFull = false;
        });
      }
      this.fullFailed = false;
      this.dialogOpen = true;
    },
    close() {
      this.dialogOpen = false;
    },
    handleVisibleChange({ visible }) {
      if (!visible) this.close();
    },
    handleThumbError() {
      this.failed = true;
      this.dialogOpen = false;
      this.$emit('unavailable');
    },
    previewOriginal() {
      if (!this.fullSrc || this.fullFailed) return;
      uni.previewImage({
        current: this.fullSrc,
        urls: [this.fullSrc],
      });
    },
  },
};
</script>

<style scoped>
.cultural-media {
  min-width: 0;
}
.cultural-media__trigger {
  cursor: pointer;
  min-width: 0;
  color: var(--text-color);
}
.cultural-media__trigger:focus-visible {
  outline: 2px solid var(--accent-color);
  outline-offset: 2px;
  border-radius: var(--radius-md);
}
.cultural-media__frame {
  position: relative;
  overflow: hidden;
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
}
.cultural-media__image {
  display: block;
  width: 100%;
  height: 100%;
}
.cultural-media--thumb .cultural-media__frame {
  width: 56px;
  height: 56px;
  flex: none;
}
.cultural-media__badge {
  position: absolute;
  inset: auto 0 0 0;
  padding: 1px 4px;
  font-size: 10px;
  line-height: 1.3;
  text-align: center;
  color: var(--on-immersive-color);
  background: var(--veil-color);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.cultural-media--banner .cultural-media__trigger {
  display: grid;
  gap: var(--space-1);
}
.cultural-media--banner .cultural-media__frame {
  width: 100%;
  aspect-ratio: 16 / 6;
  max-height: 200px;
  border-radius: var(--radius-lg);
}
.cultural-media--cover,
.cultural-media--cover .cultural-media__trigger {
  display: block;
  width: 100%;
}
.cultural-media--cover .cultural-media__frame {
  width: 100%;
  aspect-ratio: 4 / 3;
  border-radius: var(--cultural-media-radius, var(--radius-lg));
}
.cultural-media__pill {
  position: absolute;
  inset: auto var(--space-2) var(--space-2) auto;
  max-width: calc(100% - 2 * var(--space-2));
  padding: 2px 8px;
  border-radius: var(--radius-pill);
  font-size: var(--font-size-xs);
  line-height: 1.4;
  color: var(--on-immersive-color);
  background: var(--veil-color);
  white-space: nowrap;
  overflow: hidden;
  text-overflow: ellipsis;
}
.cultural-media--inline .cultural-media__trigger {
  display: flex;
  align-items: center;
  gap: var(--space-3);
  padding: var(--space-2);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
}
.cultural-media--inline .cultural-media__frame {
  width: 68px;
  height: 68px;
  flex: none;
}
.cultural-media__meta {
  display: grid;
  gap: 2px;
  min-width: 0;
  flex: 1;
}
.cultural-media__caption {
  color: var(--text-color);
  font-size: var(--font-size-sm);
  line-height: 1.45;
  overflow-wrap: anywhere;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
}
.cultural-media__credit {
  color: var(--text-secondary-color);
  font-size: var(--font-size-xs);
  line-height: 1.4;
  overflow-wrap: anywhere;
}
.cultural-media__dialog {
  width: min(92vw, 30rem);
  max-height: 86vh;
  overflow-y: auto;
  box-sizing: border-box;
  display: grid;
  gap: var(--space-3);
  padding: var(--space-4);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-elevated-color);
  color: var(--text-color);
}
.cultural-media__full {
  width: 100%;
  height: min(52vh, 22rem);
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
}
.cultural-media__unavailable {
  padding: var(--space-4);
  text-align: center;
  color: var(--muted-color);
  font-size: var(--font-size-sm);
  background: var(--surface-subtle-color);
  border-radius: var(--radius-md);
}
.cultural-media__details {
  display: grid;
  gap: 4px;
  min-width: 0;
  overflow-wrap: anywhere;
}
.cultural-media__dialog-alt {
  font-size: var(--font-size-base);
  font-weight: 600;
  line-height: 1.5;
}
.cultural-media__dialog-line {
  font-size: var(--font-size-sm);
  color: var(--text-secondary-color);
  line-height: 1.5;
}
.cultural-media__dialog-note {
  font-size: var(--font-size-xs);
  color: var(--muted-color);
  line-height: 1.5;
}
.cultural-media__actions {
  display: flex;
  flex-wrap: wrap;
  justify-content: flex-end;
  gap: var(--space-2);
}
</style>
