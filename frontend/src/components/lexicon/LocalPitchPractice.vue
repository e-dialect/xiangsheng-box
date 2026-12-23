<template>
  <view class="practice">
    <view class="practice-actions">
      <view
        class="practice-hold"
        tabindex="0"
        role="button"
        :aria-pressed="String(active)"
        @pointerdown="press"
        @pointerup="release"
        @pointercancel="cancel"
        @click.stop="activate"
        @keydown.enter.space.stop.prevent="toggle"
        @keydown.esc.stop.prevent="cancel"
      >
        {{ label }}
      </view>
      <text>本机跟读 · 不保存、不上传</text>
    </view>
    <text
      v-if="message"
      aria-live="polite"
    >
      {{ message }}
    </text>
    <BaseButton
      v-if="canContribute && complete"
      size="small"
      variant="text"
      text="另录一段，投稿到词库"
      @click="$emit('request-record')"
    />
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import { framePitch, pitchFrameSize, pitchTrace } from '@/utils/localPitch';

export default {
  components: { BaseButton },
  props: {
    hasRecording: Boolean,
    pageActive: { type: Boolean, default: true },
    canContribute: Boolean,
  },
  emits: ['start', 'trace', 'request-record'],
  data: () => ({
    active: false, waiting: false, complete: false, message: '',
  }),
  computed: {
    label() {
      if (this.waiting) return '取消麦克风请求';
      return this.active ? '结束跟读' : '跟读比腔调';
    },
  },
  watch: {
    pageActive(value) { if (!value) this.cancel(); },
  },
  mounted() {
    window.addEventListener('pagehide', this.cancel);
    document.addEventListener('visibilitychange', this.visibility);
  },
  beforeUnmount() {
    window.removeEventListener('pagehide', this.cancel);
    document.removeEventListener('visibilitychange', this.visibility);
    this.cancel();
  },
  deactivated() { this.cancel(); },
  onPageHide() { this.cancel(); },
  methods: {
    visibility() { if (document.hidden) this.cancel(); },
    press(event) {
      if (event.button !== 0 || !event.isPrimary || !this.pageActive) return;
      this.pointerHandled = true;
      event.currentTarget.setPointerCapture?.(event.pointerId);
      this.pressedAt = Date.now();
      this.toggle();
    },
    release() {
      if (this.active && Date.now() - this.pressedAt >= 350) this.finish();
    },
    activate(event) {
      // Keyboard and assistive technology can dispatch clicks without a pointer.
      if (this.pointerHandled) {
        this.pointerHandled = false;
        return;
      }
      if (!event.pointerType) this.toggle();
    },
    toggle(event) {
      if (event?.repeat || !this.pageActive) return;
      if (this.active) this.finish();
      else this.start();
    },
    async start() {
      this.cancel();
      this.$emit('start');
      this.active = true;
      this.waiting = true;
      const session = { samples: [] };
      this.capture = session;
      try {
        const Context = window.AudioContext || window.webkitAudioContext;
        try {
          session.context = new Context({ sampleRate: 16000 });
        } catch (error) {
          if (error.name !== 'NotSupportedError') throw error;
          session.context = new Context();
        }
        const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
        if (session !== this.capture) {
          stream.getTracks().forEach((track) => track.stop());
          return;
        }
        session.stream = stream;
        const { context } = session;
        session.timeout = setTimeout(this.finish, 3000);
        await context.resume();
        if (session !== this.capture) return;
        const analyser = context.createAnalyser();
        // Web Audio requires a power of two covering the actual 40 ms frame.
        analyser.fftSize = 2 ** Math.ceil(Math.log2(pitchFrameSize(context.sampleRate)));
        session.source = context.createMediaStreamSource(stream);
        session.source.connect(analyser);
        const frame = new Float32Array(analyser.fftSize);
        this.waiting = false;
        this.message = '请读 1.5～3 秒。松开或再点一次结束。';
        session.start = Date.now();
        session.interval = setInterval(() => {
          analyser.getFloatTimeDomainData(frame);
          session.samples.push(framePitch(frame, context.sampleRate));
          if (!(session.samples.length % 3)) this.$emit('trace', pitchTrace(session.samples));
        }, 40);
      } catch {
        if (session !== this.capture) return;
        this.cancel();
        this.message = '无法启用麦克风，仍可查看调值。';
      }
    },
    finish() {
      const session = this.capture;
      if (!session) return;
      const trace = pitchTrace(session.samples);
      this.cancel();
      if (!session.start) return;
      if (Date.now() - session.start < 1500) {
        this.message = '跟读时间太短，请试着读满 1.5 秒。';
        return;
      }
      this.$emit('trace', trace);
      this.complete = trace.length > 0;
      if (!this.complete) {
        this.message = '没听清稳定的音高，请靠近麦克风再试。';
        return;
      }
      const next = this.hasRecording ? '可重听原声再练。' : '可以再跟读一次。';
      this.message = `金线表示相对音高，未逐字对齐。${next}`;
    },
    cancelActiveCapture() {
      if (this.active || this.waiting) this.cancel();
    },
    cancel() {
      const session = this.capture;
      this.capture = null;
      if (session) {
        clearInterval(session.interval);
        clearTimeout(session.timeout);
        session.stream?.getTracks().forEach((track) => track.stop());
        session.source?.disconnect();
        session.context?.close().catch(() => {});
      }
      this.active = false;
      this.waiting = false;
      this.message = '';
      this.complete = false;
      this.$emit('trace', []);
    },
  },
};
</script>

<style scoped>
.practice {
  border: 1px dashed var(--muted-color);
  border-radius: var(--radius-sm);
  font-size: var(--font-size-xs);
  color: var(--text-secondary-color);
  padding: 5px 8px;
}
.practice-actions { display: flex; gap: 8px; flex-wrap: wrap; align-items: center; }
.practice-hold {
  color: var(--accent-color);
  padding: 0 10px;
  font-size: var(--font-size-sm);
  font-weight: 650;
  line-height: 44px;
  border-radius: var(--radius-pill);
  cursor: pointer;
  touch-action: none;
  user-select: none;
  -webkit-touch-callout: none;
}
.practice-hold:focus-visible { outline: 2px solid var(--accent-color); }
.practice-hold[aria-pressed="true"] { background: var(--accent-subtle-color); }
</style>
