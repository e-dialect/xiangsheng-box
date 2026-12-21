<template>
  <view
    class="lexicon-poster"
    @keydown.esc.stop="close"
  >
    <BaseButton
      icon="image"
      size="small"
      variant="ghost"
      shape="circle"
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
        <img
          class="lexicon-poster__image"
          :src="image"
          :alt="description"
        >
        <view class="box-actions">
          <BaseButton
            text="保存图片"
            :loading="busy"
            @click="make(true)"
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
import { notify } from '@/services/feedback';
import lexiconPosterFields from '@/services/lexiconPoster';
import drawPoster from '@/utils/posterCanvas';

export default {
  components: { BaseButton, TPopup },
  props: {
    kind: { type: String, required: true },
    id: { type: Number, required: true },
    reading: { type: Number, default: 0 },
    sense: { type: Number, default: 0 },
  },
  data: () => ({
    image: '', preview: '', description: '', busy: false, version: 0,
  }),
  computed: {
    label() { return this.kind === 'entry' ? '生成词条卡片' : '生成各地说法卡片'; },
  },
  beforeUnmount() { this.close(); },
  methods: {
    visibleChanged({ visible }) {
      if (!visible) this.close();
    },
    close() {
      this.version += 1;
      this.busy = false;
      this.image = '';
      this.preview = '';
      this.description = '';
    },
    async make(save) {
      if (this.busy) return;
      const { version } = this;
      this.busy = true;
      try {
        const fields = await lexiconPosterFields(this.$props, window.location.origin);
        if (this.version !== version) return;
        if (!fields) {
          this.close();
          notify({ title: '公开内容不足，暂时无法生成卡片' });
          return;
        }
        const signature = JSON.stringify(fields);
        if (save && this.preview === signature) {
          const link = document.createElement('a');
          link.href = this.image;
          link.download = this.kind === 'entry' ? '词条卡.png' : '各地说法.png';
          link.click();
          return;
        }
        this.image = drawPoster(fields, this.$el);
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
.lexicon-poster__dialog {
  display: grid;
  justify-items: center;
  gap: var(--space-3);
  padding: var(--space-3) var(--space-3) calc(var(--space-3) + env(safe-area-inset-bottom));
  background: var(--surface-color);
}
.lexicon-poster__image {
  width: min(86vw, 390px, 52vh);
  height: auto;
  border-radius: var(--radius-md);
  border: 1px solid var(--border-color);
}
</style>
