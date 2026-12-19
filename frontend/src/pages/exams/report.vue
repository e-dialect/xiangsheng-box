<template>
  <PageShell title="方言自测成绩">
    <view class="report-page">
      <BaseLoading
        v-if="loading"
        text="正在读取公开成绩…"
      />
      <EmptyState
        v-else-if="error"
        title="这条成绩链接无法打开"
        :description="error"
        action-text="去参加自测"
        @action="openExam"
      />
      <view
        v-else
        class="report-card"
      >
        <view class="report-eyebrow">
          莆仙话 · 公开自测成绩
        </view>
        <view class="report-score">
          {{ result.score }}<text>分</text>
        </view>
        <view class="report-level">
          {{ result.level }}
        </view>
        <view class="report-copy">
          答对 {{ result.correct }} / {{ result.total }} 题
        </view>
        <view class="report-note">
          此页仅显示本次练习成绩。正式证书请按编号查验。
        </view>
        <BaseButton
          size="small"
          variant="ghost"
          text="查验证书"
          @click="verify"
        />
        <BaseButton
          text="我也来测一测"
          @click="openExam"
        />
      </view>
    </view>
  </PageShell>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import PageShell from '@/components/PageShell.vue';
import { loadExamReport } from '@/services/exams';
import { openPage, ROUTES } from '@/services/navigation';

export default {
  components: {
    BaseButton, BaseLoading, EmptyState, PageShell,
  },
  data() { return { result: null, loading: true, error: '' }; },
  onLoad(query = {}) { this.load(query.id); },
  methods: {
    async load(id) {
      this.loading = true;
      this.error = '';
      try {
        const result = await loadExamReport(id);
        if (![result.score, result.correct, result.total].every(Number.isFinite)
          || typeof result.level !== 'string') throw new Error('公开成绩数据格式无效。');
        this.result = result;
      } catch (error) {
        this.error = error.message || '分享链接可能已撤回或过期。';
      } finally {
        this.loading = false;
      }
    },
    verify() { openPage(ROUTES.examCertificate); },
    openExam() { openPage(ROUTES.exams); },
  },
};
</script>

<style scoped>
.report-page {
  display: grid;
  gap: var(--space-4);
}
.report-card {
  display: grid;
  justify-items: center;
  gap: var(--space-3);
  padding: var(--space-5);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
  text-align: center;
}
.report-eyebrow {
  color: var(--accent-color);
  font-size: var(--font-size-xs);
  font-weight: 700;
  letter-spacing: .08em;
}
.report-score {
  color: var(--accent-color);
  font-size: 72rpx;
  font-weight: 900;
}
.report-score text {
  font-size: var(--font-size-md);
}
.report-level {
  font-size: var(--font-size-lg);
  font-weight: 800;
}
.report-copy,
.report-note {
  color: var(--text-secondary-color);
  line-height: 1.7;
}
.report-note {
  font-size: var(--font-size-sm);
}
</style>
