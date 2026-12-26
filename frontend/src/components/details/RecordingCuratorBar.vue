<template>
  <view
    v-if="hasCuratorAccess"
    class="box-panel curator-bar"
    aria-label="地区整理快捷操作"
  >
    <view class="curator-bar__head">
      <view class="curator-bar__title">
        地区整理快捷操作
      </view>
      <text
        v-if="currentDialectText"
        class="curator-bar__scope"
      >
        当前口音 · {{ currentDialectText }}
      </text>
    </view>

    <view class="curator-bar__actions">
      <BaseButton
        size="small"
        variant="primary"
        text="通过并发布"
        :loading="submitting === 'approve'"
        :disabled="isBusy"
        @click="approveRecording"
      />
      <BaseButton
        size="small"
        :variant="activePanel === 'reject' ? 'danger' : 'danger-ghost'"
        text="退回修改"
        :expanded="activePanel === 'reject'"
        :disabled="isBusy"
        @click="togglePanel('reject')"
      />
      <BaseButton
        v-if="childDialects.length"
        size="small"
        :variant="activePanel === 'narrow' ? 'primary' : 'ghost'"
        text="缩小口音归属"
        :expanded="activePanel === 'narrow'"
        :disabled="isBusy"
        @click="togglePanel('narrow')"
      />
      <BaseButton
        size="small"
        :variant="activePanel === 'link' ? 'primary' : 'ghost'"
        text="关联词条"
        :expanded="activePanel === 'link'"
        :disabled="isBusy"
        @click="togglePanel('link')"
      />
    </view>

    <view
      v-if="activePanel === 'reject'"
      class="curator-bar__panel"
      aria-live="polite"
    >
      <view class="curator-bar__label">
        点选常见退回原因，方便投稿人一键修改重提
      </view>
      <view
        class="curator-bar__chips"
        role="group"
        aria-label="退回预设理由"
      >
        <BaseButton
          v-for="preset in rejectionPresets"
          :key="preset"
          size="small"
          :variant="selectedRejectPreset === preset ? 'danger' : 'light'"
          :disabled="isBusy"
          :text="preset"
          @click="selectRejectPreset(preset)"
        />
      </view>
      <BaseField
        v-model="rejectSupplement"
        name="curator_reject_supplement"
        label="补充说明（可选）"
        placeholder="可补充具体修改建议，留空则直接发送所选理由"
        :maxlength="240"
        :disabled="isBusy"
      />
      <view class="curator-bar__confirm">
        <BaseButton
          size="small"
          variant="ghost"
          text="收起"
          :disabled="isBusy"
          @click="activePanel = ''"
        />
        <BaseButton
          size="small"
          variant="danger"
          text="确认退回修改"
          :loading="submitting === 'reject'"
          :disabled="isBusy || composedRejectReason.length < 4"
          @click="rejectRecording"
        />
      </view>
    </view>

    <view
      v-if="activePanel === 'narrow' && childDialects.length"
      class="curator-bar__panel"
      aria-live="polite"
    >
      <view class="curator-bar__label">
        单手点选更精确的下级乡镇或片区口音
      </view>
      <view
        class="curator-bar__chips"
        role="group"
        aria-label="下级口音快捷选择"
      >
        <BaseButton
          v-for="dialect in quickChildDialects"
          :key="dialect.id"
          size="small"
          :variant="String(selectedDialectId) === String(dialect.id) ? 'primary' : 'light'"
          :disabled="isBusy"
          :text="subDialectLabel(dialect)"
          @click="chooseChildDialect(dialect.id)"
        />
        <BaseButton
          v-if="childDialects.length > quickChildDialects.length"
          size="small"
          variant="ghost"
          text="更多下级口音…"
          :disabled="isBusy"
          @click="pickerVisible = true"
        />
      </view>
      <BaseField
        v-model="narrowReason"
        name="curator_narrow_reason"
        label="细分依据说明"
        placeholder="至少 4 个字说明口音细分依据"
        :maxlength="240"
        :disabled="isBusy"
      />
      <view class="curator-bar__confirm">
        <BaseButton
          size="small"
          variant="ghost"
          text="收起"
          :disabled="isBusy"
          @click="activePanel = ''"
        />
        <BaseButton
          size="small"
          variant="primary"
          text="确认缩小口音归属"
          :loading="submitting === 'narrow'"
          :disabled="isBusy || !selectedDialectId || narrowReason.trim().length < 4"
          @click="narrowRecordingScope"
        />
      </view>
    </view>

    <view
      v-if="activePanel === 'link'"
      class="curator-bar__panel"
      aria-live="polite"
    >
      <view class="curator-bar__label">
        关联词条 / 保留竞争解释：检索可见词条后直接关联，或在已有词条关联时并列保留竞争解释
      </view>
      <text
        v-if="linkedEntriesSummary"
        class="curator-bar__scope"
      >
        当前已关联 · {{ linkedEntriesSummary }}
      </text>
      <view class="curator-bar__search">
        <BaseField
          v-model="entryQuery"
          name="curator_entry_query"
          label="检索可见词条"
          placeholder="输入词面或释义关键词"
          :maxlength="80"
          :disabled="isBusy || entrySearching"
        />
        <BaseButton
          size="small"
          variant="light"
          text="检索词条"
          :loading="entrySearching"
          :disabled="isBusy || entrySearching || !entryQuery.trim()"
          @click="searchCandidateEntries"
        />
      </view>
      <view
        v-if="candidateEntries.length"
        class="curator-bar__chips"
        role="group"
        aria-label="候选词条列表"
      >
        <BaseButton
          v-for="entry in candidateEntries"
          :key="entry.id"
          size="small"
          :variant="String(selectedEntryId) === String(entry.id) ? 'primary' : 'light'"
          :disabled="isBusy"
          :text="candidateEntryLabel(entry)"
          @click="chooseCandidateEntry(entry)"
        />
      </view>
      <text
        v-else-if="entrySearched && !entrySearching"
        class="curator-bar__label"
      >
        未找到匹配的可见词条，请换个关键词重试
      </text>
      <BaseField
        v-if="canPreserveCompeting"
        v-model="competingReason"
        name="curator_competing_reason"
        label="竞争解释依据"
        placeholder="至少 4 个字说明保留并列解释的依据"
        :maxlength="240"
        :disabled="isBusy"
      />
      <view class="curator-bar__confirm">
        <BaseButton
          size="small"
          variant="ghost"
          text="收起"
          :disabled="isBusy"
          @click="activePanel = ''"
        />
        <BaseButton
          size="small"
          variant="primary"
          text="关联所选词条"
          :loading="submitting === 'link'"
          :disabled="isBusy || !selectedEntryId"
          @click="linkRecordingEntry"
        />
        <BaseButton
          v-if="canPreserveCompeting"
          size="small"
          variant="light"
          text="保留竞争解释"
          :loading="submitting === 'competing'"
          :disabled="isBusy || !selectedEntryId || competingReason.trim().length < 4"
          @click="preserveCompetingEntry"
        />
      </view>
    </view>

    <DialectSelector
      v-if="childDialects.length > quickChildDialects.length"
      v-model:visible="pickerVisible"
      :value="selectedDialectId"
      :dialects="childDialects"
      :owner-scope="ownerScope"
      title="选择更细口音归属"
      @change="onPickerChange"
    />
  </view>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseField from '@/components/BaseField.vue';
import DialectSelector from '@/components/DialectSelector.vue';
import { strictDescendants } from '@/services/curationReview';
import {
  createCurationAction,
  entryTitle,
  getCurationSummary,
  listEntries,
  pageResults,
} from '@/services/entryRecording';
import { notify, notifySuccess } from '@/services/feedback';
import { listAllDialects } from '@/services/guantou';
import { dialectCardLabel, naturalDialectName } from '@/utils/dialectTree';
import request from '@/utils/request';

const REJECTION_PRESETS = Object.freeze([
  '录音听不清，请重录',
  '环境杂音较大',
  '口音地点请再确认',
  '读音与所选词义不符',
]);

let cachedSummaryKey = '';
let cachedSummaryPromise = null;

export function resetCuratorSummaryCache() {
  cachedSummaryKey = '';
  cachedSummaryPromise = null;
}

function loadCachedCurationSummary() {
  const token = typeof uni !== 'undefined' ? uni.getStorageSync('token') : '';
  const id = typeof uni !== 'undefined' ? uni.getStorageSync('id') : '';
  if (!token || !id) return Promise.resolve(null);
  const key = `${id}:${token}`;
  if (cachedSummaryKey === key && cachedSummaryPromise) return cachedSummaryPromise;
  cachedSummaryKey = key;
  cachedSummaryPromise = getCurationSummary().catch(() => {
    if (cachedSummaryKey === key) {
      cachedSummaryKey = '';
      cachedSummaryPromise = null;
    }
    return null;
  });
  return cachedSummaryPromise;
}

export function resolveChildDialects(dialects = [], baseDialect = null) {
  if (!baseDialect?.id || !Array.isArray(dialects) || !dialects.length) return [];
  const baseCode = baseDialect.qualified_code
    || dialects.find((item) => String(item?.id) === String(baseDialect.id))?.qualified_code
    || '';
  const hasAllCodes = Boolean(baseCode)
    && dialects.every((item) => typeof item?.qualified_code === 'string' && item.qualified_code);
  if (hasAllCodes) return strictDescendants(dialects, baseDialect.id);

  const descendants = [];
  const queue = [String(baseDialect.id)];
  const seen = new Set(queue);
  while (queue.length) {
    const parentId = queue.shift();
    dialects.forEach((item) => {
      if (!item?.id || seen.has(String(item.id))) return;
      const itemParent = item.parent_id ?? item.parent?.id;
      const itemCode = item.qualified_code || '';
      const isParentMatch = itemParent != null && String(itemParent) === parentId;
      const isCodeMatch = Boolean(
        parentId === String(baseDialect.id) && baseCode && itemCode.startsWith(`${baseCode}.`),
      );
      if (isParentMatch || isCodeMatch) {
        seen.add(String(item.id));
        descendants.push(item);
        queue.push(String(item.id));
      }
    });
  }
  return descendants;
}

export function dialectCoversTarget(grantDialect, targetDialect, dialects = []) {
  if (!grantDialect?.id || !targetDialect?.id) return false;
  if (String(grantDialect.id) === String(targetDialect.id)) return true;
  const grantCode = grantDialect.qualified_code || '';
  const targetCode = targetDialect.qualified_code || '';
  if (grantCode && targetCode) {
    return targetCode === grantCode || targetCode.startsWith(`${grantCode}.`);
  }
  const pathNames = Array.isArray(targetDialect.path_names) ? targetDialect.path_names : [];
  if (grantDialect.name && pathNames.includes(grantDialect.name)) return true;
  return resolveChildDialects(dialects, grantDialect)
    .some((node) => String(node.id) === String(targetDialect.id));
}

export default {
  name: 'RecordingCuratorBar',
  components: {
    BaseButton,
    BaseField,
    DialectSelector,
  },
  props: {
    recording: { type: Object, required: true },
    disabled: { type: Boolean, default: false },
    initialSummary: { type: Object, default: null },
    initialDialects: { type: Array, default: () => [] },
  },
  emits: ['updated'],
  data() {
    return {
      summary: this.initialSummary,
      dialects: Array.isArray(this.initialDialects) ? [...this.initialDialects] : [],
      rejectionPresets: REJECTION_PRESETS,
      activePanel: '',
      selectedRejectPreset: REJECTION_PRESETS[0],
      rejectSupplement: '',
      selectedDialectId: '',
      narrowReason: '',
      pickerVisible: false,
      entryQuery: '',
      entrySearching: false,
      entrySearched: false,
      candidateEntries: [],
      selectedEntryId: '',
      competingReason: '',
      autoCompetingReason: '',
      submitting: '',
      bootVersion: 0,
      searchVersion: 0,
    };
  },
  computed: {
    isBusy() {
      return Boolean(this.disabled || this.submitting);
    },
    ownerScope() {
      return (typeof uni !== 'undefined' && uni.getStorageSync('id')) || 'curator';
    },
    isEligibleDraft() {
      return Boolean(
        this.recording
        && !this.recording.visibility
        && this.recording.status === 'draft',
      );
    },
    hasCuratorAccess() {
      if (!this.isEligibleDraft) return false;
      if (typeof this.recording.can_review === 'boolean') return this.recording.can_review;
      if (!this.summary) return false;
      if (this.summary.can_review_all_regions) return true;
      const activeGrants = (this.summary.grants || [])
        .filter((grant) => grant?.is_active !== false);
      const hasGrant = activeGrants.some((grant) => (
        grant.role === 'regional_curator'
        && dialectCoversTarget(grant.dialect, this.recording.usage_dialect, this.dialects)
      ));
      if (hasGrant) return true;
      return Boolean(this.recording.admin_url || this.summary.admin_links?.length);
    },
    currentDialectText() {
      if (!this.recording?.usage_dialect) return '';
      return dialectCardLabel(this.recording.usage_dialect, this.dialects);
    },
    childDialects() {
      return resolveChildDialects(this.dialects, this.recording?.usage_dialect);
    },
    quickChildDialects() {
      return this.childDialects.slice(0, 8);
    },
    composedRejectReason() {
      const preset = String(this.selectedRejectPreset || '').trim();
      const supplement = String(this.rejectSupplement || '').trim();
      if (preset && supplement) return `${preset}；${supplement}`;
      return preset || supplement;
    },
    activeEntryLinks() {
      return (this.recording?.entry_links || []).filter((link) => (
        link && link.is_current !== false && link.status !== 'rejected' && link.entry?.id
      ));
    },
    hasAcceptedPrimaryLink() {
      return this.activeEntryLinks.some((link) => (
        link.role === 'primary' && link.status === 'accepted'
      ));
    },
    canPreserveCompeting() {
      return this.activeEntryLinks.length > 0;
    },
    resolvedLinkRole() {
      return this.hasAcceptedPrimaryLink ? 'mention' : 'primary';
    },
    linkedEntriesSummary() {
      if (!this.activeEntryLinks.length) return '';
      return this.activeEntryLinks
        .map((link) => entryTitle(link.entry))
        .filter(Boolean)
        .join('、');
    },
  },
  watch: {
    recording: {
      handler() {
        this.activePanel = '';
        this.selectedDialectId = '';
        this.narrowReason = '';
        this.resetEntryLinkState();
        this.bootstrap();
      },
    },
  },
  mounted() {
    this.bootstrap();
  },
  methods: {
    async bootstrap() {
      if (!this.isEligibleDraft) return;
      this.bootVersion += 1;
      const version = this.bootVersion;
      if (typeof this.recording.can_review !== 'boolean') {
        const summary = this.initialSummary || await loadCachedCurationSummary();
        if (version !== this.bootVersion || !summary) return;
        this.summary = summary;
      } else if (this.initialSummary) {
        this.summary = this.initialSummary;
      }
      if (!this.hasCuratorAccess) return;
      if (this.initialDialects?.length) {
        this.dialects = [...this.initialDialects];
        return;
      }
      if (!this.dialects.length && this.recording?.usage_dialect?.id) {
        const list = await listAllDialects().catch(() => []);
        if (version === this.bootVersion && Array.isArray(list)) {
          this.dialects = list;
        }
      }
    },
    togglePanel(panel) {
      if (this.isBusy) return;
      this.activePanel = this.activePanel === panel ? '' : panel;
      if (this.activePanel === 'narrow' && !this.selectedDialectId && this.childDialects.length) {
        this.chooseChildDialect(this.childDialects[0].id);
      }
      if (this.activePanel === 'link' && !this.entryQuery && this.recording?.original_gloss) {
        this.entryQuery = String(this.recording.original_gloss).trim().slice(0, 40);
      }
    },
    resetEntryLinkState() {
      this.searchVersion += 1;
      this.entryQuery = '';
      this.entrySearching = false;
      this.entrySearched = false;
      this.candidateEntries = [];
      this.selectedEntryId = '';
      this.competingReason = '';
      this.autoCompetingReason = '';
    },
    candidateEntryLabel(entry) {
      const title = entryTitle(entry);
      const dialectName = entry?.usage_dialect?.name;
      return dialectName ? `${title} · ${dialectName}` : title;
    },
    chooseCandidateEntry(entry) {
      if (this.isBusy || !entry?.id) return;
      this.selectedEntryId = entry.id;
      if (this.canPreserveCompeting) {
        const suggested = `与「${entryTitle(entry)}」存在并列解释，保留竞争解释待补证`;
        if (!this.competingReason.trim() || this.competingReason === this.autoCompetingReason) {
          this.competingReason = suggested;
          this.autoCompetingReason = suggested;
        }
      }
    },
    async searchCandidateEntries() {
      const keyword = this.entryQuery.trim();
      if (this.isBusy || this.entrySearching || !keyword || !this.hasCuratorAccess) return;
      this.searchVersion += 1;
      const version = this.searchVersion;
      this.entrySearching = true;
      try {
        const res = await listEntries({ search: keyword, page_size: 8 });
        if (version !== this.searchVersion) return;
        const rows = pageResults(res).filter((item) => item?.id);
        this.candidateEntries = rows;
        this.entrySearched = true;
        if (!rows.some((item) => String(item.id) === String(this.selectedEntryId))) {
          this.selectedEntryId = '';
          if (rows.length) this.chooseCandidateEntry(rows[0]);
        }
      } catch (error) {
        if (version === this.searchVersion) {
          notify({ title: error?.message || '词条检索失败，请重试' });
        }
      } finally {
        if (version === this.searchVersion) this.entrySearching = false;
      }
    },
    async resolveRecordingEvidenceIds() {
      if (Array.isArray(this.recording?.evidence_ids) && this.recording.evidence_ids.length) {
        return this.recording.evidence_ids
          .map(Number)
          .filter((value) => Number.isSafeInteger(value) && value > 0);
      }
      if (typeof request?.get !== 'function') return [];
      const res = await request.get(
        '/evidence-records/',
        { recording_id: Number(this.recording.id), page_size: 20 },
        true,
        { loading: false, silent: true },
      ).catch(() => null);
      return pageResults(res)
        .map((item) => Number(item?.id))
        .filter((value) => Number.isSafeInteger(value) && value > 0);
    },
    async linkRecordingEntry() {
      if (this.isBusy || !this.hasCuratorAccess || !this.selectedEntryId) return;
      this.submitting = 'link';
      try {
        await request.post('/recording-entry-links/', {
          recording_id: Number(this.recording.id),
          entry_id: Number(this.selectedEntryId),
          role: this.resolvedLinkRole,
        });
        notifySuccess('已关联所选词条');
        this.activePanel = '';
        this.resetEntryLinkState();
        this.$emit('updated');
      } catch (error) {
        notify({ title: error?.message || '词条关联失败，请重试' });
      } finally {
        this.submitting = '';
      }
    },
    async preserveCompetingEntry() {
      const reason = this.competingReason.trim();
      if (
        this.isBusy
        || !this.hasCuratorAccess
        || !this.canPreserveCompeting
        || !this.selectedEntryId
        || reason.length < 4
      ) {
        return;
      }
      const revision = this.recording?.updated_at;
      if (!revision) {
        notify({ title: '缺少录音版本，请刷新并重新试听' });
        return;
      }
      this.submitting = 'competing';
      try {
        const evidenceIds = await this.resolveRecordingEvidenceIds();
        await createCurationAction({
          action_type: 'preserve_competing',
          target_type: 'recording',
          target_id: Number(this.recording.id),
          reason,
          ...(evidenceIds.length ? { evidence_ids: evidenceIds } : {}),
          changes: {
            entry_id: Number(this.selectedEntryId),
            revision,
          },
        });
        notifySuccess('已保留竞争解释');
        this.activePanel = '';
        this.resetEntryLinkState();
        this.$emit('updated');
      } catch (error) {
        notify({ title: error?.message || '保留竞争解释失败，请重试' });
      } finally {
        this.submitting = '';
      }
    },
    selectRejectPreset(preset) {
      if (this.isBusy) return;
      this.selectedRejectPreset = this.selectedRejectPreset === preset ? '' : preset;
    },
    subDialectLabel(dialect) {
      return naturalDialectName(dialect?.name) || dialectCardLabel(dialect, this.dialects);
    },
    chooseChildDialect(dialectId) {
      if (this.isBusy) return;
      this.selectedDialectId = dialectId;
      const target = this.childDialects.find((item) => String(item.id) === String(dialectId));
      const label = target ? this.subDialectLabel(target) : '下级口音';
      this.narrowReason = `经本地听辨核对，口音归属细分为${label}`;
    },
    onPickerChange({ value }) {
      if (value) this.chooseChildDialect(value);
    },
    revisionChanges(status) {
      return {
        status,
        ...(this.recording?.updated_at ? { revision: this.recording.updated_at } : {}),
      };
    },
    async approveRecording() {
      if (this.isBusy || !this.hasCuratorAccess) return;
      this.submitting = 'approve';
      try {
        await createCurationAction({
          action_type: 'review',
          target_type: 'recording',
          target_id: Number(this.recording.id),
          reason: '经地区整理员核对，同意公开此录音',
          changes: this.revisionChanges('published'),
        });
        notifySuccess('已通过并公开这段乡音');
        this.activePanel = '';
        this.$emit('updated');
      } catch (error) {
        notify({ title: error?.message || '审核提交失败，请刷新后重试' });
      } finally {
        this.submitting = '';
      }
    },
    async rejectRecording() {
      if (this.isBusy || !this.hasCuratorAccess || this.composedRejectReason.length < 4) return;
      this.submitting = 'reject';
      try {
        await createCurationAction({
          action_type: 'review',
          target_type: 'recording',
          target_id: Number(this.recording.id),
          reason: this.composedRejectReason,
          changes: this.revisionChanges('rejected'),
        });
        notifySuccess('已退回并通知投稿人补充修改');
        this.activePanel = '';
        this.rejectSupplement = '';
        this.$emit('updated');
      } catch (error) {
        notify({ title: error?.message || '退回操作失败，请刷新后重试' });
      } finally {
        this.submitting = '';
      }
    },
    async narrowRecordingScope() {
      const reason = this.narrowReason.trim();
      if (this.isBusy || !this.hasCuratorAccess || !this.selectedDialectId || reason.length < 4) {
        return;
      }
      const revision = this.recording.updated_at;
      if (!revision) {
        notify({ title: '缺少录音版本，请刷新并重新试听' });
        return;
      }
      this.submitting = 'narrow';
      try {
        await createCurationAction({
          action_type: 'narrow_scope',
          target_type: 'recording',
          target_id: Number(this.recording.id),
          reason,
          changes: { dialect_id: Number(this.selectedDialectId), revision },
        });
        notifySuccess('已更新为更精细的口音归属');
        this.activePanel = '';
        this.$emit('updated');
      } catch (error) {
        notify({ title: error?.message || '口音归属更新失败，请重试' });
      } finally {
        this.submitting = '';
      }
    },
  },
};
</script>

<style scoped>
.curator-bar {
  display: grid;
  gap: var(--space-3);
  border: 1px solid var(--accent-color);
  background: linear-gradient(155deg, var(--accent-subtle-color), var(--surface-color) 72%);
}
.curator-bar__head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
}
.curator-bar__title {
  color: var(--accent-color);
  font-size: var(--font-size-base);
  font-weight: 800;
}
.curator-bar__scope,
.curator-bar__label {
  color: var(--text-secondary-color);
  font-size: var(--font-size-xs);
  line-height: 1.5;
}
.curator-bar__actions,
.curator-bar__chips,
.curator-bar__confirm {
  display: flex;
  flex-wrap: wrap;
  gap: var(--space-2);
}
.curator-bar__panel {
  display: grid;
  gap: var(--space-2);
  padding: var(--space-3);
  border: 1px solid var(--border-color);
  border-radius: var(--radius-md);
  background: var(--surface-color);
}
.curator-bar__search {
  display: grid;
  gap: var(--space-2);
}
.curator-bar__confirm {
  justify-content: flex-end;
}
</style>
