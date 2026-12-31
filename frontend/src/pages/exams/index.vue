<template>
  <PageShell title="方言水平自测">
    <view class="exam-page">
      <view
        v-if="!questions.length || result"
        class="exam-intro"
      >
        <view class="exam-title">
          听一听，试试你熟悉多少
        </view>
        <view class="exam-copy">
          莆仙话 · 20 道随机题，每题 5 分。自测成绩仅供练习参考。
        </view>
        <BaseButton
          class="certificate-entry"
          variant="ghost"
          text="查验证书"
          @click="openCertificate"
        />
      </view>

      <BaseLoading
        v-if="loading"
        text="正在准备试卷…"
      />
      <EmptyState
        v-else-if="error && !questions.length && !result"
        title="暂时无法打开自测"
        :description="error"
        action-text="重试"
        @action="load"
      />
      <template v-else-if="result">
        <view class="exam-result">
          <view class="result-kicker">
            本次自测成绩
          </view>
          <view class="result-score">
            {{ result.score }}<text>分</text>
          </view>
          <view class="result-level">
            {{ result.level }}
          </view>
          <view class="exam-copy">
            答对 {{ result.correct }} / {{ result.total }} 题。此结果不签发证书。
          </view>
        </view>
        <view class="exam-actions">
          <BaseButton
            v-if="shareId"
            toolbar
            icon="share"
            title="分享成绩"
            aria-label="分享成绩"
            :open-type="nativeMiniShare ? 'share' : ''"
            @click="shareResult"
          />
          <BaseButton
            v-if="shareId"
            variant="ghost"
            text="撤回成绩分享"
            :disabled="sharing"
            @click="confirmAction = 'revoke'"
          />
          <BaseButton
            v-else
            variant="ghost"
            text="生成成绩分享链接"
            :disabled="sharing"
            @click="enableShare"
          />
          <BaseButton
            variant="ghost"
            text="查看公开成绩页"
            :disabled="!shareId"
            @click="openReport"
          />
          <BaseButton
            variant="ghost"
            text="重新开始"
            :disabled="sharing"
            @click="confirmAction = 'restart'"
          />
        </view>
        <view
          v-if="confirmAction"
          class="exam-confirmation"
          role="group"
          :aria-label="confirmAction === 'revoke' ? '撤回成绩分享' : '重新开始自测'"
        >
          <text class="exam-copy">
            {{ confirmAction === 'revoke' ? '撤回后，已分享的成绩链接将无法打开。' : '重新开始会清除本机的当前试卷，并撤回已生成的成绩链接。' }}
          </text>
          <BaseButton
            variant="ghost"
            text="取消"
            @click="confirmAction = ''"
          />
          <BaseButton
            variant="danger"
            :text="confirmAction === 'revoke' ? '撤回分享' : '确认重新开始'"
            @click="applyConfirmation"
          />
        </view>
        <text
          v-if="error"
          class="exam-error"
        >
          {{ error }}
        </text>
        <text
          v-if="shareId"
          class="exam-note"
        >
          你可以随时撤回公开链接；页面只显示本次成绩。
        </text>
      </template>
      <template v-else-if="questions.length">
        <view class="exam-progress">
          <text>第 {{ currentIndex + 1 }} / {{ questions.length }} 题</text>
          <text>{{ answeredCount }} / {{ questions.length }} 已作答</text>
        </view>
        <view
          class="exam-track"
          role="progressbar"
          :aria-valuenow="answeredCount"
          :aria-valuemax="questions.length"
        >
          <view :style="{ width: progress }" />
        </view>
        <view
          v-for="(question, index) in questions"
          v-show="index === currentIndex"
          :key="question.id"
          class="question-card"
        >
          <view class="question-number">
            第 {{ index + 1 }} 题
          </view>
          <view class="question-text">
            {{ question.question }}
          </view>
          <BaseButton
            v-if="question.audio_url"
            class="audio-action"
            size="small"
            variant="ghost"
            :text="playingIndex === index ? '停止播放' : '播放题目音频'"
            @click="toggleAudio(question, index)"
          />
          <view class="option-list">
            <BaseButton
              v-for="(option, optionIndex) in question.options"
              :key="`${question.id}-${optionIndex}`"
              block
              :variant="answers[String(question.id)] === optionIndex ? 'primary' : 'ghost'"
              :aria-pressed="String(answers[String(question.id)] === optionIndex)"
              :disabled="submitting"
              shape="rectangle"
              :text="`${String.fromCharCode(65 + optionIndex)}. ${option}`"
              @click="choose(question, optionIndex)"
            />
          </view>
          <view class="question-nav">
            <BaseButton
              variant="ghost"
              text="上一题"
              :disabled="currentIndex === 0"
              @click="currentIndex -= 1"
            />
            <BaseButton
              v-if="currentIndex < questions.length - 1"
              variant="ghost"
              :text="answers[String(question.id)] === undefined ? '先跳过' : '下一题'"
              @click="currentIndex += 1"
            />
          </view>
        </view>
        <BaseButton
          v-if="firstMissing >= 0 && currentIndex === questions.length - 1"
          :text="'回到未答题 · 第 ' + (firstMissing + 1) + ' 题'"
          variant="ghost"
          @click="currentIndex = firstMissing"
        />
        <BaseButton
          v-if="currentIndex === questions.length - 1"
          block
          size="large"
          text="提交答案并查看成绩"
          :disabled="answeredCount !== questions.length || submitting"
          :loading="submitting"
          @click="submit"
        />
        <text
          v-if="error"
          class="exam-error"
        >
          {{ error }}
        </text>
        <text class="exam-note">
          考试凭据只保存在这台设备上，不会放进分享链接。
        </text>
      </template>
      <EmptyState
        v-else
        title="开始一次莆仙话自测"
        description="每份试卷随机抽取 20 道已开放题目。中途离开后，可在这台设备继续作答。"
        action-text="开始自测"
        @action="startNew"
      />
    </view>
  </PageShell>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import PageShell from '@/components/PageShell.vue';
import {
  clearExamAttempt,
  examReportMessage,
  readExamAnswers,
  readExamToken,
  resumeExam,
  saveExamAnswers,
  saveExamToken,
  setExamSharing,
  startExam,
  submitExam,
} from '@/services/exams';
import { openPage, ROUTES } from '@/services/navigation';
import { nativePageShareMessage } from '@/services/contentShare';
import * as platform from '@/services/platform';
import { sharePage, showWechatShareMenu, WECHAT_SHARE_IMAGE } from '@/services/pageShare';
import { currentProductName, productShareTitle } from '@/services/productProfile';

function hasNativeMiniShare() {
  return Boolean(
    ('canUseNativeMiniProgramShare' in platform && platform.canUseNativeMiniProgramShare?.())
    || ('isWechatMiniProgram' in platform && platform.isWechatMiniProgram?.())
    || ('isXhsMiniProgram' in platform && platform.isXhsMiniProgram?.()),
  );
}

export default {
  components: {
    BaseButton, BaseLoading, EmptyState, PageShell,
  },
  data() {
    return {
      token: '',
      questions: [],
      answers: {},
      result: null,
      shareId: '',
      expiresAt: '',
      currentIndex: 0,
      loading: true,
      submitting: false,
      sharing: false,
      confirmAction: '',
      error: '',
      audio: null,
      playingIndex: -1,
      active: true,
    };
  },
  computed: {
    nativeMiniShare() {
      return hasNativeMiniShare();
    },
    firstMissing() {
      return this.questions.findIndex(({ id }) => this.answers[String(id)] === undefined);
    },
    answeredCount() {
      return this.questions.filter(({ id }) => this.answers[String(id)] !== undefined).length;
    },
    progress() {
      return `${this.questions.length ? (100 * this.answeredCount) / this.questions.length : 0}%`;
    },
  },
  watch: { currentIndex() { this.stopAudio(); } },
  onLoad() {
    this.load();
  },
  onShow() {
    if (this.shareId && hasNativeMiniShare()) showWechatShareMenu();
  },
  onHide() {
    this.stopAudio();
    this.confirmAction = '';
  },
  onUnload() {
    this.active = false;
    this.stopAudio();
  },
  methods: {
    async load() {
      this.loading = true;
      this.error = '';
      const existingToken = readExamToken();
      try {
        let attempt = null;
        if (existingToken) {
          try {
            attempt = await resumeExam(existingToken);
          } catch (error) {
            if (error.statusCode !== 404) throw error;
            if (!this.active) return;
            clearExamAttempt();
          }
        }
        if (attempt) this.applyAttempt(attempt, false);
        else await this.begin();
      } catch (error) {
        if (this.active) {
          this.error = error.message || '试卷加载失败，请重试。';
          this.token = readExamToken();
        }
      } finally {
        if (this.active) this.loading = false;
      }
    },
    applyAttempt(attempt, resetAnswers) {
      this.token = attempt.token;
      saveExamToken(attempt.token);
      this.questions = attempt.questions;
      this.result = attempt.result;
      this.shareId = attempt.share_id;
      this.expiresAt = attempt.expires_at;
      const saved = resetAnswers ? {} : readExamAnswers(attempt.token);
      const valid = this.questions.filter(({ id, options }) => {
        const value = saved[String(id)];
        return Number.isInteger(value) && value >= 0 && value < options.length;
      });
      this.answers = Object.fromEntries(valid.map(({ id }) => [String(id), saved[String(id)]]));
      if (resetAnswers) saveExamAnswers(attempt.token, {});
      this.currentIndex = this.firstMissing < 0 ? 0 : this.firstMissing;
    },
    async begin() {
      this.error = '';
      const attempt = await startExam();
      if (!this.active) return;
      this.applyAttempt(attempt, true);
    },
    applyConfirmation() {
      const action = this.confirmAction;
      this.confirmAction = '';
      if (action === 'revoke') return this.revokeShare();
      if (action === 'restart') return this.startNew();
      return undefined;
    },
    async startNew() {
      this.loading = true;
      this.error = '';
      try {
        if (this.shareId) await setExamSharing(this.token, false);
        clearExamAttempt();
        this.token = '';
        this.questions = [];
        this.answers = {};
        this.result = null;
        this.shareId = '';
        await this.begin();
      } catch (error) {
        this.error = error.message || '暂时无法开始自测。';
      } finally {
        if (this.active) this.loading = false;
      }
    },
    choose(question, index) {
      if (this.result || !question?.options?.[index]) return;
      this.answers = { ...this.answers, [String(question.id)]: index };
      saveExamAnswers(this.token, this.answers);
    },
    async submit() {
      if (!this.token || this.answeredCount !== this.questions.length || this.submitting) return;
      this.stopAudio();
      this.submitting = true;
      this.error = '';
      try {
        this.result = await submitExam(this.token, this.answers);
        const attempt = await resumeExam(this.token);
        this.shareId = attempt.share_id;
      } catch (error) {
        this.error = error.message || '提交失败，请稍后重试。';
      } finally {
        this.submitting = false;
      }
    },
    async enableShare() {
      if (!this.result || this.sharing) return;
      this.sharing = true;
      this.error = '';
      try {
        this.shareId = await setExamSharing(this.token, true);
        if (hasNativeMiniShare()) showWechatShareMenu();
      } catch (error) {
        this.error = error.message || '暂时无法生成分享链接。';
      } finally {
        this.sharing = false;
      }
    },
    async revokeShare() {
      if (!this.shareId || this.sharing) return;
      this.sharing = true;
      this.error = '';
      try {
        this.shareId = await setExamSharing(this.token, false);
        if (hasNativeMiniShare() && typeof uni.hideShareMenu === 'function') {
          uni.hideShareMenu({ fail() {} });
        }
      } catch (error) {
        this.error = error.message || '撤回失败，请重试。';
      } finally {
        this.sharing = false;
      }
    },
    reportMessage() { return examReportMessage(this.shareId); },
    openReport() {
      if (this.shareId) openPage(ROUTES.examReport, { id: this.shareId });
    },
    openCertificate() { openPage(ROUTES.examCertificate); },
    async shareResult() {
      const message = this.reportMessage();
      if (!message) return;
      if (hasNativeMiniShare()) return;
      await sharePage(message, '成绩链接已复制');
    },
    toggleAudio(question, index) {
      if (!question.audio_url) return;
      if (this.playingIndex === index) {
        this.stopAudio();
        return;
      }
      this.stopAudio();
      if (typeof uni.createInnerAudioContext !== 'function') {
        this.error = '当前设备暂不支持播放题目音频。';
        return;
      }
      this.audio = uni.createInnerAudioContext();
      this.audio.src = question.audio_url;
      this.playingIndex = index;
      this.audio.onEnded(() => { this.playingIndex = -1; });
      this.audio.onError(() => {
        this.playingIndex = -1;
        this.error = '题目音频暂时无法播放。';
      });
      this.audio.play();
    },
    stopAudio() {
      if (this.audio) {
        this.audio.stop();
        this.audio.destroy();
        this.audio = null;
      }
      this.playingIndex = -1;
    },
  },
  // #ifdef MP-WEIXIN || MP-XHS || MP-QQ
  onShareAppMessage() {
    const message = this.reportMessage();
    return nativePageShareMessage({
      title: productShareTitle(message?.title || `自测莆仙话｜${currentProductName()}`),
      path: message?.path || ROUTES.exams,
      imageUrl: WECHAT_SHARE_IMAGE,
    });
  },
  // #endif
  // #ifdef MP-WEIXIN
  onShareTimeline() {
    const message = this.reportMessage();
    return {
      title: productShareTitle(message?.title || `自测莆仙话｜${currentProductName()}`),
      query: message?.query || '',
      imageUrl: WECHAT_SHARE_IMAGE,
    };
  },
  // #endif
};
</script>

<style scoped>
.exam-page {
  display: grid;
  gap: var(--space-4);
  padding-bottom: var(--space-6);
}
.exam-intro,
.question-card,
.exam-result {
  padding: var(--space-4);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
}
.result-kicker,
.question-number {
  color: var(--accent-color);
  font-size: var(--font-size-xs);
  font-weight: 700;
  letter-spacing: .08em;
}
.exam-title {
  margin-top: var(--space-2);
  font-size: var(--font-size-lg);
  font-weight: 800;
}
.exam-copy,
.exam-note {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
  line-height: 1.7;
}
.exam-progress,
.question-nav {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
  color: var(--text-secondary-color);
}
.question-text {
  margin: var(--space-3) 0;
  font-size: var(--font-size-lg);
  font-weight: 700;
  line-height: 1.7;
}
.option-list,
.exam-actions,
.exam-confirmation {
  display: grid;
  gap: var(--space-2);
  margin-top: var(--space-3);
}
.exam-confirmation {
  padding: var(--space-3);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-color);
}
.exam-track {
  background: var(--surface-subtle-color);
  height: 6px;
  border-radius: var(--radius-pill);
  overflow: hidden;
}
.exam-track > view { background: var(--accent-color); height: 100%; }
.option-list :deep(.t-button) {
  height: auto;
  min-height: 44px;
  padding-block: var(--space-2);
  white-space: normal;
  text-align: start;
}
.question-nav {
  margin-top: var(--space-3);
}
.exam-result {
  display: grid;
  justify-items: center;
  gap: var(--space-2);
  text-align: center;
}
.result-score {
  color: var(--accent-color);
  font-size: 64rpx;
  font-weight: 900;
}
.result-score text {
  font-size: var(--font-size-md);
}
.result-level {
  font-size: var(--font-size-lg);
  font-weight: 800;
}
.exam-error {
  color: var(--danger-color);
  font-size: var(--font-size-sm);
}
</style>
