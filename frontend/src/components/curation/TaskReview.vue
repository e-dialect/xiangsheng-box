<template>
  <view class="review">
    <view class="meta">
      {{ kindLabel }} · {{ state }} · {{ place }}
    </view>
    <view class="subject">
      <text class="writing">
        {{ detail.writing || '词形待补全' }}
      </text>
      <text v-if="reading && spelling">
        {{ detail.register }} {{ spelling }}
      </text>
    </view>
    <view
      v-if="!expanded"
      class="gloss"
    >
      {{ proposal ? detail.original_gloss : detail.gloss }}
    </view>
    <view class="question">
      {{ question }}
    </view>
    <BaseButton
      size="small"
      variant="ghost"
      :text="expanded ? '收起详情' : '查看详情'"
      :expanded="expanded"
      :disabled="busy"
      @click="$emit('toggle')"
    />
    <view
      v-if="expanded"
      class="review-details"
    >
      <EntrySuggestion
        v-if="proposal"
        :task="task"
        :reviewable="reviewable"
        :busy="busy"
        @open="$emit('open', $event)"
      />
      <template v-else>
        <view
          v-if="detail.gloss"
          class="current"
        >
          {{ task.kind === 'sense' ? task.title : '词条大意' }} · {{ detail.gloss }}
        </view>
        <template v-if="reading">
          <view class="comparison">
            <view v-if="detail.plan && detail.plan !== detail.original">
              方案转写 {{ detail.plan }}
            </view>
            <view v-if="detail.original">
              原标音 {{ detail.original }}{{ detail.plan === detail.original ? '（与方案一致）' : '' }}
            </view>
            <view>
              {{ detail.ipa ? 'IPA ' + detail.ipa : '未标 IPA' }}
              <text v-if="detail.context">
                · {{ detail.context }}
              </text>
            </view>
            <view v-if="detail.register">
              读法 · {{ detail.register }}
            </view>
            <view v-if="detail.unspecified">
              未细分口音
            </view>
            <view v-if="task.dialect?.qualified_code">
              适用范围 · {{ task.dialect.qualified_code }}
            </view>
          </view>
          <view v-if="detail.alternatives?.length">
            <view class="current">
              同词同地另有记录，请对照声调和读法
            </view>
            <view
              v-for="line in detail.alternatives"
              :key="line"
            >
              {{ line }}
            </view>
          </view>
          <view>
            读音出处 · {{ detail.sources?.join('、') || '暂无可公开的直接书证' }}
          </view>
          <view v-if="detail.recording_id">
            <BaseButton
              size="small"
              :text="playing ? '停止试听' : '试听真人录音'"
              :disabled="busy"
              @click="$emit('listen')"
            />
            同词同地的公开录音，仅供对照。
          </view>
          <view v-else>
            暂无能明确对应的公开真人录音。
          </view>
        </template>
        <view v-if="detail.entry_sources?.length">
          词条出处 · {{ detail.entry_sources.join('、') }}
          <text v-if="reading">
            （仅说明词条来源）
          </text>
        </view>
        <view
          v-for="(line, index) in detail.examples"
          :key="index"
        >
          例句 · {{ line }}
        </view>
        <view v-if="!reviewable">
          材料待补全，暂不能审核。
        </view>
        <view v-else-if="reading">
          当地确实这样读再核对通过。依据不足可保留争议，确定标音或地区不符再退回。只更新这条读音的状态，不改词条或录音。
        </view>
        <view v-else>
          内容准确再通过。有疑问先保留争议。这里只更新审核状态，修订建议需另行审核。
        </view>
        <view
          v-if="detail.entry_id"
          class="links"
        >
          <BaseButton
            size="small"
            variant="ghost"
            text="查看词条"
            :disabled="busy"
            @click="$emit('open', detail.entry_id)"
          />
          <BaseButton
            size="small"
            variant="ghost"
            text="查看材料与详情"
            :disabled="busy"
            @click="$emit('material')"
          />
          <BaseButton
            v-if="canCorrect"
            size="small"
            variant="ghost"
            text="补证或建议修改"
            :disabled="busy"
            @click="correct"
          />
        </view>
        <EntrySuggestionSheet
          v-if="suggestionEntry && canCorrect && expanded"
          :entry="suggestionEntry"
          @close="suggestionEntry = null"
        />
      </template>
    </view>
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import EntrySuggestion from '@/components/curation/EntrySuggestion.vue';
import EntrySuggestionSheet from '@/components/details/EntrySuggestionSheet.vue';
import { getEntry } from '@/services/entryRecording';
import { captureSessionCheck } from '@/services/session';
import { notify } from '@/services/feedback';
import { stationActionEnabled } from '@/services/capabilities';

export default {
  name: 'TaskReview',
  components: { BaseButton, EntrySuggestion, EntrySuggestionSheet },
  props: {
    task: { type: Object, required: true },
    kindLabel: { type: String, required: true },
    busy: Boolean,
    playing: Boolean,
    expanded: Boolean,
    reviewable: Boolean,
  },
  emits: ['toggle', 'open', 'correct', 'material', 'listen'],
  data: () => ({ suggestionEntry: null }),
  computed: {
    proposal() { return this.task.kind === 'legacy_candidate'; },
    reading() { return this.task.kind === 'pronunciation'; },
    detail() { return (this.proposal ? this.task.suggestion : this.task.review) || {}; },
    state() {
      if (!this.reviewable) return '待补全';
      if (this.proposal) return '待审核';
      return this.detail.status === 'disputed' ? '有分歧' : '初稿';
    },
    place() {
      if (this.detail.unspecified) return '未细分口音';
      return this.task.dialect?.name || '地区未注明';
    },
    spelling() {
      if (this.detail.plan) return this.detail.plan;
      return this.detail.original ? `原标 ${this.detail.original}` : '';
    },
    question() {
      if (!this.reviewable) return '材料不全，查看详情后再补充。';
      if (this.proposal) return `是否建议拆成 ${this.detail.proposed_senses.length} 个义项？`;
      if (this.reading) {
        if (this.detail.reasons?.length) return this.detail.reasons.join('、');
        if (this.detail.alternatives?.length) return '同地还有其他标音，请对照读法与声调。';
        if (this.detail.unspecified || !this.task.dialect?.name) return '请核对读音，并确认适用地区。';
        return `请确认${this.place}人是否这样读。`;
      }
      return this.task.kind === 'sense' ? `${this.task.title}的解释和用法准确吗？` : '词形和大意是否相符？';
    },
    canCorrect() { return stationActionEnabled('correction'); },
  },
  watch: {
    expanded(value) { if (!value) this.suggestionEntry = null; },
  },
  methods: {
    async correct() {
      if (this.busy || !this.expanded || !this.canCorrect) return;
      if (this.task.kind !== 'entry') {
        this.$emit('correct');
        return;
      }
      const valid = captureSessionCheck();
      const id = this.detail.entry_id;
      const entry = await getEntry(id).catch(() => null);
      if (!valid() || !this.expanded || !this.canCorrect) return;
      if (entry?.id !== id || !entry.visibility || !entry.updated_at || entry.status === 'redirected') {
        notify({ title: '当前词条暂不能提交修订建议' });
        return;
      }
      this.suggestionEntry = entry;
    },
  },
};
</script>

<style scoped>
.review, .review-details {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-2);
  overflow-wrap: anywhere;
  line-height: 1.55;
  font-size: var(--font-size-sm);
  color: var(--text-secondary-color);
}
.review > :deep(.base-button) { justify-self: start; }
.meta { color: var(--accent-color); font-weight: 600; }
.subject, .links {
  display: flex;
  align-items: baseline;
  gap: var(--space-2);
  flex-wrap: wrap;
}
.subject, .question, .current { color: var(--text-color); }
.subject { font-size: var(--font-size-lg); }
.writing { font: 700 26px/1.4 var(--font-serif, serif); }
.gloss { text-overflow: ellipsis; white-space: nowrap; overflow: hidden; }
.review-details { padding-top: var(--space-3); border-top: 1px solid var(--border-color); }
.comparison {
  background: var(--surface-subtle-color);
  padding: var(--space-3);
  border-radius: var(--radius-md);
}
.current { font-weight: 600; white-space: pre-wrap; }
</style>
