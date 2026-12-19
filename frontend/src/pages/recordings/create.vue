<template>
  <AppShell
    title="录制乡音"
    active="record"
    :scroll-into-view="validationTarget"
  >
    <view class="record-page">
      <view
        class="record-tools"
        data-scroll-offset
      >
        <view class="record-draft-actions">
          <BaseButton
            variant="ghost"
            text="草稿箱"
            :disabled="isSubmissionLocked()"
            @click="goRecordingDrafts"
          />
          <BaseButton
            variant="ghost"
            text="保存草稿"
            :loading="savingDraft"
            :disabled="submitted || isSubmissionLocked() || savingDraft || !capabilityAvailable"
            @click="saveDraft"
          />
        </view>
        <view
          class="record-progress"
          role="list"
          :aria-label="requiredProgressLabel"
        >
          <view
            v-for="step in requiredSteps"
            :key="step.key"
            class="record-progress__item"
            :class="{
              'record-progress__item--complete': step.complete,
            }"
            role="listitem"
            :aria-label="`${step.label}：${step.stateLabel}`"
          >
            <view class="record-progress__index">
              {{ step.complete ? '✓' : step.number }}
            </view>
            <text class="record-progress__label">
              {{ step.label }}
            </text>
          </view>
        </view>
      </view>
      <text class="record-page__copy">
        不会写方言字或音标也可以，先录音、选地区、说大意。
      </text>
      <text
        v-if="draftMessage"
        class="record-draft-message"
        aria-live="polite"
      >
        {{ draftMessage }}
      </text>

      <view
        v-if="!capabilityAvailable"
        class="record-section record-section--standalone"
      >
        录音提交正在维护。你可以稍后再试；应用不会读取或保存设备位置。
      </view>

      <BaseForm
        v-else
        ref="form"
        class="record-form"
        :data="form"
        :rules="rules"
        scroll-to-first-error=""
      >
        <view
          v-if="linkedEntryId"
          class="record-entry-context"
        >
          <view class="record-entry-context__label">
            这次录这个词
          </view>
          <view
            class="selected-entry"
          >
            <view>
              <view class="selected-entry__title">
                {{ selectedEntry ? entryTitle(selectedEntry) : '已保留原词条关联' }}
              </view>
              <view class="selected-entry__summary">
                {{ selectedEntry ? selectedEntry.summary : '词条信息暂时无法读取，保存草稿或提交不会取消关联。' }}
              </view>
            </view>
            <BaseButton
              v-if="!selectedEntry"
              size="small"
              variant="ghost"
              :loading="entryLoading"
              :disabled="entryLoading || isSubmissionLocked()"
              text="重试读取词条"
              @click="loadEntry(linkedEntryId)"
            />
            <BaseButton
              size="small"
              variant="ghost"
              text="取消选词"
              :disabled="isSubmissionLocked()"
              @click="clearEntry"
            />
          </view>
          <text class="record-section__help">
            照你平常的说法读出来就好，不必填写写法或音标。
          </text>
        </view>

        <view class="required-flow">
          <view
            id="record-required-audio"
            class="record-section record-section--audio"
            :class="{ 'record-section--complete': requiredSteps[0].complete }"
          >
            <view class="record-section__heading">
              <view class="record-section__index">
                1
              </view>
              <view class="record-section__heading-copy">
                <text class="record-section__title">
                  录下这句乡音
                </text>
                <text class="record-section__caption">
                  说一个日常用的词或短句，最长 15 秒
                </text>
              </view>
              <text
                class="record-section__state"
                :class="{ 'record-section__state--complete': requiredSteps[0].complete }"
              >
                {{ requiredSteps[0].stateLabel }}
              </text>
            </view>
            <view class="record-section__capture">
              <AudioCapture
                ref="audioCapture"
                :audio="audio"
                :disabled="isSubmissionLocked()"
                :invalid="Boolean(audio.invalid || (audio.path && fieldErrors.audio_url))"
                @change="onAudioChange"
                @clear="clearAudio"
                @error="onAudioError"
              />
            </view>
            <view
              v-if="fieldErrors.audio_url"
              class="field-error"
              role="alert"
            >
              {{ fieldErrors.audio_url }}
            </view>
          </view>

          <view
            id="record-required-dialect"
            class="record-section"
            :class="{ 'record-section--complete': requiredSteps[1].complete }"
          >
            <view class="record-section__heading">
              <view class="record-section__index">
                2
              </view>
              <view class="record-section__heading-copy">
                <text class="record-section__title">
                  标记使用地区
                </text>
                <text class="record-section__caption">
                  选择你能确定的最小范围
                </text>
              </view>
              <text
                class="record-section__state"
                :class="{ 'record-section__state--complete': requiredSteps[1].complete }"
              >
                {{ requiredSteps[1].stateLabel }}
              </text>
            </view>
            <t-cell
              title="使用地区"
              role="button"
              aria-label="选择使用地区"
              tabindex="0"
              required
              :note="selectedDialectLabel"
              arrow
              hover
              :aria-disabled="isSubmissionLocked()"
              @click="openDialectPicker"
              @keydown.enter="openDialectPicker"
              @keydown.space.prevent="openDialectPicker"
            />
            <BaseLoading
              v-if="dialectsLoading"
              text="正在读取地区列表"
            />
            <EmptyState
              v-else-if="dialectsError"
              title="暂时读不到地区列表"
              :description="dialectsError"
              :action-text="isSubmissionLocked() ? '' : '重新加载地区'"
              role="alert"
              @action="loadDialects"
            />
            <BaseButton
              v-else-if="suggestedDialect"
              variant="ghost"
              size="small"
              :text="`使用我的口音 · ${suggestedDialect.name}`"
              :disabled="isSubmissionLocked()"
              @click="confirmPreferredDialect"
            />
            <view
              v-if="fieldErrors.usage_dialect_id"
              class="field-error"
              role="alert"
            >
              {{ fieldErrors.usage_dialect_id }}
            </view>
            <view class="record-section__help">
              不知道更细的地点时，可以停在自己确定的上一级范围。
            </view>
          </view>

          <view
            id="record-required-gloss"
            class="record-section"
            :class="{ 'record-section--complete': requiredSteps[2].complete }"
          >
            <view class="record-section__heading">
              <view class="record-section__index">
                3
              </view>
              <view class="record-section__heading-copy">
                <text class="record-section__title">
                  用自己的话说明大意
                </text>
                <text class="record-section__caption">
                  不需要专业术语，能说明白就好
                </text>
              </view>
              <text
                class="record-section__state"
                :class="{ 'record-section__state--complete': requiredSteps[2].complete }"
              >
                {{ requiredSteps[2].stateLabel }}
              </text>
            </view>
            <BaseField
              :model-value="form.original_gloss"
              :disabled="isSubmissionLocked()"
              name="original_gloss"
              type="textarea"
              label="大意"
              required
              :maxlength="300"
              placeholder="例如：表示害怕的意思；看到危险时会说"
              @update:model-value="updateFormField('original_gloss', $event)"
              @change="clearFieldError('original_gloss')"
            />
            <view
              v-if="fieldErrors.original_gloss"
              class="field-error"
              role="alert"
            >
              {{ fieldErrors.original_gloss }}
            </view>
          </view>
        </view>

        <t-collapse
          v-model:value="optionalSections"
          class="record-optional"
          theme="card"
        >
          <t-collapse-panel
            value="optional"
            header="补充这段乡音的信息（选填）"
            header-right-content="写法、读音、已有词条、来源"
          >
            <view class="optional-fields">
              <BaseField
                :model-value="form.original_writing"
                :disabled="isSubmissionLocked()"
                name="original_writing"
                label="我猜的写法"
                :maxlength="160"
                placeholder="不确定也可以写，系统会标成待考"
                @update:model-value="updateFormField('original_writing', $event)"
              />
              <BaseField
                :model-value="form.original_pronunciation"
                :disabled="isSubmissionLocked()"
                name="original_pronunciation"
                label="我熟悉的读音记法"
                :maxlength="240"
                placeholder="IPA、罗马字或自己的记法都可以"
                @update:model-value="updateFormField('original_pronunciation', $event)"
              />

              <view
                v-if="!linkedEntryId"
                class="entry-linker"
              >
                <view class="entry-linker__heading">
                  关联已有词条
                </view>
                <BaseField
                  :model-value="entryKeyword"
                  :disabled="isSubmissionLocked()"
                  name="entry_keyword"
                  label="查找词条"
                  placeholder="按写法或大意搜索"
                  @update:model-value="updateEntryKeyword"
                  @confirm="searchEntries"
                />
                <BaseButton
                  size="small"
                  variant="ghost"
                  :loading="entrySearching"
                  text="查找可关联词条"
                  :disabled="isSubmissionLocked()"
                  @click="searchEntries"
                />
                <view
                  v-for="entry in entryCandidates"
                  :key="entry.id"
                  class="entry-candidate"
                  role="button"
                  :aria-label="`关联词条：${entryTitle(entry)}`"
                  :aria-disabled="isSubmissionLocked()"
                  @tap="selectEntry(entry)"
                >
                  <view class="entry-candidate__title">
                    {{ entryTitle(entry) }}
                  </view>
                  <view class="entry-candidate__summary">
                    {{ entry.summary || '大意待补充' }}
                  </view>
                  <view class="entry-candidate__meta">
                    {{ dialectLabel(entry.usage_dialect) }} · {{ entry.recording_count }} 段录音
                  </view>
                </view>
              </view>

              <BaseField
                :model-value="form.citation"
                :disabled="isSubmissionLocked()"
                name="citation"
                label="来源补充"
                :maxlength="500"
                placeholder="谁教你这样说，或记录在哪本资料里"
                @update:model-value="updateFormField('citation', $event)"
              />
              <BaseField
                :model-value="form.rights_statement"
                :disabled="isSubmissionLocked()"
                name="rights_statement"
                type="textarea"
                label="录音授权说明"
                :maxlength="300"
                placeholder="例如：公开展示时希望使用的署名"
                @update:model-value="updateFormField('rights_statement', $event)"
              />
            </view>
          </t-collapse-panel>
        </t-collapse>

        <view
          id="record-speaker-consent"
          class="record-submit"
        >
          <view class="record-submit__title">
            提交前，请确认公开范围
          </view>
          <view class="record-submit__note">
            审核前仅投稿人和有权限的审核员可试听。你可以从投稿详情撤回。
          </view>
          <RecordingSpeakerDeclaration
            :source="form.speaker_consent_source"
            :speaker-label="form.speaker_label"
            :disabled="isSubmissionLocked() || savingDraft"
            @choose="setSpeakerConsent"
            @label="updateFormField('speaker_label', $event)"
          />
          <text
            v-if="fieldErrors.speaker_consent_source"
            class="field-error"
          >
            {{ fieldErrors.speaker_consent_source }}
          </text>
          <view
            class="record-submit__status"
            :class="{ 'record-submit__status--ready': completedRequiredSteps === 3 }"
          >
            {{ recordSubmitHint }}
          </view>
          <BaseButton
            block
            size="large"
            :loading="submitting || validatingSubmission"
            :disabled="!draftReady || submitted || isSubmissionLocked() || savingDraft"
            :text="submitted ? '已提交' : '同意并提交审核'"
            @click="submit"
          />
          <text class="record-section__help">
            草稿仅保存在当前设备，不会公开。
          </text>
        </view>
      </BaseForm>

      <DialectSelector
        v-if="capabilityAvailable && !isSubmissionLocked()"
        v-model:visible="dialectPickerVisible"
        :value="form.usage_dialect_id"
        :dialects="dialects"
        :default-dialect="preferredDialect()"
        :allow-profile-fallback="false"
        :owner-scope="dialectOwnerScope"
        title="选择使用地区"
        @change="onDialectChange"
      />
    </view>
  </AppShell>
</template>

<script>
import TCell from '@tdesign/uniapp/cell/cell.vue';
import TCollapse from '@tdesign/uniapp/collapse/collapse.vue';
import TCollapsePanel from '@tdesign/uniapp/collapse-panel/collapse-panel.vue';
import AppShell from '@/components/AppShell.vue';
import AudioCapture from '@/components/AudioCapture.vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseField from '@/components/BaseField.vue';
import BaseForm from '@/components/BaseForm.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import DialectSelector from '@/components/DialectSelector.vue';
import EmptyState from '@/components/EmptyState.vue';
import { registerAuthEditor, requireAuth, takeResumedEditor } from '@/services/authGuard';
import { returnFromUnavailable } from '@/services/authJourney';
import {
  createRecording,
  dialectLabel,
  entryTitle,
  getEntry,
  listEntries,
  pageResults,
} from '@/services/entryRecording';
import RecordingSpeakerDeclaration from '@/components/RecordingSpeakerDeclaration.vue';
import { uploadFile } from '@/services/file';
import { confirm, notify, notifySuccess } from '@/services/feedback';
import { contributionSuccessMessage } from '@/services/contributionStatus';
import { listAllDialects } from '@/services/guantou';
import { goRecordingDetail, goRecordingDrafts } from '@/services/navigation';
import {
  createRecordingDraftId, saveInterruptedRecordingDraft,
  draftOwner, listRecordingDrafts, saveRecordingDraft, restoreRecordingDraft, deleteRecordingDraft,
} from '@/services/recordingDrafts';
import { releaseDraftAudioUrl } from '@/services/recordingDraftAudio';
import { dialectBreadcrumb } from '@/utils/dialectTree';
import { CAPABILITIES, ensureCapability } from '@/services/capabilities';
import { PRODUCT_EVENTS, trackProductEvent } from '@/services/productAnalytics';

function emptyAudio() {
  return {
    path: '', name: '', durationMs: 0, origin: '', invalid: false,
  };
}

export default {
  components: {
    AppShell,
    RecordingSpeakerDeclaration,
    AudioCapture,
    BaseButton,
    BaseField,
    BaseForm,
    BaseLoading,
    DialectSelector,
    EmptyState,
    TCell,
    TCollapse,
    TCollapsePanel,
  },
  data() {
    return {
      form: {
        usage_dialect_id: '',
        original_gloss: '',
        original_writing: '',
        original_pronunciation: '',
        citation: '',
        rights_statement: '',
        speaker_consent_source: '',
        speaker_label: '',
        recording_type: 'word',
      },
      rules: {
        original_gloss: [{ required: true, message: '请简单说明录音的大意' }],
      },
      audio: emptyAudio(),
      fieldErrors: {},
      validationTarget: '',
      optionalSections: [],
      dialects: [],
      dialectsLoading: false,
      dialectsError: '',
      dialectPickerVisible: false,
      entryKeyword: '',
      entryCandidates: [],
      entrySearching: false,
      selectedEntry: null,
      linkedEntryId: null,
      circleId: null,
      entryLoading: false,
      entryLoadVersion: 0,
      submitting: false,
      validatingSubmission: false,
      draftId: '',
      reservedDraftId: '',
      circleDialectId: null,
      ownerScope: '',
      savingDraft: false,
      draftMessage: '',
      draftReady: false,
      submissionViewVersion: 0,
      draftTimer: null,
      draftSavePromise: null,
      savedDraftSignature: '',
      submitted: false,
      capabilityAvailable: true,
    };
  },
  computed: {
    requiredSteps() {
      const steps = [
        {
          key: 'audio', number: 1, label: '录音', complete: Boolean(this.audio.path && !this.audio.invalid),
        },
        {
          key: 'dialect', number: 2, label: '地区', complete: this.dialectAvailable(),
        },
        {
          key: 'gloss', number: 3, label: '大意', complete: Boolean(String(this.form.original_gloss || '').trim()),
        },
      ];
      const currentIndex = steps.findIndex((step) => !step.complete);
      return steps.map((step, index) => {
        const current = index === currentIndex;
        let stateLabel = '待填写';
        if (step.complete) stateLabel = '已完成';
        return { ...step, current, stateLabel };
      });
    },
    completedRequiredSteps() {
      return this.requiredSteps.filter((step) => step.complete).length;
    },
    requiredProgressLabel() {
      return `必要信息 ${this.completedRequiredSteps}/3`;
    },
    recordSubmitHint() {
      const remaining = 3 - this.completedRequiredSteps;
      if (remaining) return `还差 ${remaining} 项必要信息`;
      return this.form.speaker_consent_source
        ? '信息和授权已确认，可以提交审核' : '三项必要信息已齐，请确认发声人授权';
    },
    primaryDialect() {
      const user = getApp()?.globalData?.userInfo;
      if (this.ownerScope && this.ownerScope !== `user:${user?.id}`) return null;
      return user?.primary_dialect || null;
    },
    dialectOwnerScope() {
      return getApp()?.globalData?.userInfo?.id || 'guest';
    },
    selectedDialectLabel() {
      const dialect = this.catalogDialect(this.form.usage_dialect_id);
      if (dialect) return dialectBreadcrumb(dialect, this.dialects);
      if (this.dialects.length && (this.form.usage_dialect_id || this.circleDialectId !== null)) {
        return '原口音不可用';
      }
      return '请选择已知范围';
    },
    suggestedDialect() {
      if (!this.draftReady || this.dialectsLoading || this.dialectsError
        || this.dialectAvailable()) return null;
      return this.preferredDialect();
    },
  },
  watch: {
    form: { deep: true, handler() { this.scheduleDraft(); } },
    audio: { deep: true, handler() { this.scheduleDraft(); } },
    linkedEntryId() { this.scheduleDraft(); },
  },
  async onLoad(options = {}) {
    const context = { page: 'record' };
    if (options.entry_id) context.entryId = options.entry_id;
    if (options.dialect_id) context.dialectId = options.dialect_id;
    if (options.circle_id) context.circleId = options.circle_id;
    if (options.draft_id) context.draftId = options.draft_id;
    if (!requireAuth('record_recording', context)) return;
    this.capabilityAvailable = ensureCapability(CAPABILITIES.RECORDING, 'record');
    if (!this.capabilityAvailable) return;
    this.ownerScope = draftOwner();
    const resume = takeResumedEditor('record_recording', {
      ...(options.entry_id ? { entryId: options.entry_id } : {}),
      ...(options.dialect_id ? { dialectId: options.dialect_id } : {}),
      ...(options.draft_id ? { draftId: options.draft_id } : {}),
    });
    const draftId = resume?.draftId || options.draft_id;
    const entryId = resume?.entryId || options.entry_id;
    const dialectId = resume?.dialectId || options.dialect_id;
    this.circleId = resume?.circleId || options.circle_id || null;
    if (!draftId && dialectId) {
      // A broken regional link is still an explicit request. Only a new,
      // unscoped recording may silently inherit the profile preference.
      const id = Number(dialectId);
      this.circleDialectId = /^[1-9]\d*$/.test(dialectId) && Number.isSafeInteger(id) ? id : '';
    }
    await this.loadDialects({ applyDefault: !draftId });
    if (draftOwner() !== this.ownerScope) return;
    if (draftId) {
      await this.restoreDraft(draftId);
    } else if (entryId) {
      const matchingDraft = listRecordingDrafts(this.ownerScope)
        .filter((draft) => String(draft.entryId) === String(entryId)
          && (!dialectId || Number(draft.form?.usage_dialect_id) === this.circleDialectId))
        .sort((left, right) => (right.updatedAt || 0) - (left.updatedAt || 0))[0];
      if (matchingDraft) await this.restoreDraft(matchingDraft.id);
      else this.loadEntry(entryId);
    } else if (!dialectId) {
      const [latestDraft] = listRecordingDrafts(this.ownerScope)
        .sort((left, right) => (right.updatedAt || 0) - (left.updatedAt || 0));
      if (latestDraft) {
        const restore = await confirm({
          title: '发现未完成草稿',
          content: '是否恢复最近一次未完成的录音？选择取消后可选择放弃或稍后处理。',
          confirmText: '恢复草稿',
          cancelText: '稍后处理',
        });
        if (draftOwner() !== this.ownerScope) return;
        if (restore) await this.restoreDraft(latestDraft.id);
        else if (await confirm({
          title: '放弃这份草稿？',
          content: '放弃后将删除这份草稿及其临时音频，文字也无法恢复。',
          confirmText: '放弃草稿',
          cancelText: '保留草稿',
          danger: true,
        })) {
          if (draftOwner() !== this.ownerScope) return;
          await deleteRecordingDraft(latestDraft.id, this.ownerScope);
        }
      }
    }
    if (draftOwner() !== this.ownerScope) return;
    this.savedDraftSignature = this.draftSignature();
    this.draftReady = true;
  },
  onShow() {
    this.disposeAuthEditor?.();
    this.disposeAuthEditor = registerAuthEditor(() => this.captureRecordingEditor());
    if (!this.draftReady || draftOwner() === this.ownerScope) return;
    clearTimeout(this.draftTimer);
    this.draftReady = false;
    releaseDraftAudioUrl(this.audio);
    this.audio = emptyAudio();
    this.form = Object.fromEntries(Object.keys(this.form).map((key) => [key, '']));
    this.resetEntrySelection();
    this.draftId = '';
    this.draftMessage = '账号已切换，请重新打开录音页';
    goRecordingDrafts();
  },
  onHide() {
    this.disposeAuthEditor?.();
    this.$refs?.audioCapture?.stopActiveSession();
    this.submissionViewVersion += 1;
    this.persistDirtyDraft({ canPresent: () => false });
  },
  onUnload() {
    this.disposeAuthEditor?.();
    this.submissionViewVersion += 1;
    this.entryLoadVersion += 1;
    clearTimeout(this.draftTimer);
    this.persistDirtyDraft({ canPresent: () => false })
      .finally(() => { releaseDraftAudioUrl(this.audio); });
  },
  methods: {
    captureRecordingEditor() {
      if (!this.draftReady || this.submitted || this.ownerScope !== draftOwner()) return null;
      const context = {
        page: 'record', entryId: this.linkedEntryId, dialectId: this.form.usage_dialect_id,
      };
      if (this.circleId) context.circleId = this.circleId;
      if (this.savedDraftSignature !== this.draftSignature() && !this.submitting) {
        // Capture while the old owner is still known, even if login clears the session
        // before the audio file finishes saving.
        clearTimeout(this.draftTimer);
        const snapshot = {
          id: this.ensureDraftId(),
          form: { ...this.form },
          audio: { ...this.audio },
          entryId: this.linkedEntryId,
        };
        const previous = this.draftSavePromise;
        const saving = saveInterruptedRecordingDraft(snapshot, this.ownerScope, previous);
        this.draftSavePromise = saving.catch((error) => {
          this.draftMessage = error.message;
        });
      }
      const draftId = this.draftId || this.reservedDraftId;
      if (draftId) context.draftId = draftId;
      return { action: 'record_recording', context };
    },
    ensureDraftId() {
      if (!this.reservedDraftId) this.reservedDraftId = this.draftId || createRecordingDraftId();
      return this.draftId || this.reservedDraftId;
    },
    isSubmissionLocked() {
      return this.validatingSubmission || this.submitting;
    },
    updateFormField(field, value) {
      if (!this.isSubmissionLocked()) this.form[field] = value;
    },
    updateEntryKeyword(value) {
      if (!this.isSubmissionLocked()) this.entryKeyword = value;
    },
    openDialectPicker() {
      if (!this.isSubmissionLocked()) this.dialectPickerVisible = true;
    },
    async restoreDraft(id) {
      try {
        const draft = await restoreRecordingDraft(id, this.ownerScope);
        if (draftOwner() !== this.ownerScope) {
          releaseDraftAudioUrl(draft.audio);
          return;
        }
        this.draftId = draft.id;
        // A previously saved recording may have no dialect yet. Do not carry
        // the new form's automatic selection into another recording.
        this.form = { ...this.form, usage_dialect_id: '', ...draft.form };
        this.audio = draft.audio || emptyAudio();
        if (!this.audio.path || draft.audioInvalid) {
          this.draftMessage = '文字已恢复，音频不可用，请重新选择或录制';
        }
        this.clearEntry();
        if (draft.entryId) this.loadEntry(draft.entryId);
      } catch (error) { notify({ title: error.message }); }
    },
    async goRecordingDrafts() {
      if (this.isSubmissionLocked()) return;
      this.$refs?.audioCapture?.stopActiveSession();
      await this.persistDirtyDraft();
      goRecordingDrafts();
    },
    draftSignature() {
      return JSON.stringify([this.form, this.audio.path, this.linkedEntryId || null]);
    },
    scheduleDraft() {
      clearTimeout(this.draftTimer);
      if (!this.draftReady || this.submitted || this.submitting) return;
      this.draftTimer = setTimeout(() => { this.persistDirtyDraft(); }, 700);
    },
    async persistDirtyDraft({ canPresent } = {}) {
      clearTimeout(this.draftTimer);
      if (!this.draftReady || this.submitted || this.submitting
        || this.savedDraftSignature === this.draftSignature()) return;
      const hasText = Object.entries(this.form).some(([key, value]) => (
        !['usage_dialect_id', 'recording_type'].includes(key) && String(value || '').trim()
      ));
      if (!this.draftId && !this.audio.path && !hasText) return;
      await this.saveDraft({ silent: true, canPresent });
    },
    saveDraft(options = {}) {
      const pending = (this.draftSavePromise || Promise.resolve()).catch(() => {})
        .then(() => this.performSaveDraft(options));
      this.draftSavePromise = pending;
      return pending;
    },
    async performSaveDraft({ silent = false, canPresent = () => true } = {}) {
      if (this.submitted) return { restorable: false, message: '录音已提交' };
      if (draftOwner() !== this.ownerScope) {
        const message = '账号已切换，请重新打开录音页';
        if (canPresent()) notify({ title: message });
        return { restorable: false, message };
      }
      this.savingDraft = true;
      const signature = this.draftSignature();
      const audioPath = this.audio.path;
      try {
        const draft = await saveRecordingDraft({
          id: this.ensureDraftId(),
          form: { ...this.form },
          audio: { ...this.audio },
          entryId: this.linkedEntryId,
        }, this.ownerScope);
        if (draftOwner() !== this.ownerScope) {
          return {
            restorable: false, message: '账号已切换，请重新打开录音页', sourceAudioPath: audioPath,
          };
        }
        const unchanged = signature === this.draftSignature();
        this.draftId = draft.id;
        if (draft.audio && this.audio.path === audioPath) {
          this.audio = { ...this.audio, ...draft.audio, path: draft.audio.path || this.audio.path };
        }
        if (unchanged && !draft.audioError) {
          this.savedDraftSignature = this.draftSignature();
        }
        let message = unchanged ? '' : '上一版已保存，新修改仍待保存';
        if (draft.audioError) message = '仅文字已保存，音频保存失败，请保留本页重试';
        if (canPresent()) {
          this.draftMessage = message;
          if (!silent || draft.audioError) notify({ title: message || '草稿已保存，可稍后继续' });
        }
        return {
          restorable: unchanged && !draft.audioError,
          message,
          sourceAudioPath: audioPath,
          audioPath: draft.audio?.path || audioPath,
        };
      } catch (error) {
        if (error.persistedAudio && this.audio.path === audioPath) {
          this.audio = { ...this.audio, ...error.persistedAudio };
        }
        if (canPresent()) {
          this.draftMessage = error.message;
          if (!silent) notify({ title: error.message });
        }
        return {
          restorable: false,
          message: error.message,
          sourceAudioPath: audioPath,
          audioPath: error.persistedAudio?.path || audioPath,
        };
      } finally { this.savingDraft = false; }
    },
    dialectLabel,
    entryTitle,
    catalogDialect(id) {
      if (!['number', 'string'].includes(typeof id) || !/^[1-9]\d*$/.test(id)) return null;
      return this.dialects.find((row) => String(row.id) === String(id));
    },
    dialectAvailable() {
      return !this.dialectsLoading && !this.dialectsError
        && Boolean(this.catalogDialect(this.form.usage_dialect_id));
    },
    preferredDialect() {
      const preferred = this.primaryDialect;
      const match = this.catalogDialect(preferred?.id);
      if (!match || (preferred.qualified_code && match.qualified_code
          && preferred.qualified_code !== match.qualified_code)) return null;
      return match;
    },
    confirmPreferredDialect() {
      if (!this.suggestedDialect || this.ownerScope !== draftOwner()
        || this.isSubmissionLocked()) return;
      this.onDialectChange({ value: this.suggestedDialect.id });
    },
    async loadDialects({ applyDefault = false } = {}) {
      if (this.dialectsLoading || this.isSubmissionLocked()) return;
      const owner = this.ownerScope;
      this.dialectsLoading = true;
      try {
        const dialects = await listAllDialects();
        if (owner !== this.ownerScope || (owner && owner !== draftOwner())) return;
        if (!dialects.length) throw new Error('地区列表为空');
        this.dialects = dialects;
        this.dialectsError = '';
        if (!this.form.usage_dialect_id && !this.isSubmissionLocked()) {
          // A draft may have been autosaved while the requested region was offline.
          const target = this.circleDialectId === null
            ? applyDefault && !this.draftId && this.preferredDialect()
            : this.catalogDialect(this.circleDialectId);
          if (target) this.form.usage_dialect_id = target.id;
        }
        if (this.catalogDialect(this.form.usage_dialect_id)) this.clearFieldError('usage_dialect_id');
      } catch (error) {
        this.dialectsError = '地区列表暂时无法读取，请重试。已填写的内容会保留。';
      } finally {
        this.dialectsLoading = false;
      }
    },
    async loadEntry(id) {
      if (!id || this.isSubmissionLocked()) return;
      this.entryLoadVersion += 1;
      const version = this.entryLoadVersion;
      this.linkedEntryId = id;
      this.selectedEntry = null;
      this.entryLoading = true;
      try {
        const entry = await getEntry(id);
        if (version === this.entryLoadVersion) this.selectedEntry = entry;
      } catch (error) {
        if (version === this.entryLoadVersion) {
          if (returnFromUnavailable(error.statusCode)) return;
          notify({ title: '原词条暂时无法读取，关联已保留', icon: 'none' });
        }
      } finally {
        if (version === this.entryLoadVersion) this.entryLoading = false;
      }
    },
    setSpeakerConsent(value) {
      if (this.isSubmissionLocked()) return;
      this.form.speaker_consent_source = value;
      if (!value || value === 'self') this.form.speaker_label = '';
      this.clearFieldError('speaker_consent_source');
    },
    onAudioChange(audio) {
      if (this.isSubmissionLocked()) return;
      this.setSpeakerConsent('');
      this.audio = { ...emptyAudio(), ...audio };
      this.clearFieldError('audio_url');
    },
    clearAudio() {
      if (this.isSubmissionLocked()) return;
      this.setSpeakerConsent('');
      this.audio = emptyAudio();
    },
    onAudioError(error) {
      notify({ title: error?.message || error?.errMsg || '录音失败，请重试', icon: 'none' });
    },
    onDialectChange(context = {}) {
      if (this.isSubmissionLocked()) return;
      this.form.usage_dialect_id = context.value || '';
      this.clearFieldError('usage_dialect_id');
    },
    clearFieldError(field) {
      if (this.fieldErrors[field]) delete this.fieldErrors[field];
    },
    async searchEntries() {
      if (this.isSubmissionLocked()) return;
      const keyword = String(this.entryKeyword || '').trim();
      if (!keyword) {
        notify({ title: '先输入写法或大意', icon: 'none' });
        return;
      }
      this.entrySearching = true;
      try {
        const response = await listEntries({ search: keyword, page_size: 6 });
        this.entryCandidates = pageResults(response);
      } catch (error) {
        notify({ title: '词条查找失败', icon: 'none' });
      } finally {
        this.entrySearching = false;
      }
    },
    selectEntry(entry) {
      if (this.isSubmissionLocked()) return;
      this.entryLoadVersion += 1;
      this.entryLoading = false;
      this.linkedEntryId = entry.id;
      this.selectedEntry = entry;
      this.entryCandidates = [];
    },
    clearEntry() {
      if (this.isSubmissionLocked()) return;
      this.resetEntrySelection();
    },
    resetEntrySelection() {
      this.entryLoadVersion += 1;
      this.entryLoading = false;
      this.linkedEntryId = null;
      this.selectedEntry = null;
      this.entryCandidates = [];
    },
    async validateForm(canPresent = () => true) {
      const baseValid = await this.$refs.form.validate();
      if (!canPresent()) return false;
      const errors = {};
      if (!this.audio.path || this.audio.invalid) errors.audio_url = '请先录音或选择一段音频';
      if (!this.dialectAvailable()) {
        errors.usage_dialect_id = this.dialectsError ? '请重新加载地区列表' : '请选择这段话的使用地区';
      }
      if (!String(this.form.original_gloss || '').trim()) {
        errors.original_gloss = '请用自己的话简单说明意思';
      }
      if (!this.form.speaker_consent_source) errors.speaker_consent_source = '请选择发声人及其同意方式';
      this.fieldErrors = errors;
      if (baseValid !== true || Object.keys(errors).length) {
        const firstMissing = Object.keys(errors)[0];
        const targets = {
          audio_url: 'record-required-audio',
          usage_dialect_id: 'record-required-dialect',
          original_gloss: 'record-required-gloss',
          speaker_consent_source: 'record-speaker-consent',
        };
        if (!targets[firstMissing]) notify({ title: '请检查填写内容', icon: 'none' });
        // Clear first so repeated submissions can revisit the same missing step.
        this.validationTarget = '';
        await this.$nextTick();
        if (canPresent()) this.validationTarget = targets[firstMissing] || '';
        return false;
      }
      return true;
    },
    async submit() {
      if (!this.draftReady || this.submitted || this.submitting || this.savingDraft
        || this.validatingSubmission) return;
      // Block repeated taps without suppressing draft persistence while validating.
      this.validatingSubmission = true;
      this.dialectPickerVisible = false;
      // Keep the audio, meaning, authorization and entry from one submission.
      const submission = {
        form: { ...this.form },
        audio: { ...this.audio },
        entryId: this.linkedEntryId,
        owner: this.ownerScope,
      };
      const viewVersion = this.submissionViewVersion;
      const hasCurrentOwner = () => this.draftReady && draftOwner() === submission.owner;
      // Leaving the page invalidates its feedback even if the user returns before completion.
      const canPresent = () => this.submissionViewVersion === viewVersion && hasCurrentOwner();
      try {
        if (!await this.validateForm(canPresent)) return;
      } finally {
        this.validatingSubmission = false;
      }
      if (!canPresent()) return;
      this.submitting = true;
      clearTimeout(this.draftTimer);
      const requestOptions = { canPresent, loading: false, redirectOnUnauthorized: true };
      try {
        const savedDraft = await this.saveDraft({ silent: true, canPresent });
        if (!hasCurrentOwner()) return;
        // Native saveFile moves the temporary file; use its persisted location.
        const persistedPath = savedDraft?.sourceAudioPath === submission.audio.path
          ? savedDraft.audioPath : submission.audio.path;
        const uploaded = await uploadFile(persistedPath, requestOptions);
        if (!hasCurrentOwner()) return;
        const payload = {
          audio_url: uploaded.url,
          publication_consent: 'public-display-v1',
          speaker_consent_source: submission.form.speaker_consent_source,
          speaker_label: submission.form.speaker_label || '',
          usage_dialect_id: Number(submission.form.usage_dialect_id),
          recording_type: submission.form.recording_type || 'word',
          original_gloss: String(submission.form.original_gloss).trim(),
          duration_ms: Number(uploaded.duration_ms ?? submission.audio.durationMs ?? 0),
          rights_statement: String(submission.form.rights_statement || '').trim(),
          original_writing: String(submission.form.original_writing || '').trim(),
          original_pronunciation: String(submission.form.original_pronunciation || '').trim(),
          citation: String(submission.form.citation || '').trim(),
        };
        if (submission.entryId) payload.primary_entry_id = submission.entryId;
        const submittedDraftId = this.draftId;
        const recording = await createRecording(payload, requestOptions);
        this.submitted = true;
        clearTimeout(this.draftTimer);
        if (hasCurrentOwner()) {
          trackProductEvent(PRODUCT_EVENTS.RECORDING_SUBMIT, {
            surface: 'record',
            result: 'success',
            metadata: { has_linked_entry: Boolean(submission.entryId) },
          });
        }
        let cleanupFailed = false;
        if (submittedDraftId) {
          try {
            await deleteRecordingDraft(submittedDraftId, submission.owner);
          } catch (error) {
            cleanupFailed = true;
          }
        }
        if (!canPresent()) return;
        if (cleanupFailed) notify({ title: '乡音已提交，请手动清理旧草稿' });
        else notifySuccess(contributionSuccessMessage());
        goRecordingDetail(recording.id, { replace: true });
      } catch (error) {
        if (!hasCurrentOwner()) return;
        trackProductEvent(PRODUCT_EVENTS.RECORDING_SUBMIT, {
          surface: 'record',
          result: 'error',
          metadata: { has_linked_entry: Boolean(submission.entryId) },
        });
        const failureMessage = error?.message || error?.errMsg || '请检查网络后重试';
        const draftResult = await this.saveDraft({ silent: true, canPresent });
        if (!canPresent()) return;
        this.fieldErrors = { ...this.fieldErrors, ...(error?.data || {}) };
        const draftFailureMessage = String(draftResult?.message || '草稿未完整保存').replace(/[。\s]+$/, '');
        const recoveryMessage = draftResult?.restorable
          ? '草稿已保存，可从草稿箱重试。'
          : `${draftFailureMessage}${draftFailureMessage.includes('请保留本页重试') ? '' : '，请保留本页重试'}。`;
        this.draftMessage = `提交失败：${failureMessage}。尚未加入个人贡献。${recoveryMessage}`;
        notify({ title: '提交失败，请查看页面说明', icon: 'none' });
      } finally {
        this.submitting = false;
      }
    },
  },
};
</script>

<style scoped>
/* Keep the recording task visible without expanding professional fields. */
.record-entry-context {
  display: grid;
  gap: 12rpx;
  min-width: 0;
  padding: 20rpx;
  border: 1rpx solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--accent-subtle-color);
}

.record-entry-context__label {
  font-weight: 700;
  color: var(--accent-color);
}

.record-entry-context .selected-entry {
  flex-wrap: wrap;
}

.record-entry-context .selected-entry > view {
  flex: 1 1 180px;
  min-width: 0;
  overflow-wrap: anywhere;
}

.record-page,
.record-form,
.optional-fields {
  display: grid;
  gap: 24rpx;
}

.record-page__intro,
.record-submit,
.entry-linker {
  padding: var(--space-3);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
  border: 1rpx solid var(--border-color);
}

.record-draft-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
}

.record-page__intro {
  display: grid;
  gap: 12rpx;
  background: var(--accent-subtle-color);
  border-color: transparent;
}

.record-page__intro-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 16rpx;
}

.record-page__eyebrow,
.record-page__progress-copy {
  color: var(--accent-color);
  font-size: var(--font-size-xs);
  font-weight: 700;
  letter-spacing: 1rpx;
}

.record-page__title {
  font-size: var(--font-size-xl);
  font-weight: 800;
  line-height: 1.35;
}

.record-page__copy,
.record-section__help,
.record-submit__note,
.selected-entry__summary,
.entry-candidate__summary,
.entry-candidate__meta {
  color: var(--text-secondary-color);
  line-height: 1.6;
}

.record-progress {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 10rpx;
  padding-top: 16rpx;
  border-top: 1rpx solid var(--border-color);
}

.record-progress__item {
  display: flex;
  align-items: center;
  gap: 8rpx;
  min-width: 0;
  color: var(--muted-color);
}

.record-progress__index,
.record-section__index {
  display: flex;
  align-items: center;
  justify-content: center;
  flex: 0 0 auto;
  border-radius: var(--radius-pill);
  background: var(--surface-color);
  color: var(--muted-color);
  font-weight: 800;
}

.record-progress__index {
  width: 34rpx;
  height: 34rpx;
  font-size: 20rpx;
}

.record-progress__label {
  min-width: 0;
  font-size: var(--font-size-xs);
  font-weight: 700;
}

.record-progress__item--current {
  color: var(--text-color);
}

.record-progress__item--current .record-progress__index {
  background: var(--accent-color);
  color: var(--on-accent-color);
}

.record-progress__item--complete,
.record-progress__item--complete .record-progress__index {
  color: var(--accent-color);
}

.required-flow {
  overflow: hidden;
  border: 1rpx solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
}

.record-section {
  display: grid;
  gap: 18rpx;
  padding: 28rpx;
}

.record-section + .record-section {
  border-top: 1rpx solid var(--border-color);
}

.record-section--standalone {
  border: 1rpx solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
}

.record-section__heading {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr) auto;
  align-items: center;
  gap: 14rpx;
}

.record-section__index {
  width: 46rpx;
  height: 46rpx;
  background: var(--surface-subtle-color);
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}

.record-section--complete .record-section__index {
  background: var(--accent-subtle-color);
  color: var(--accent-color);
}

.record-section__heading-copy {
  display: grid;
  gap: 2rpx;
  min-width: 0;
}

.record-section__capture {
  --accent-color: var(--immersive-bg-strong-color);
  --on-accent-color: var(--on-immersive-color);
}

.record-section__capture :deep(.record-primary) {
  --surface-color: var(--on-immersive-color);
  --accent-color: var(--immersive-bg-strong-color);
  --text-color: var(--immersive-bg-strong-color);
}

.record-section__title,
.entry-linker__heading,
.selected-entry__title,
.entry-candidate__title {
  font-weight: 800;
}

.record-section__caption {
  color: var(--muted-color);
  font-size: var(--font-size-xs);
  line-height: 1.45;
}

.record-section__state {
  padding: 5rpx 12rpx;
  border-radius: var(--radius-pill);
  background: var(--surface-subtle-color);
  color: var(--muted-color);
  font-size: 20rpx;
  font-weight: 700;
  white-space: nowrap;
}

.record-section__state--complete {
  background: var(--accent-subtle-color);
  color: var(--accent-color);
}

.field-error {
  color: var(--danger-color);
  font-size: 23rpx;
}

.record-optional {
  overflow: hidden;
  border: 1rpx solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
}

.entry-linker,
.record-submit {
  display: grid;
  gap: 18rpx;
}

.record-submit {
  border-color: var(--accent-subtle-color);
}

.record-submit__title {
  font-size: var(--font-size-lg);
  font-weight: 800;
}

.record-submit__status {
  color: var(--muted-color);
  font-size: var(--font-size-xs);
  font-weight: 700;
}

.record-submit__status--ready {
  color: var(--success-color);
}

.selected-entry {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  align-items: flex-start;
  gap: 18rpx;
}

.selected-entry > view {
  flex: 1 1 0;
  min-width: 0;
  overflow-wrap: anywhere;
}

.entry-candidate {
  padding: 20rpx;
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
  border: 1rpx solid var(--border-color);
}

.entry-candidate__summary,
.entry-candidate__meta {
  margin-top: 8rpx;
  font-size: 23rpx;
}
.record-tools {
  position: sticky;
  top: 0;
  z-index: 20;
  padding: var(--space-2) var(--space-3);
  background: var(--surface-color);
  border: 1rpx solid var(--border-color);
  border-radius: var(--radius-md);
}
.record-draft-actions {
  justify-content: space-between;
  padding-bottom: var(--space-2);
}
.record-draft-message {
  color: var(--danger-color);
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.record-page :deep(input),
.record-page :deep(textarea),
.record-page :deep(.field-error) {
  scroll-margin-top: 180rpx;
}
</style>
