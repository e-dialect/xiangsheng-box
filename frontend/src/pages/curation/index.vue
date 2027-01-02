<template>
  <PageShell
    title="整理工作台"
    :lower-threshold="300"
    :restore-scroll-top="restoreScrollTop"
    @scroll="rememberPosition"
    @scrolltolower="appendPage"
  >
    <template #before>
      <view
        v-if="pendingDecision"
        class="undo-bar"
        role="status"
        aria-live="polite"
      >
        <view class="undo-copy">
          <view class="undo-title">
            {{ pendingDecision.title }}
          </view>
          {{ pendingDecision.label }} · 3 秒内可取消，提交后不可撤销
        </view>
        <BaseButton
          size="small"
          text="撤销"
          @click="undo"
        />
      </view>
    </template>
    <view class="workbench-intro">
      <view class="intro-copy">
        先查看材料，再记录决定和依据。
      </view>
      <view
        v-if="scopeLabels.length"
        class="scope-list"
        aria-label="当前授权范围"
      >
        <view
          v-for="scope in scopeLabels"
          :key="scope"
          class="scope-chip"
        >
          <view
            class="scope-mark"
            aria-hidden="true"
          />
          <text>{{ scope }}</text>
        </view>
      </view>
      <!-- #ifdef H5 -->
      <view
        v-if="adminLinks.length"
        class="scope-list"
        aria-label="管理入口"
      >
        <BaseButton
          v-for="item in adminLinks"
          :key="item.path"
          size="small"
          variant="ghost"
          :text="item.label"
          @click="openAdmin(item)"
        />
      </view>
      <!-- #endif -->
    </view>

    <template v-if="summary || (loading && dialects.length)">
      <view
        class="workbench-filters"
        role="group"
        aria-label="筛选待办类型"
      >
        <BaseButton
          v-for="item in kindOptions"
          :key="item.kind"
          size="small"
          :variant="taskKind === item.kind ? 'primary' : 'light'"
          :disabled="loading || busy"
          :text="item.label"
          :aria-pressed="String(taskKind === item.kind)"
          @click="selectKind(item.kind)"
        />
      </view>
      <view
        class="workbench-filters"
        role="group"
        aria-label="筛选待办状态"
      >
        <BaseButton
          v-for="item in stateOptions"
          :key="item.value"
          size="small"
          :variant="queueState === item.value ? 'primary' : 'light'"
          :disabled="loading || busy"
          :text="item.label"
          :aria-pressed="String(queueState === item.value)"
          @click="selectState(item.value)"
        />
        <BaseButton
          size="small"
          variant="ghost"
          text="刷新待办"
          :disabled="loading || busy"
          @click="refreshTasks"
        />
      </view>
      <DialectTreeFilterBar
        :dialects="taskDialects"
        :model-value="activePrefix"
        label="按方言筛选待办"
        @update:model-value="selectPrefix"
      />
    </template>
    <BaseLoading
      v-if="loading"
      text="正在整理你的待办…"
    />
    <EmptyState
      v-else-if="error"
      title="工作台暂时没有加载出来"
      :description="error"
      action-text="重新加载"
      @action="load"
    />
    <EmptyState
      v-else-if="!visibleTasks.length && !nextCursor"
      :title="activePrefix ? '这个方言范围暂无待办' : '当前类型暂无待办'"
    />
    <view
      v-else
      class="worklist"
    >
      <view class="section-heading">
        <view>
          <view class="section-title">
            待办清单
          </view>
        </view>
        <view
          class="queue-count"
          :aria-label="`已加载 ${visibleTasks.length} 项待办`"
        >
          已加载 {{ visibleTasks.length }} 项
        </view>
      </view>
      <EmptyState
        v-if="!visibleTasks.length"
        title="已加载的待办没有符合这个筛选的项目"
      />

      <view
        v-for="task in visibleTasks"
        :key="taskKey(task)"
        :class="[
          'task-card',
          'task',
          { selected: selectedKey === taskKey(task) || narrowingKey === taskKey(task) },
        ]"
      >
        <TaskReview
          v-if="hasReviewDetails(task)"
          :kind-label="kindLabel(task.kind)"
          :expanded="isOpen(task)"
          :playing="referenceKey === taskKey(task)"
          :task="task"
          :reviewable="decisionOptions(task).length > 0"
          :busy="busy"
          @toggle="toggleDetails(task)"
          @listen="listenReference(task)"
          @material="openMaterial(task)"
          @correct="openCorrection(task)"
          @open="openSuggestedEntry"
        />
        <UniversalLexiconRow v-else>
          <view class="task-head-main">
            <view class="task-kind">
              {{ kindLabel(task.kind) }}
            </view>
            <view class="task-title">
              {{ task.title }}
            </view>
          </view>
          <template #actions>
            <DialectLabel
              v-if="task.dialect"
              :dialect="task.dialect"
              mode="card"
            />
          </template>
          <template #summary>
            <view class="task-summary">
              {{ task.summary }}
            </view>
          </template>
        </UniversalLexiconRow>
        <!-- #ifdef MP-WEIXIN || MP-QQ || MP-XHS -->
        <view
          v-if="task.kind === 'recording_link'"
          class="task-summary"
        >
          涉及多表拆分或分歧仲裁，请在电脑端管理后台处理。
        </view>
        <!-- #endif -->
        <BaseButton
          v-if="reviewableAudio(task)"
          size="small"
          :text="playingKey === taskKey(task) ? '停止试听' : '试听录音'"
          :disabled="busy"
          @click="listen(task)"
        />
        <BaseButton
          v-if="task.target_type === 'recording'"
          :disabled="busy"
          size="small"
          variant="ghost"
          text="查看材料与详情"
          @click="openMaterial(task)"
        />

        <view
          v-if="reviewableAudio(task) && !needsReplay(task)"
          class="quick-actions"
        >
          <BaseButton
            v-if="task.actions.includes('published')"
            size="small"
            variant="ghost"
            text="通过并发布"
            :disabled="busy || !!selectedKey || !!narrowingKey"
            @click="schedule(task, 'published', '经人工核对，同意公开此录音', '通过并发布')"
          />
          <template v-if="task.actions.includes('rejected')">
            <BaseButton
              v-for="preset in rejectionReasons"
              :key="preset.label"
              size="small"
              variant="danger-ghost"
              :text="preset.label"
              :disabled="busy || !!selectedKey || !!narrowingKey"
              @click="schedule(task, 'rejected', preset.reason, preset.label)"
            />
          </template>
        </view>
        <view
          v-if="needsReplay(task)"
          class="decision-label"
        >
          录音已更新，请重新试听完整录音后再处理。
        </view>
        <view
          v-else-if="isOpen(task) && decisionOptions(task).length"
          class="decision-label"
        >
          {{ reviewableAudio(task) ? '如需自填依据或细分口音' : '选择处理结果' }}
        </view>
        <view
          v-if="isOpen(task) && !needsReplay(task) && decisionOptions(task).length"
          class="task-actions"
        >
          <BaseButton
            v-for="action in decisionOptions(task)"
            :key="action"
            size="small"
            :variant="actionVariant(task, action)"
            :disabled="busy"
            :aria-label="`${kindLabel(task.kind)}：${actionLabel(action)}`"
            :text="actionLabel(action)"
            @click="choose(task, action)"
          />
          <BaseButton
            v-if="canNarrowRecordingTask(task)"
            size="small"
            :variant="narrowingKey === taskKey(task) ? 'primary' : 'ghost'"
            :expanded="narrowingKey === taskKey(task)"
            :disabled="busy"
            :aria-label="`${kindLabel(task.kind)}：缩小口音归属`"
            text="缩小口音归属"
            @click="toggleNarrowTask(task)"
          />
        </view>

        <view
          v-if="narrowingKey === taskKey(task)"
          class="decision-panel"
          aria-live="polite"
        >
          <view class="decision-eyebrow">
            卡片内细分口音归属
          </view>
          <view class="decision-title">
            缩小口音归属
          </view>
          <view class="decision-copy">
            点选更精确的下级乡镇或片区口音，更新后可继续在当前卡片直接审核。
          </view>
          <view
            class="preset-reasons"
            role="group"
            aria-label="工作台下级口音选择"
          >
            <BaseButton
              v-for="dialect in quickChildDialectsFor(task)"
              :key="dialect.id"
              size="small"
              :variant="String(narrowDialectId) === String(dialect.id) ? 'primary' : 'light'"
              :disabled="busy"
              :text="subDialectLabel(dialect)"
              @click="chooseNarrowDialect(task, dialect.id)"
            />
            <BaseButton
              v-if="childDialectsFor(task).length > quickChildDialectsFor(task).length"
              size="small"
              variant="ghost"
              :disabled="busy"
              text="更多下级口音…"
              @click="narrowPickerVisible = true"
            />
          </view>
          <BaseField
            v-model="narrowReason"
            :name="`narrow-reason-${task.kind}-${task.id}`"
            label="细分依据说明"
            required
            :maxlength="240"
            placeholder="至少 4 个字说明口音细分依据"
            :error="narrowError"
            :disabled="busy"
            @change="narrowError = ''"
          />
          <view class="confirm-row">
            <BaseButton
              size="small"
              variant="ghost"
              :disabled="busy"
              text="收起"
              @click="cancelNarrow"
            />
            <BaseButton
              size="small"
              variant="primary"
              :loading="submittingKey === `${taskKey(task)}-narrow`"
              :disabled="busy || !narrowDialectId || narrowReason.trim().length < 4"
              text="确认缩小口音归属"
              @click="submitNarrowTask(task)"
            />
          </view>
          <DialectSelector
            v-if="childDialectsFor(task).length > quickChildDialectsFor(task).length"
            v-model:visible="narrowPickerVisible"
            :value="narrowDialectId"
            :dialects="childDialectsFor(task)"
            :owner-scope="ownerScope"
            title="选择更细口音归属"
            @change="onNarrowPickerChange(task, $event)"
          />
        </view>

        <view
          v-if="selectedKey === taskKey(task)"
          class="decision-panel"
          aria-live="polite"
        >
          <view class="decision-eyebrow">
            准备记录这项判断
          </view>
          <view class="decision-title">
            {{ actionLabel(selectedAction) }}
          </view>
          <view class="decision-copy">
            {{ actionDescription(selectedAction, task) }}
          </view>
          <view
            v-if="selectedAction === 'revised'"
            class="sense-editor"
          >
            <view
              v-for="(item, index) in revisedSenses"
              :key="index"
              class="sense-field"
            >
              <BaseField
                v-model="revisedSenses[index]"
                :name="`sense-${task.id}-${index}`"
                :label="`义项 ${index + 1}`"
                type="textarea"
                required
                autosize
                :disabled="busy"
                :maxlength="2000"
              />
            </view>
            <view
              v-if="revisionError"
              role="status"
              class="decision-copy"
            >
              {{ revisionError }}
            </view>
          </view>
          <view
            v-if="presetReasonsFor(task, selectedAction).length"
            class="preset-reasons"
            role="group"
            aria-label="快捷理由"
          >
            <BaseButton
              v-for="preset in presetReasonsFor(task, selectedAction)"
              :key="preset"
              size="small"
              :variant="reason === preset ? 'primary' : 'light'"
              :disabled="busy"
              :text="preset"
              @click="applyPresetReason(preset)"
            />
          </view>
          <BaseField
            v-model="reason"
            :name="`reason-${task.kind}-${task.id}`"
            type="textarea"
            label="判断依据"
            required
            :maxlength="500"
            placeholder="写下可复核的资料、地区经验或保留意见，至少 4 个字"
            :error="reasonError"
            @change="reasonError = ''"
          />
          <view class="confirm-row">
            <BaseButton
              size="small"
              variant="ghost"
              :disabled="busy"
              text="暂不处理"
              @click="cancel"
            />
            <BaseButton
              size="small"
              :variant="selectedAction === 'rejected' ? 'danger' : 'primary'"
              :loading="submittingKey === `${taskKey(task)}-${selectedAction}`"
              :disabled="busy || !!revisionError"
              :text="`确认${actionLabel(selectedAction)}`"
              @click="submit(task)"
            />
          </view>
        </view>
      </view>
      <BaseButton
        v-if="nextCursor"
        block
        variant="ghost"
        :loading="appending"
        :text="pageFailed ? '加载失败，重试下一页' : '加载更多待办'"
        @click="appendPage"
      />
    </view>
  </PageShell>
</template>

<script>
import UniversalLexiconRow from '@/components/lexicon/UniversalLexiconRow.vue';
// #ifdef H5
import { BASE_URL } from '@/const/urls';
// #endif
import BaseButton from '@/components/BaseButton.vue';
import BaseField from '@/components/BaseField.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import DialectLabel from '@/components/DialectLabel.vue';
import DialectSelector from '@/components/DialectSelector.vue';
import DialectTreeFilterBar from '@/components/DialectTreeFilterBar.vue';
import EmptyState from '@/components/EmptyState.vue';
import PageShell from '@/components/PageShell.vue';
import { resolveChildDialects } from '@/components/details/RecordingCuratorBar.vue';
import { createReviewPlayer, reviewableAudio } from '@/services/curationAudio';
import {
  decisionOptions, hasReviewDetails, reviewIdentity, senseListError,
} from '@/services/curationReview';
import TaskReview from '@/components/curation/TaskReview.vue';
import audioPlayer from '@/services/audioPlayer';
import { CAPABILITIES, ensureCapability } from '@/services/capabilities';
import * as entryRecordingApi from '@/services/entryRecording';
import { notify, notifySuccess } from '@/services/feedback';
import { listAllDialects } from '@/services/guantou';
import { openPage, ROUTES } from '@/services/navigation';
import { PRODUCT_EVENTS, trackProductEvent } from '@/services/productAnalytics';
import { dialectCardLabel, naturalDialectName } from '@/utils/dialectTree';
import { matchesDialect } from '@/utils/dialectTreeAggregation';

const QUEUE_KINDS = [
  { kind: 'recording', count: 'recordings', label: '录音' },
  { kind: 'entry', count: 'entries', label: '词条' },
  { kind: 'sense', count: 'senses', label: '义项' },
  { kind: 'pronunciation', count: 'pronunciations', label: '地区读音' },
  { kind: 'recording_link', count: 'recording_links', label: '录音关联' },
  { kind: 'legacy_candidate', count: 'legacy_candidates', label: '词条整理建议' },
];

const LABELS = {
  accepted: '采纳',
  revised: '修订后采纳',
  published: '发布',
  reviewed: '核对通过',
  disputed: '保留争议',
  rejected: '退回',
};

const ACTION_DESCRIPTIONS = {
  accepted: '关联会进入可用状态，本次判断依据会保留在整理记录中。',
  published: '资料会进入公开可用状态，本次判断依据会保留在整理记录中。',
  reviewed: '资料会标记为已核对，本次判断依据会保留在整理记录中。',
  disputed: '资料会继续保留为争议状态，等待更多证据后再作结论。',
  rejected: '资料会退出当前公开流程；退回原因会保留，方便贡献者理解和补充。',
};

const PRESET_REASONS_BY_KIND = Object.freeze({
  pronunciation: {
    reviewed: ['读音与当地一致', '记音与调值核对无误', '声韵调符合当地口音'],
    disputed: ['记音或调值待核', '口音归属需细分', '存在文白异读待补证'],
    rejected: ['记音或调值待核', '口音归属与标音不符', '记音格式有误请重填'],
  },
  recording_link: {
    accepted: ['关联词条准确', '录音与词义匹配无误', '例句用词对应准确'],
    disputed: ['存在竞争解释待核', '词义归属仍需补证', '口音归属需细分'],
    rejected: ['关联词条不匹配', '录音读音与该词不符', '所选义项与原话不符'],
  },
  entry: {
    reviewed: ['词义核对无误', '写法与当地用法一致', '本字与释义核对准确'],
    disputed: ['释义与词面不符', '口音归属需细分', '多地用法有分歧待核'],
    rejected: ['释义与词面不符', '资料不足暂不收录'],
  },
  sense: {
    reviewed: ['词义核对无误', '义项概括与例证一致', '用法说明核对准确'],
    disputed: ['释义与词面不符', '义项边界需再核实', '口音归属需细分'],
    rejected: ['释义与词面不符', '与现有义项重复'],
  },
  recording: {
    published: ['经人工核对，同意公开此录音', '发音清晰且口音归属准确'],
    disputed: ['口音归属需细分', '读音与词义关系待补证'],
    rejected: ['录音不清晰，请重新录制', '地区与录音不符，请核对地区后重新提交', '请补充发声人的同意来源后重新提交'],
  },
});

export default {
  components: {
    UniversalLexiconRow,
    TaskReview,
    BaseButton,
    BaseField,
    BaseLoading,
    DialectLabel,
    DialectSelector,
    DialectTreeFilterBar,
    EmptyState,
    PageShell,
  },
  mixins: [reviewIdentity],
  data() {
    return {
      summary: null,
      tasks: [],
      nextCursor: null,
      prefetchBuffer: null,
      appending: false,
      pageFailed: false,
      playingKey: '',
      expandedKeys: [],
      restoreScrollTop: 0,
      referenceKey: '',
      replayRequired: [],
      pendingDecision: null,
      rejectionReasons: [
        { label: '退回 · 听不清', reason: '录音不清晰，请重新录制' },
        { label: '退回 · 地区有误', reason: '地区与录音不符，请核对地区后重新提交' },
        { label: '退回 · 缺少授权', reason: '请补充发声人的同意来源后重新提交' },
      ],
      taskKind: '',
      activePrefix: '',
      queueState: '',
      stateOptions: [
        { value: '', label: '全部状态' },
        { value: 'draft', label: '待初审' },
        { value: 'disputed', label: '有分歧' },
      ],
      loading: true,
      error: '',
      selectedKey: '',
      selectedAction: '',
      revisedSenses: [],
      reason: '',
      reasonError: '',
      dialects: [],
      narrowingKey: '',
      narrowDialectId: '',
      narrowReason: '',
      narrowError: '',
      narrowPickerVisible: false,
      submittingKey: '',
    };
  },
  computed: {
    busy() { return Boolean(this.submittingKey || this.pendingDecision); },
    revisionError() {
      return this.selectedAction === 'revised' ? senseListError(this.revisedSenses) : '';
    },
    ownerScope() {
      return (typeof uni !== 'undefined' && uni.getStorageSync?.('id')) || 'curator';
    },
    kindOptions() {
      return [{ kind: '', label: '全部类型' }, ...QUEUE_KINDS.filter(({ kind, count }) => (
        kind === this.taskKind || this.summary?.pending?.[count] > 0
      ))];
    },
    taskDialects() {
      if (this.dialects.length) return this.dialects;
      return this.tasks.map((task) => task.dialect).filter(Boolean);
    },
    visibleTasks() {
      return this.tasks.filter((task) => matchesDialect(task.dialect, this.activePrefix));
    },
    // #ifdef H5
    adminLinks() {
      const links = this.summary?.admin_links;
      return Array.isArray(links)
        ? links.filter((link) => /^\/admin\/(?:[a-z0-9_-]+\/)*$/u.test(link?.path))
        : [];
    },
    // #endif
    scopeLabels() {
      const labels = (this.summary?.grants || []).map((grant) => (
        grant.role === 'lexical_curator'
          ? '词条整理'
          : `地区整理 · ${grant.dialect?.name || '指定范围'}`
      ));
      if (!labels.length && this.summary) return ['站点审核范围'];
      return labels.filter((label, index) => labels.indexOf(label) === index);
    },
  },
  onLoad(options = {}) {
    const requested = String(options.queue || options.kind || '').trim();
    if (QUEUE_KINDS.some((item) => item.kind === requested)) {
      this.taskKind = requested;
    }
    this.load();
  },
  onShow() {
    if (!this.checkSession()) return;
    this.away = false;
    const top = this.workbenchTop;
    if (top) this.$nextTick(() => { this.restoreScrollTop = top; });
  },
  onHide() {
    this.away = true;
    this.restoreScrollTop = 0;
    this.pauseReview();
  },
  mounted() {
    // #ifdef H5
    document.addEventListener('visibilitychange', this.visibilityChanged);
    // #endif
  },
  beforeUnmount() {
    this.clearReview();
    // #ifdef H5
    this.stopWatchingAdmin();
    document.removeEventListener('visibilitychange', this.visibilityChanged);
    // #endif
  },
  methods: {
    rememberPosition({ scrollTop }) {
      if (!this.away) this.workbenchTop = scrollTop;
    },
    reviewableAudio,
    decisionOptions,
    hasReviewDetails,
    isOpen(task) {
      return !hasReviewDetails(task) || this.expandedKeys.includes(this.taskKey(task));
    },
    toggleDetails(task) {
      if (this.busy || !this.checkSession() || !hasReviewDetails(task)) return;
      const key = this.taskKey(task);
      if (this.selectedKey === key) {
        notify({ title: '请先提交或取消正在编辑的决定' });
        return;
      }
      if (this.referenceKey === key) this.stopReference();
      this.expandedKeys = this.isOpen(task)
        ? this.expandedKeys.filter((id) => id !== key) : [...this.expandedKeys, key];
    },
    stopReference() {
      if (this.referenceKey) audioPlayer.stop(`review-${this.referenceKey}`);
      this.referenceKey = '';
      this.unsubscribeReference?.();
      this.unsubscribeReference = null;
    },
    listenReference(task) {
      const recordingId = task.review?.recording_id;
      if (this.busy || !this.isOpen(task) || !recordingId || !this.checkSession()) return;
      const key = this.taskKey(task);
      const active = key === this.referenceKey;
      this.stopReference();
      if (active) return;
      this.player?.stop();
      const id = `review-${key}`;
      this.unsubscribeReference = audioPlayer.subscribe(({ uid }) => {
        this.referenceKey = uid === id ? key : '';
      });
      audioPlayer.togglePlay(id, { recordingId }, () => {
        notify({ title: '录音暂不可用，请刷新后再试' });
      }, { shared: true });
    },
    upcomingTasksAfter(startIndex = 0) {
      const following = this.visibleTasks.slice(Math.max(0, startIndex));
      const buffered = entryRecordingApi.pageResults(this.prefetchBuffer)
        .filter((row) => matchesDialect(row.dialect, this.activePrefix));
      return following.concat(buffered);
    },
    needsReplay(task) {
      return task.kind === 'recording' && this.replayRequired.includes(task.id);
    },
    reloadChangedRecording(task) {
      if (!this.needsReplay(task)) this.replayRequired.push(task.id);
      notify({ title: '录音已更新，请重新试听后处理' });
      return this.load();
    },
    listen(task) {
      if (this.busy || !this.checkSession()) return;
      this.stopReference();
      this.player ||= createReviewPlayer(
        (row) => { this.playingKey = row ? this.taskKey(row) : ''; },
        (title) => notify({ title }),
        (row) => {
          this.replayRequired = this.replayRequired.filter((id) => id !== row.id);
        },
      );
      const upcoming = this.upcomingTasksAfter(this.visibleTasks.indexOf(task) + 1);
      this.player.toggle(task, upcoming, this.queueValid);
    },
    undo() {
      clearTimeout(this.submitTimer);
      this.pendingDecision = null;
    },
    pauseReview() {
      this.undo();
      this.stopReference();
      this.player?.clear();
    },
    schedule(task, status, reason, label) {
      if (this.busy || this.selectedKey || this.narrowingKey || !this.checkSession()
        || this.needsReplay(task) || !reviewableAudio(task)
        || !task.actions.includes(status)) return;
      this.player?.stop();
      this.pendingDecision = { title: task.title, label };
      this.submitTimer = setTimeout(() => {
        this.pendingDecision = null;
        if (!this.checkSession()) return;
        this.choose(task, status);
        this.reason = reason;
        this.submit(task);
      }, 3000);
    },
    checkSession() {
      if (!this.queueValid || this.queueValid()) return true;
      this.clearReview();
      this.sessionChanged();
      return false;
    },
    sessionChanged(renewed = false) {
      if (renewed) {
        this.load();
        return;
      }
      this.replayRequired = [];
      this.taskKind = '';
      this.activePrefix = '';
      this.queueState = '';
      this.error = '账号已变更，请重新加载';
      this.loading = false;
    },
    resetReview() {
      this.pauseReview();
      this.queueValid = null;
      this.summary = null;
      this.tasks = [];
      this.expandedKeys = [];
      this.workbenchTop = 0;
      this.restoreScrollTop = 0;
      this.nextCursor = null;
      this.prefetchBuffer = null;
      this.prefetchRequest = null;
      this.resolvedKeys = new Set();
      this.appending = false;
      this.pageFailed = false;
      this.submittingKey = '';
      this.dialects = [];
      this.cancel();
      this.cancelNarrow();
    },
    // #ifdef H5
    visibilityChanged() {
      if (document.hidden) this.pauseReview();
    },
    openAdmin(item) {
      if (this.adminLinks.includes(item)) {
        window.addEventListener('focus', this.refreshAdminLinks);
        document.addEventListener('visibilitychange', this.refreshAdminLinks);
        window.open(BASE_URL.replace(/\/$/u, '') + item.path, '_blank', 'noopener,noreferrer');
      }
    },
    stopWatchingAdmin() {
      window.removeEventListener('focus', this.refreshAdminLinks);
      document.removeEventListener('visibilitychange', this.refreshAdminLinks);
    },
    async refreshAdminLinks() {
      // Returning from Django must not discard the decision being edited here.
      if (document.hidden) return;
      this.stopWatchingAdmin();
      const current = this.summary;
      if (!current || this.loading) return;
      const fresh = await entryRecordingApi.getCurationSummary().catch(() => null);
      if (this.summary === current) {
        this.summary = { ...current, admin_links: fresh?.admin_links || [] };
      }
    },
    // #endif
    canChangeFilter() {
      if (this.loading || this.busy || !this.checkSession()) return false;
      if (!this.selectedKey && !this.narrowingKey) return true;
      notify({ title: '请先提交或取消正在编辑的决定' });
      return false;
    },
    selectKind(kind) {
      if (kind === this.taskKind || !this.canChangeFilter()) return null;
      this.taskKind = kind;
      return this.load();
    },
    selectPrefix(code) {
      if (code === this.activePrefix || !this.canChangeFilter()) return null;
      this.activePrefix = code;
      return this.load(true);
    },
    selectState(state) {
      if (state === this.queueState || !this.canChangeFilter()) return null;
      this.queueState = state;
      return this.load();
    },
    refreshTasks() {
      return this.canChangeFilter() ? this.load() : null;
    },
    openSuggestedEntry(id) {
      if (!this.busy && this.checkSession()) openPage(ROUTES.entryDetail, { id });
    },
    openCorrection(task) {
      if (!this.checkSession() || this.busy || !task.review?.entry_id) return;
      openPage(ROUTES.record, {
        tab: 'correct',
        entry_id: task.review.entry_id,
        ...(task.kind === 'sense' ? { sense_id: task.id } : {}),
      });
    },
    openMaterial(task) {
      if (!this.checkSession() || this.busy) return;
      const id = task.target_type === 'entry' ? task.id : task.review?.entry_id;
      if (id) {
        openPage(ROUTES.entryReview, { entry_id: id });
      } else if (task.target_type === 'recording') {
        openPage(ROUTES.recordingDetail, { id: task.id });
      }
    },
    taskKey(task) { return `${task.kind}-${task.id}`; },
    kindLabel(kind) {
      return ({
        legacy_candidate: '词条整理建议',
        entry: '词条',
        sense: '义项',
        recording: '录音',
        pronunciation: '地区读音',
        recording_link: '录音关联',
      })[kind] || '待整理资料';
    },
    actionLabel(action) { return LABELS[action] || action; },
    actionDescription(action, task = {}) {
      if (task.kind === 'legacy_candidate') {
        if (action === 'rejected') return '退回这条建议，保留现有词条和义项。';
        if (action === 'revised') return '只修订各义项的释义，保留原编号和例句对应。确认后按下方内容写入。';
        return task.suggestion.impact;
      }
      if (task.kind === 'pronunciation') {
        return {
          reviewed: '把这一条地区读音标为已整理。不会修改标音或公开录音。',
          disputed: '保留这条读音，注明仍需核实的地方，等待补证。',
          rejected: '不采用这条读音。保留处理依据，不删除词条或其他读音。',
        }[action];
      }
      return ACTION_DESCRIPTIONS[action] || '处理结果和判断依据会一起保留在整理记录中。';
    },
    actionVariant(task, action) {
      const selected = this.selectedKey === this.taskKey(task) && this.selectedAction === action;
      if (action === 'rejected') return selected ? 'danger' : 'danger-ghost';
      return selected ? 'primary' : 'ghost';
    },
    presetReasonsFor(task, action) {
      return PRESET_REASONS_BY_KIND[task?.kind]?.[action] || [];
    },
    applyPresetReason(preset) {
      if (this.busy) return;
      this.reason = preset;
      this.reasonError = '';
    },
    choose(task, action) {
      if (this.busy || !this.isOpen(task) || this.needsReplay(task)
        || !decisionOptions(task).includes(action)) return;
      if (this.selectedAction === 'revised') {
        notify({ title: '请先确认或取消正在修订的义项' });
        return;
      }
      this.cancelNarrow();
      this.revisedSenses = action === 'revised' ? [...task.suggestion.proposed_senses] : [];
      this.selectedKey = this.taskKey(task);
      this.selectedAction = action;
      this.reason = '';
      this.reasonError = '';
    },
    cancel() {
      if (this.busy) return;
      this.selectedKey = '';
      this.selectedAction = '';
      this.revisedSenses = [];
      this.reason = '';
      this.reasonError = '';
    },
    childDialectsFor(task) {
      if (!task?.dialect?.id || !this.dialects.length) return [];
      return resolveChildDialects(this.dialects, task.dialect);
    },
    quickChildDialectsFor(task) {
      return this.childDialectsFor(task).slice(0, 8);
    },
    canNarrowRecordingTask(task) {
      return Boolean(
        task?.kind === 'recording'
        && task.target_type === 'recording'
        && task.revision
        && !this.needsReplay(task)
        && this.childDialectsFor(task).length > 0,
      );
    },
    subDialectLabel(dialect) {
      return naturalDialectName(dialect?.name) || dialectCardLabel(dialect, this.dialects);
    },
    toggleNarrowTask(task) {
      if (this.busy || this.selectedAction === 'revised'
        || !this.canNarrowRecordingTask(task)) return;
      const key = this.taskKey(task);
      if (this.narrowingKey === key) {
        this.cancelNarrow();
        return;
      }
      this.cancel();
      this.narrowingKey = key;
      this.narrowError = '';
      const children = this.childDialectsFor(task);
      if (children.length) this.chooseNarrowDialect(task, children[0].id);
    },
    chooseNarrowDialect(task, dialectId) {
      if (this.busy) return;
      this.narrowDialectId = dialectId;
      this.narrowError = '';
      const target = this.childDialectsFor(task)
        .find((item) => String(item.id) === String(dialectId));
      const label = target ? this.subDialectLabel(target) : '下级口音';
      this.narrowReason = `经本地听辨核对，口音归属细分为${label}`;
    },
    onNarrowPickerChange(task, { value } = {}) {
      if (value) this.chooseNarrowDialect(task, value);
    },
    cancelNarrow() {
      if (this.busy) return;
      this.narrowingKey = '';
      this.narrowDialectId = '';
      this.narrowReason = '';
      this.narrowError = '';
      this.narrowPickerVisible = false;
    },
    async submitNarrowTask(task) {
      if (this.busy || this.needsReplay(task) || !this.checkSession()
        || this.narrowingKey !== this.taskKey(task)) return;
      const valid = this.reviewGuard();
      const reason = this.narrowReason.trim();
      if (!this.narrowDialectId || reason.length < 4) {
        this.narrowError = '请写下至少 4 个字的细分依据';
        return;
      }
      if (!task.revision) {
        notify({ title: '缺少录音版本，请刷新后重新试听' });
        return;
      }
      const key = this.taskKey(task);
      const selectedDialect = this.childDialectsFor(task)
        .find((item) => String(item.id) === String(this.narrowDialectId));
      this.submittingKey = `${key}-narrow`;
      try {
        const actionRecord = await entryRecordingApi.createCurationAction({
          action_type: 'narrow_scope',
          target_type: 'recording',
          target_id: task.id,
          reason,
          changes: {
            dialect_id: Number(this.narrowDialectId),
            revision: task.revision,
          },
        });
        if (!valid()) return;
        // GET can detect a replacement, but cannot authorize the next decision.
        const receipt = actionRecord?.recording_receipt;
        const fresh = await entryRecordingApi.getRecording(task.id).catch(() => null);
        if (!valid()) return;
        if (!receipt?.revision || receipt.id !== task.id || receipt.media_id !== task.media_id
          || fresh?.id !== task.id || fresh.status !== 'draft'
          || fresh.updated_at !== receipt.revision || fresh.media_id !== receipt.media_id) {
          await this.reloadChangedRecording(task);
          return;
        }
        const nextDialect = actionRecord?.after_snapshot?.usage_dialect || selectedDialect;
        this.tasks = this.tasks.map((item) => (
          this.taskKey(item) === key
            ? { ...item, dialect: nextDialect, revision: receipt.revision }
            : item
        ));
        this.submittingKey = '';
        this.cancelNarrow();
        notifySuccess('已更新为更精细的口音归属');
      } catch (error) {
        if (!valid()) return;
        if ([401, 403].includes(error?.statusCode)) {
          this.clearReview();
          this.error = '整理权限已变化，请重新加载';
        } else if (error?.statusCode === 400 && error.data?.['changes.revision']) {
          await this.reloadChangedRecording(task);
          return;
        } else {
          notify({ title: error?.message || '口音归属更新失败，请重试' });
        }
      } finally {
        if (valid()) this.submittingKey = '';
      }
    },
    decrementSummaryPending(kind) {
      const meta = QUEUE_KINDS.find((item) => item.kind === kind);
      const countKey = meta?.count;
      const current = countKey && this.summary?.pending?.[countKey];
      if (!Number.isFinite(current) || current <= 0) return;
      this.summary = {
        ...this.summary,
        pending: {
          ...this.summary.pending,
          [countKey]: current - 1,
        },
      };
    },
    queueParams(cursor) {
      return {
        limit: 12,
        ...(this.taskKind ? { kind: this.taskKind } : {}),
        ...(this.activePrefix ? { dialect_prefix: this.activePrefix } : {}),
        ...(this.queueState ? { status: this.queueState } : {}),
        ...(cursor ? { cursor } : {}),
      };
    },
    async load(keepDirectory = false) {
      // Preserve keyboard focus on the public tree, never the old tasks or grants.
      const directory = keepDirectory === true && this.queueValid?.() ? this.dialects : [];
      this.clearReview();
      this.dialects = directory;
      if (!ensureCapability(CAPABILITIES.CURATION_WORKBENCH, 'curation')) {
        this.loading = false;
        this.error = '整理工作台正在维护，请稍后再试';
        return;
      }
      const valid = this.reviewGuard();
      this.queueValid = valid;
      this.loading = true;
      this.error = '';
      try {
        const summary = await entryRecordingApi.getCurationSummary();
        if (!valid()) return;
        const tasks = await entryRecordingApi.listCurationTasks(this.queueParams());
        if (!valid()) return;
        this.summary = summary;
        this.tasks = [...entryRecordingApi.pageResults(tasks)];
        this.nextCursor = tasks.next_cursor || null;
        if (!directory.length && typeof listAllDialects === 'function') {
          // The public directory is optional for displaying authorized task cards.
          Promise.resolve(listAllDialects(valid, { silent: true })).then((dialects) => {
            if (valid() && Array.isArray(dialects)) this.dialects = dialects;
          }).catch(() => {});
        }
      } catch (error) {
        if (valid()) this.error = error?.message || '请检查网络和整理权限后重试';
      } finally {
        if (valid()) {
          this.loading = false;
          this.$nextTick(this.prefetch);
        }
      }
    },
    prefetch() {
      if (!this.nextCursor || this.prefetchBuffer || !this.checkSession()) return null;
      if (this.prefetchRequest) return this.prefetchRequest;
      const valid = this.queueValid;
      const cursor = this.nextCursor;
      const request = entryRecordingApi.listCurationTasks(this.queueParams(cursor))
        .then((page) => {
          if (valid()) this.prefetchBuffer = page;
        })
        .catch((error) => {
          if (!valid()) return;
          if ([400, 401, 403].includes(error?.statusCode)) {
            this.clearReview();
            this.error = '待办范围已变化，请重新加载';
          } else this.pageFailed = true;
        })
        .finally(() => { if (valid()) this.prefetchRequest = null; });
      this.prefetchRequest = request;
      return request;
    },
    async appendPage() {
      if (this.appending || !this.nextCursor || !this.checkSession()) return;
      const valid = this.queueValid;
      this.appending = true;
      this.pageFailed = false;
      if (!this.prefetchBuffer) await this.prefetch();
      if (!valid()) return;
      this.appending = false;
      const page = this.prefetchBuffer;
      if (!page) return;
      this.prefetchBuffer = null;
      const seen = new Set(this.tasks.map(this.taskKey));
      entryRecordingApi.pageResults(page).forEach((task) => {
        const key = this.taskKey(task);
        if (seen.has(key) || this.resolvedKeys.has(key)) return;
        seen.add(key);
        this.tasks.push(task);
      });
      this.nextCursor = page.next_cursor !== this.nextCursor ? page.next_cursor || null : null;
      this.$nextTick(this.prefetch);
    },
    payloadFor(task) {
      if (task.target_type === 'legacy_candidate') {
        return {
          action_type: 'resolve_legacy',
          target_type: task.target_type,
          target_id: task.id,
          reason: this.reason.trim(),
          changes: {
            status: this.selectedAction === 'revised' ? 'accepted' : this.selectedAction,
            suggestion_version: task.suggestion.version,
            ...(this.selectedAction === 'revised'
              ? { proposed_senses: this.revisedSenses.map((value) => value.trim()) } : {}),
          },
        };
      }
      return {
        action_type: 'review',
        target_type: task.target_type,
        target_id: task.id,
        reason: this.reason.trim(),
        changes: {
          status: this.selectedAction,
          ...(task.revision ? { revision: task.revision } : {}),
        },
      };
    },
    async submit(task) {
      if (this.busy || this.needsReplay(task) || !this.checkSession()
        || !this.isOpen(task) || this.selectedKey !== this.taskKey(task) || this.revisionError
        || !decisionOptions(task).includes(this.selectedAction)) return;
      if (this.selectedAction === 'revised'
        && this.revisedSenses.length !== task.suggestion.proposed_senses.length) return;
      const valid = this.reviewGuard();
      if (this.reason.trim().length < 4) {
        this.reasonError = '请写下至少 4 个字的判断依据';
        return;
      }
      this.submittingKey = `${this.taskKey(task)}-${this.selectedAction}`;
      try {
        await entryRecordingApi.createCurationAction(this.payloadFor(task));
        if (!valid()) return;
        trackProductEvent(PRODUCT_EVENTS.CURATION_TASK_COMPLETE, {
          surface: 'curation',
          result: 'success',
          metadata: { task_kind: task.kind },
        });
        notifySuccess('判断和依据已保存');
        this.submittingKey = '';
        const key = this.taskKey(task);
        const wasAudio = reviewableAudio(task);
        // Disputes leave this pass but remain in pending_curation_queues.
        const stillPending = this.selectedAction === 'disputed';
        const visibleIndex = Math.max(
          0,
          this.visibleTasks.findIndex((item) => this.taskKey(item) === key),
        );
        this.cancel();
        this.cancelNarrow();
        this.resolvedKeys.add(key);
        if (this.referenceKey === key) this.stopReference();
        this.expandedKeys = this.expandedKeys.filter((id) => id !== key);
        if (wasAudio) this.player?.stop();
        this.tasks = this.tasks.filter((item) => this.taskKey(item) !== key);
        if (!stillPending) this.decrementSummaryPending(task.kind);
        if (wasAudio) {
          this.player?.warm?.(this.upcomingTasksAfter(visibleIndex), this.queueValid);
        }
        if (this.visibleTasks.length < 3) this.appendPage();
      } catch (error) {
        if (!valid()) return;
        trackProductEvent(PRODUCT_EVENTS.CURATION_TASK_COMPLETE, {
          surface: 'curation',
          result: 'error',
          metadata: { task_kind: task.kind },
        });
        if ([401, 403].includes(error?.statusCode)) {
          this.clearReview();
          this.error = '整理权限已变化，请重新加载';
        } else if (hasReviewDetails(task) && error?.statusCode === 409) {
          notify({ title: '建议或词条已更新，请重新核对' });
          await this.load();
          return;
        } else if (reviewableAudio(task) && error?.statusCode === 400
          && error.data?.['changes.revision']) {
          await this.reloadChangedRecording(task);
          return;
        }
        notify({ title: error?.message || '判断保存失败' });
      } finally {
        if (valid()) this.submittingKey = '';
      }
    },
  },
};
</script>

<style scoped>
.workbench-filters {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}

.quick-actions {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  gap: var(--space-2);
  margin-top: var(--space-3);
}

.undo-bar {
  position: fixed;
  z-index: 6;
  bottom: calc(var(--axis-clearance) + var(--space-2));
  left: 50%;
  transform: translateX(-50%);
  width: min(90vw, 420px);
  box-sizing: border-box;
  display: flex;
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-3);
  border: 1px solid var(--accent-color);
  border-radius: var(--radius-md);
  background: var(--surface-color);
  font-size: var(--font-size-sm);
}

.undo-copy { flex: 1; min-width: 0; }
.undo-title { font-weight: 700; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }

.workbench-intro {
  margin-bottom: var(--space-3);
  padding: var(--space-4);
  border: 1px solid var(--accent-color);
  border-radius: var(--radius-md);
  background: var(--accent-subtle-color);
}

.section-kicker,
.decision-eyebrow,
.decision-label,
.task-kind {
  color: var(--accent-color);
  font-size: var(--font-size-xs);
  font-weight: 700;
  letter-spacing: 0.1em;
}

.intro-copy,
.task-summary,
.decision-copy {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
  line-height: 1.65;
}

.intro-copy {
  margin-top: var(--space-1);
}

.scope-list {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
  margin-top: var(--space-3);
}

.scope-chip {
  display: inline-flex;
  align-items: center;
  gap: var(--space-1);
  padding: var(--space-1) var(--space-2);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-pill);
  background: var(--surface-color);
  color: var(--text-secondary-color);
  font-size: var(--font-size-xs);
}

.scope-mark {
  width: 10rpx;
  height: 10rpx;
  border-radius: 50%;
  background: var(--accent-color);
}

.worklist {
  margin-top: var(--space-4);
}

.section-heading {
  display: flex;
  align-items: flex-end;
  justify-content: space-between;
  gap: var(--space-3);
  margin-bottom: var(--space-2);
}

.section-title {
  margin-top: var(--space-1);
  color: var(--text-color);
  font-size: var(--font-size-lg);
  font-weight: 800;
}

.queue-count {
  flex: 0 0 auto;
  padding: var(--space-1) var(--space-2);
  border-radius: var(--radius-pill);
  background: var(--surface-subtle-color);
  color: var(--muted-color);
  font-size: var(--font-size-xs);
}

.task-card {
  margin-bottom: var(--space-2);
  padding: var(--space-3);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-color);
  transition: border-color 0.15s ease, box-shadow 0.15s ease;
}

.task-card.selected {
  border-color: var(--accent-color);
  box-shadow: inset 6rpx 0 0 var(--accent-color);
}

.task-head-main {
  min-width: 0;
  flex: 1;
}

.task-title {
  margin-top: var(--space-1);
  color: var(--text-color);
  font-size: var(--font-size-lg);
  font-weight: 800;
  overflow-wrap: anywhere;
}

.task-summary {
  overflow-wrap: anywhere;
  margin-top: var(--space-2);
}

.sense-editor, .sense-field {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-2);
  margin-block: var(--space-2);
}

.decision-label {
  margin-top: var(--space-3);
  color: var(--muted-color);
  letter-spacing: 0;
}

.task-actions,
.confirm-row {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
  margin-top: var(--space-2);
}

.decision-panel {
  margin-top: var(--space-3);
  padding: var(--space-3);
  border-radius: var(--radius-md);
  background: var(--accent-subtle-color);
}

.decision-title {
  margin-top: var(--space-1);
  color: var(--text-color);
  font-size: var(--font-size-lg);
  font-weight: 800;
}

.decision-copy {
  margin-top: var(--space-1);
}

.preset-reasons {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-1);
  margin-top: var(--space-2);
}

.decision-panel :deep(.base-field) {
  margin-top: var(--space-3);
}

.confirm-row {
  justify-content: flex-end;
  padding-top: var(--space-2);
  border-top: 1px solid var(--border-color);
}

@media (prefers-reduced-motion: reduce) {
  .task-card {
    transition: none;
  }
}
</style>
