<template>
  <AppShell
    :title="pageTitle"
    active="record"
    :scroll-into-view="validationTarget"
  >
    <view class="record-toolbar">
      <view
        class="record-tabs"
        role="group"
        aria-label="贡献方式"
      >
        <BaseButton
          v-for="item in contributionTabs"
          :key="item.key"
          :text="item.text"
          :icon="item.icon"
          size="small"
          shape="rectangle"
          :variant="item.key === editorTab ? 'primary' : 'text'"
          :aria-pressed="String(editorTab === item.key)"
          :disabled="editorPosting || isSubmissionLocked() || savingDraft"
          @click="switchEditor(item.key)"
        />
      </view>
      <BaseButton
        class="record-drafts"
        variant="text"
        icon="folder-open"
        size="small"
        :text="'草稿箱（' + draftCount + '）'"
        :disabled="editorPosting || isSubmissionLocked() || savingDraft"
        @click="goRecordingDrafts"
      />
    </view>
    <ContributionEditor
      v-if="openedEditor"
      v-show="editorTab !== 'record'"
      ref="contribution"
      :tab="editorTab"
      :active="editorActive && editorTab !== 'record'"
      :entry="linkedEntryId"
      :entry-record="selectedEntry"
      :sense-id="correctionSenseId"
      :entry-loading="entryLoading"
      :features="features"
      @retry-entry="loadEntry(linkedEntryId)"
      @owner-change="resetEntrySelection"
      @busy="editorPosting = $event"
    >
      <template #recording-options="suggestion">
        <ExistingEntries
          :owner="suggestion.owner"
          :writing="suggestion.writing"
          :body="suggestion.body"
        />
      </template>
    </ContributionEditor>
    <view
      v-if="recordOpened"
      v-show="editorTab === 'record'"
      class="record-page"
      :class="{ 'record-page--drawer': isDrawer }"
    >
      <view
        class="record-tools"
        :class="{ 'record-tools--entry': capabilityAvailable && linkedEntryId }"
        data-scroll-offset
      >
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
              'record-progress__item--current': step.current,
            }"
            role="listitem"
            :aria-current="step.current ? 'step' : undefined"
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
        <BaseButton
          size="small"
          variant="ghost"
          text="保存草稿"
          :loading="savingDraft"
          :disabled="submitted || isSubmissionLocked() || savingDraft || !capabilityAvailable"
          @click="saveDraft"
        />
        <QuickFollowTargetCard
          v-if="isQuickFollowActive"
          :entry="selectedEntry"
          :headword="selectedEntry ? entryTitle(selectedEntry) : ''"
          :gloss-summary="entryGlossSummary"
          :target-group="targetGroup"
          :example="entryExample"
          :expanded="quickFormExpanded"
          :loading="entryLoading"
          :disabled="isSubmissionLocked()"
          @toggle-expand="toggleQuickFormExpand"
          @retry="loadEntry(linkedEntryId)"
          @clear="clearEntry"
        />
        <view
          v-else-if="capabilityAvailable && linkedEntryId"
          class="record-entry-context"
        >
          <view class="selected-entry">
            <text class="record-entry-context__label">
              这次录这个词
            </text>
            <view class="selected-entry__actions">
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
                variant="text"
                text="取消选词"
                :disabled="isSubmissionLocked()"
                @click="clearEntry"
              />
              <BaseButton
                v-if="selectedEntry && entryGlossSummary && !pane?.inlineRecord"
                size="extra-small"
                variant="text"
                text="免填表跟录（沿用原词大意）"
                :disabled="isSubmissionLocked()"
                @click="enableQuickFollow"
              />
            </view>
          </view>
          <EntryPhoneticGroup
            v-if="targetGroup"
            :group="targetGroup"
            compact
          />
          <template v-else>
            <RubyWordBlock
              v-if="selectedEntry"
              :writing="entryTitle(selectedEntry)"
              compact
            />
            <text v-else>
              已保留原词条关联
            </text>
            <text
              v-if="form.target_pron_id && selectedEntry"
              class="record-section__help"
            >
              指定读音暂不可用，请核对词条后再录。
            </text>
            <view class="selected-entry__summary">
              {{ selectedEntry ? selectedEntry.summary : '词条信息暂时无法读取，保存草稿或提交不会取消关联。' }}
            </view>
          </template>
          <text
            v-if="entryExample"
            class="selected-entry__example"
          >
            {{ entryExample }}
          </text>
        </view>
      </view>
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
        :show-error-message="false"
        scroll-to-first-error=""
      >
        <view class="required-flow">
          <view
            id="record-required-audio"
            class="record-section record-section--audio"
          >
            <view class="record-section__heading">
              <text class="record-section__title">
                录下这句乡音
              </text>
              <text class="record-section__help">
                说一个日常用的词或短句，最长 15 秒
              </text>
            </view>
            <view class="record-section__capture">
              <AudioCapture
                :key="dialectOwnerScope"
                ref="audioCapture"
                compact
                :audio="previewAudio"
                retain-on-rerecord
                :disabled="isSubmissionLocked()"
                :invalid="Boolean(audio.invalid || (audio.path && fieldErrors.audio_url))"
                @change="onAudioChange"
                @clear="clearAudio"
                @error="onAudioError"
              />
            </view>
            <view
              v-if="audio.path && !audio.invalid"
              class="record-audio-versions"
            >
              <text
                class="record-section__help"
                role="status"
              >
                {{ preparationNotice }}
              </text>
              <view
                v-if="preparedAudio || form.audio_selection"
                class="record-audio-selection"
              >
                <text class="record-section__help">
                  {{ preparedAudio && form.audio_selection ? '当前使用处理版' : '当前试听原音' }}
                </text>
                <BaseButton
                  variant="text"
                  size="small"
                  :disabled="isSubmissionLocked()"
                  :text="form.audio_selection ? '切回原音' : '使用处理版'"
                  @click="selectPreparation(form.audio_selection ? 'original' : 'prepared')"
                />
              </view>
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
            class="record-parameters"
            :class="{ 'record-parameters--last': isQuickFollowActive && !quickFormExpanded }"
          >
            <view
              id="record-required-dialect"
              class="record-section"
            >
              <BaseButton
                size="small"
                :variant="form.record_for_elder ? 'primary' : 'ghost'"
                :aria-pressed="String(!!form.record_for_elder)"
                :disabled="!draftReady || isSubmissionLocked() || submitted"
                :text="form.record_for_elder ? '代录中 · 切回本人发音' : '帮长辈代录'"
                @click="toggleElderRecording"
              />
              <text
                v-if="form.record_for_elder"
                class="record-section__help"
                role="status"
              >
                请按长辈的发音选口音。这不会更改你的主口音，每条录音都需征得长辈同意。
              </text>
              <BaseButton
                v-if="clueDialect && !form.usage_dialect_id"
                variant="ghost"
                size="small"
                :disabled="!draftReady || isSubmissionLocked() || submitted"
                :text="'确认使用搜索地区 · ' + clueDialect.name"
                @click="onDialectChange({ value: clueDialect.id })"
              />
              <t-cell
                :title="form.record_for_elder ? '长辈的口音' : '方言点（口音）'"
                role="button"
                aria-label="选择方言点"
                tabindex="0"
                required
                :note="isDrawer ? '' : selectedDialectLabel"
                :description="isDrawer ? selectedDialectLabel : ''"
                :bordered="false"
                custom-style="padding: var(--space-2); background: transparent;"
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
                可选择你能确定的上一级方言范围。
              </view>
            </view>
          </view>

          <view
            v-show="!isQuickFollowActive || quickFormExpanded || !quickGlossMatchesSource"
            id="record-required-gloss"
            class="record-section"
          >
            <BaseField
              :model-value="form.original_gloss"
              :disabled="isSubmissionLocked()"
              name="original_gloss"
              type="textarea"
              label="大意"
              :autosize="isDrawer ? { minHeight: 44 } : false"
              required
              :maxlength="300"
              placeholder="例如：害怕，遇到危险时说"
              @update:model-value="updateFormField('original_gloss', $event)"
              @change="clearFieldError('original_gloss')"
            />
            <view
              v-if="initialPrefillGloss && form.original_gloss === initialPrefillGloss"
              class="field-hint"
            >
              由查词带入，请核对大意后再投稿。
            </view>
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
          v-show="!isQuickFollowActive || quickFormExpanded"
          v-model:value="optionalSections"
          class="record-optional"
          theme="card"
        >
          <t-collapse-panel
            value="optional"
            header="补充专业田野备注（选填）"
            header-right-content="类型、地点、写法与来源"
          >
            <view class="optional-fields">
              <view
                class="record-section record-type"
                role="group"
                aria-label="语料类型"
              >
                <text class="record-section__title">
                  语料类型
                </text>
                <view class="record-type__options">
                  <BaseButton
                    v-for="(label, key) in recordingTypes"
                    :key="key"
                    :text="label"
                    size="small"
                    shape="rectangle"
                    :variant="form.recording_type === key ? 'primary' : 'text'"
                    :aria-pressed="String(form.recording_type === key)"
                    :disabled="isSubmissionLocked() || submitted"
                    @click="updateFormField('recording_type', key)"
                  />
                </view>
              </view>
              <view
                v-if="form.recording_type === 'word'"
                class="record-section"
              >
                <RecordingReadingType
                  :model-value="form.reading_type"
                  :disabled="isSubmissionLocked() || submitted"
                  @update:model-value="chooseReadingType"
                />
              </view>

              <view
                class="record-section record-location"
              >
                <text class="record-section__title">
                  录制地点（选填）
                </text>
                <RecordingPlaceField
                  :place-id="form.recorded_place_id"
                  :disabled="isSubmissionLocked() || submitted"
                  @update:place-id="chooseRecordedPlace"
                  @town="townId = $event"
                />
                <PrivatePlacePicker
                  v-if="draftReady && townId && townId === form.recorded_place_id"
                  :key="townId + '-' + submissionViewVersion"
                  :town-id="townId"
                  :value="privatePlace"
                  :disabled="isSubmissionLocked() || submitted"
                  @change="choosePrivatePlace"
                />
                <AccentPlaceChoices
                  v-if="recordingAccentPlace"
                  :place="recordingAccentPlace"
                  :dialects="dialects"
                  :value="form.usage_dialect_id"
                  :disabled="isSubmissionLocked() || submitted"
                  recording
                  @select="chooseRecommendedAccent"
                />
                <text
                  v-if="recordedPlaceError"
                  class="field-error"
                  role="alert"
                >
                  {{ recordedPlaceError }}
                </text>
                <view
                  v-if="canUsePrivateLocation"
                  class="record-location__private"
                >
                  <text class="record-section__title">
                    精确位置（选填）
                  </text>
                  <text class="record-section__help">
                    如果这段声音在当前位置录制，可主动授权读取一次设备位置。坐标仅你和获授权管理员可查看，可在录音详情撤销。
                  </text>
                  <view class="record-draft-actions">
                    <BaseButton
                      v-if="!privateLocation"
                      size="small"
                      variant="ghost"
                      :loading="privateLocationLoading"
                      :disabled="!draftReady || isSubmissionLocked() || submitted"
                      text="授权获取一次位置"
                      @click="capturePrivateLocation"
                    />
                    <BaseButton
                      v-if="privateLocation || privateLocationLoading"
                      size="small"
                      variant="ghost"
                      :disabled="isSubmissionLocked()"
                      :text="privateLocationLoading ? '取消获取位置' : '清除精确位置'"
                      @click="clearCoordinates"
                    />
                  </view>
                  <text
                    v-if="privateLocationStatus"
                    class="record-section__help"
                    aria-live="polite"
                  >
                    {{ privateLocationStatus }}
                  </text>
                </view>
              </view>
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
                label="读音记法"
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
                  aria-label="查找词条"
                  aria-role="searchbox"
                  confirm-type="search"
                  placeholder="按写法或大意搜索"
                  @update:model-value="updateEntryKeyword"
                  @confirm="searchEntries"
                />
                <BaseButton
                  size="small"
                  variant="ghost"
                  :loading="entrySearching"
                  icon="search"
                  aria-label="查找可关联词条"
                  title="查找可关联词条"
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
                  :tabindex="isSubmissionLocked() ? -1 : 0"
                  @keydown.enter.space.prevent="selectEntry(entry)"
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
            :on-behalf="form.record_for_elder === true"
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
          <text class="record-section__help">
            草稿仅保存在当前设备，不会公开。
          </text>
        </view>
        <view class="record-submit__actions">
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
            :text="submitLabel"
            @click="submit"
          />
        </view>
      </BaseForm>

      <DialectSelector
        v-if="capabilityAvailable && !isSubmissionLocked()"
        v-model:visible="dialectPickerVisible"
        :value="form.usage_dialect_id"
        :dialects="dialects"
        :default-dialect="form.record_for_elder ? null : preferredDialect()"
        :allow-profile-fallback="false"
        :use-recent="!form.record_for_elder"
        :owner-scope="dialectOwnerScope"
        title="选择方言点"
        @change="onDialectChange"
      />
    </view>
  </AppShell>
</template>

<script>
import sanitizeInitialGloss from '@/utils/initialGloss';
import TCell from '@tdesign/uniapp/cell/cell.vue';
import TCollapse from '@tdesign/uniapp/collapse/collapse.vue';
import TCollapsePanel from '@tdesign/uniapp/collapse-panel/collapse-panel.vue';
import RubyWordBlock from '@/components/lexicon/RubyWordBlock.vue';
import EntryPhoneticGroup from '@/components/lexicon/EntryPhoneticGroup.vue';
import { groupEntryPhonetics } from '@/utils/entryPhoneticGrouper';
import { useDialectCapabilities } from '@/services/dialectCapabilities';
import { isH5Runtime, isWechatMiniProgram } from '@/services/platform';
import AccentPlaceChoices from '@/components/AccentPlaceChoices.vue';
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
import RecordingPlaceField from '@/components/RecordingPlaceField.vue';
import { uploadFile } from '@/services/file';
import { confirm, notify, notifySuccess } from '@/services/feedback';
import { contributionSuccessMessage } from '@/services/contributionStatus';
import { markRecordingSubmitted } from '@/services/recordingSubmissionFeedback';
import { readAppSession } from '@/services/session';
import { listAllDialects } from '@/services/guantou';
import {
  goRecordingDetail, goRecordingDrafts, openPage, ROUTES,
} from '@/services/navigation';
import {
  createRecordingDraftId, saveInterruptedRecordingDraft,
  draftOwner, listRecordingDrafts, saveRecordingDraft, restoreRecordingDraft, deleteRecordingDraft,
} from '@/services/recordingDrafts';
import { releaseDraftAudioUrl } from '@/services/recordingDraftAudio';
import RecordingReadingType from '@/components/RecordingReadingType.vue';
import { recordingReadingType } from '@/services/recordingReadingType';
import {
  canReadRecordingLocation, recordingPlaceId, requestRecordingLocation,
} from '@/services/recordingLocation';
import { registerAxisGuard } from '@/services/axisNavigation';
import { dialectBreadcrumb } from '@/utils/dialectTree';
import { CAPABILITIES, ensureCapability } from '@/services/capabilities';
import { PRODUCT_EVENTS, trackProductEvent } from '@/services/productAnalytics';
import { loadAccentCatalog } from '@/services/accentCatalog';
import { bindPromptCheck } from '@/services/recordings/quickPrompt';
import ContributionEditor from './components/ContributionEditor.vue';
import ExistingEntries from './components/ExistingEntries.vue';
import PrivatePlacePicker from './components/PrivatePlacePicker.vue';
import QuickFollowTargetCard from './components/QuickFollowTargetCard.vue';
import { prepareRecordingAudio, removePreparedAudio } from './services/audioPreparation';
import { completePrompt, promptCompleted } from './services/promptReceipts';

// Register only the session membership check when the editor is first loaded.
bindPromptCheck(promptCompleted);

function emptyAudio() {
  return {
    path: '', name: '', durationMs: 0, origin: '', invalid: false,
  };
}

function validEntryId(id) {
  if (typeof id === 'number') return Number.isSafeInteger(id) && id > 0;
  return typeof id === 'string' && /^[1-9]\d{0,17}$/u.test(id);
}

function mergeSavedAudio(current, saved) {
  return {
    ...current,
    ...saved,
    path: saved.available === false ? '' : saved.path || current.path,
    durationMs: current.durationMs || saved.durationMs || 0,
  };
}

const preparationReasons = {
  short: '这段录音较短，保留原音。',
  long: '本机处理支持最长 30 秒，投稿可继续使用原音。',
  uncertain: '已保留原音，以免裁掉可能的字音。',
  unchanged: '没有找到适合裁剪或减弱的首尾背景，保留原音。',
  size: '处理版会超过上传体积限制，保留原音。',
  unavailable: '当前设备或音频格式暂不支持本机处理，投稿可继续使用原音。',
  format: '这段音频的格式暂不适合本机处理，投稿可继续使用原音。',
};

export default {
  components: {
    ContributionEditor,
    ExistingEntries,
    EntryPhoneticGroup,
    RubyWordBlock,
    AccentPlaceChoices,
    AppShell,
    RecordingSpeakerDeclaration,
    RecordingReadingType,
    RecordingPlaceField,
    PrivatePlacePicker,
    QuickFollowTargetCard,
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
  inject: { pane: { from: 'detailPane', default: null } },
  setup() { return { features: useDialectCapabilities() }; },
  data() {
    return {
      promptEntry: null,
      editorTab: 'record',
      recordOpened: true,
      recordingTypes: {
        word: '词', phrase: '短语', example: '例句', other: '其他',
      },
      editorPosting: false,
      openedEditor: false,
      draftCount: 0,
      form: {
        target_pron_id: '',
        usage_dialect_id: '',
        recorded_place_id: null,
        original_gloss: '',
        original_writing: '',
        original_pronunciation: '',
        citation: '',
        rights_statement: '',
        record_for_elder: false,
        speaker_consent_source: '',
        speaker_label: '',
        recording_type: 'word',
        reading_type: '',
        audio_selection: '',
      },
      rules: {
        original_gloss: [{ required: true, message: '请简单说明录音的大意' }],
      },
      audio: emptyAudio(),
      preparedAudio: null,
      preparationNotice: '',
      preparationVersion: 0,
      preparedInUse: '',
      pendingPreparedRemoval: null,
      fieldErrors: {},
      validationTarget: '',
      optionalSections: [],
      dialects: [],
      automaticDialectId: null,
      dialectChosen: false,
      dialectsLoading: false,
      dialectsError: '',
      dialectPickerVisible: false,
      accentPlaces: null,
      accentPlacesLoading: false,
      accentPlaceCode: '',
      entryKeyword: '',
      clueDialectId: null,
      entryCandidates: [],
      entrySearching: false,
      selectedEntry: null,
      linkedEntryId: null,
      quickFollowMode: false,
      quickFormExpanded: false,
      initialPrefillGloss: '',
      correctionSenseId: null,
      circleId: null,
      entryLoading: false,
      entryLoadVersion: 0,
      submitting: false,
      validatingSubmission: false,
      draftId: '',
      reservedDraftId: '',
      circleDialectId: null,
      ownerScope: '',
      editorActive: false,
      returnToDrafts: false,
      savingDraft: false,
      draftMessage: '',
      draftReady: false,
      submissionViewVersion: 0,
      draftTimer: null,
      draftSavePromise: null,
      savedDraftSignature: '',
      submitted: false,
      capabilityAvailable: true,
      townId: null,
      privatePlace: null,
      privateLocation: null,
      privateLocationLoading: false,
      privateLocationStatus: '',
      privateLocationVersion: 0,
    };
  },
  computed: {
    isDrawer() { return this.pane?.key === 'record'; },
    previewAudio() {
      return this.form.audio_selection === 'prepared' && this.preparedAudio
        ? { ...this.preparedAudio, origin: this.audio.origin } : this.audio;
    },
    pageTitle() {
      return { write: '写专栏', correct: '补词与纠错', record: '录语料' }[this.editorTab];
    },
    contributionTabs() {
      const tabs = [{ key: 'record', text: '录乡音', icon: 'microphone' }];
      if (this.features.hasEntryCreate || this.features.hasCorrections || this.editorTab === 'correct') {
        tabs.push({ key: 'correct', text: '补词与纠错', icon: 'edit' });
      }
      if ((this.features.hasArticleWrite && (isH5Runtime() || isWechatMiniProgram())) || this.editorTab === 'write') {
        tabs.push({ key: 'write', text: '写专栏', icon: 'file' });
      }
      return tabs;
    },
    targetGroup() {
      if (!this.selectedEntry) return null;
      const groups = groupEntryPhonetics(this.selectedEntry).filter((group) => group.variant);
      if (!this.form.target_pron_id && groups.length !== 1) return null;
      const group = this.form.target_pron_id
        ? groups.find(({ variant }) => String(variant.id) === String(this.form.target_pron_id))
        : groups[0];
      if (!group) return null;
      return {
        ...group,
        senses: group.senses.slice(0, 1).map((sense) => ({
          ...sense, examples: sense.examples?.slice(0, 1), compounds: [],
        })),
      };
    },
    entryExample() {
      const sample = this.targetGroup?.senses[0]?.examples?.[0];
      return typeof sample === 'string' ? sample : sample?.content || sample?.text || sample?.writing || '';
    },
    entryGlossSummary() {
      return this.resolveEntryGloss(this.selectedEntry);
    },
    quickGlossMatchesSource() {
      return Boolean(this.entryGlossSummary)
        && String(this.form.original_gloss || '').trim() === this.entryGlossSummary;
    },
    isQuickFollowActive() {
      return Boolean(this.quickFollowMode && this.capabilityAvailable && this.linkedEntryId);
    },
    canUsePrivateLocation: canReadRecordingLocation,
    recordedPlaceError() {
      const error = this.fieldErrors.recorded_place_id || this.fieldErrors.private_location;
      if (this.fieldErrors.private_location) return '未能保存私密地点，请重新选择或清除后再试。';
      return error?.message || (typeof error === 'string' ? error : '');
    },
    recordingAccentPlace() {
      return this.accentPlaces?.find(({ code }) => code === this.accentPlaceCode) || null;
    },
    requiredSteps() {
      const steps = [
        {
          key: 'audio', number: 1, label: '录音', complete: Boolean(this.audio.path && !this.audio.invalid),
        },
        {
          key: 'dialect', number: 2, label: '方言点', complete: this.dialectAvailable(),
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
    submitLabel() {
      if (this.submitted) return '已提交';
      return this.canContinuePrompt(this.linkedEntryId, this.form.usage_dialect_id)
        ? '同意并提交，继续下一题' : '同意并提交审核';
    },
    recordSubmitHint() {
      const remaining = 3 - this.completedRequiredSteps;
      if (remaining) return `还差 ${remaining} 项必要信息`;
      return this.form.speaker_consent_source
        ? '信息和授权已确认，可以提交审核' : '三项必要信息已齐，请确认发声人授权';
    },
    primaryDialect() {
      const { user } = readAppSession();
      if (this.ownerScope && this.ownerScope !== `user:${user?.id}`) return null;
      return user?.primary_dialect || null;
    },
    dialectOwnerScope() {
      return readAppSession().id || 'guest';
    },
    selectedDialectLabel() {
      const dialect = this.catalogDialect(this.form.usage_dialect_id);
      if (dialect) return dialectBreadcrumb(dialect, this.dialects);
      if (this.form.record_for_elder && !this.form.usage_dialect_id) return '请确认长辈的口音';
      if (this.dialects.length && (this.form.usage_dialect_id || this.circleDialectId !== null)) {
        return '原口音不可用';
      }
      return '请选择已知范围';
    },
    clueDialect() {
      return this.clueDialectId ? this.catalogDialect(this.clueDialectId) : null;
    },
    suggestedDialect() {
      if (this.form.record_for_elder || !this.draftReady || this.dialectsLoading
        || this.dialectsError || this.dialectAvailable()) return null;
      return this.preferredDialect();
    },
  },
  watch: {
    form: { deep: true, handler() { this.scheduleDraft(); } },
    audio: { deep: true, handler() { this.scheduleDraft(); } },
    linkedEntryId() { this.scheduleDraft(); },
    recordedPlaceError(message) {
      if (message) {
        this.optionalSections = ['optional'];
        if (this.quickFollowMode) this.quickFormExpanded = true;
      }
    },
    primaryDialect() { if (this.ownerScope) this.applyDefaultDialect(); },
    dialectOwnerScope(id) { this.updateDraftCount(); this.checkEditorOwner(id === 'guest' ? '' : `user:${id}`); },
  },
  async onLoad(options = {}) {
    this.releaseAxisGuard = registerAxisGuard(() => {
      if (this.captureBusy()) return '请先结束录音或完成文件选择';
      if (this.submitting || this.editorPosting || this.savingDraft) return '正在保存，请稍候';
      return '';
    });
    if (['correct', 'write'].includes(options.tab)) {
      this.recordOpened = false;
      this.editorTab = options.tab;
      const entryId = options.tab === 'correct' ? options.entry_id ?? null : null;
      if (entryId != null && !validEntryId(entryId)) {
        openPage(ROUTES.notFound, {}, { replace: true });
        return;
      }
      const context = { section: options.tab, entryId };
      if (entryId && validEntryId(options.sense_id)) {
        this.correctionSenseId = String(options.sense_id);
        context.senseId = this.correctionSenseId;
      }
      if (!requireAuth('resume_page', context)) return;
      this.openedEditor = true;
      if (entryId) this.loadEntry(entryId);
      return;
    }
    await this.startRecording(options);
  },
  onShow() {
    this.editorActive = true;
    this.updateDraftCount();
    if (this.returnToDrafts) {
      this.returnToDrafts = false;
      goRecordingDrafts();
      return;
    }
    this.disposeAuthEditor?.();
    this.disposeAuthEditor = registerAuthEditor(() => (this.editorTab === 'record'
      ? this.captureRecordingEditor() : this.$refs.contribution?.intent()));
    this.checkEditorOwner();
    if (this.ownerScope) this.applyDefaultDialect();
  },
  onHide() {
    this.editorActive = false;
    this.disposeAuthEditor?.();
    this.$refs?.audioCapture?.stopActiveSession();
    this.submissionViewVersion += 1;
    this.clearPrivateLocation();
    this.persistDirtyDraft({ canPresent: () => false });
  },
  onUnload() {
    this.releaseAxisGuard?.();
    this.editorActive = false;
    this.disposeAuthEditor?.();
    this.discardPreparation();
    this.submissionViewVersion += 1;
    this.clearPrivateLocation();
    this.entryLoadVersion += 1;
    clearTimeout(this.draftTimer);
    this.persistDirtyDraft({ canPresent: () => false })
      .finally(() => { releaseDraftAudioUrl(this.audio); });
  },
  methods: {
    updateDraftCount() {
      const { id } = readAppSession();
      this.draftCount = id ? listRecordingDrafts(`user:${id}`).length : 0;
    },
    captureBusy() {
      const capture = this.$refs?.audioCapture;
      return Boolean(capture && (capture.recording || capture.starting || capture.nativeSession
        || capture.stream || capture.selectingFile));
    },
    async switchEditor(tab) {
      if (this.isSubmissionLocked() || this.savingDraft || this.editorPosting
        || tab === this.editorTab) return;
      if (this.captureBusy()) {
        notify({ title: '请先结束录音或完成文件选择' });
        return;
      }
      if (this.editorTab === 'record') {
        this.$refs?.audioCapture?.stopPlayback?.();
        this.clearPrivateLocation();
        this.dialectPickerVisible = false;
        const version = this.submissionViewVersion;
        await this.persistDirtyDraft();
        if (version !== this.submissionViewVersion) return;
      }
      this.editorTab = tab;
      if (tab !== 'record') this.openedEditor = true;
      else if (!this.ownerScope) await this.startRecording({ entry_id: this.linkedEntryId });
    },
    async startRecording(options = {}) {
      this.recordOpened = true;
      this.promptEntry = options.prompt === '1' && validEntryId(options.entry_id)
        ? { entry: String(options.entry_id), dialect: String(options.dialect_id) } : null;
      const context = { page: 'record' };
      if (options.entry_id) context.entryId = options.entry_id;
      if (options.pron_id) context.pronId = options.pron_id;
      const quick = String(options.quick || '') === '1' && validEntryId(options.entry_id);
      if (options.dialect_id && !quick) context.dialectId = options.dialect_id;
      if (options.circle_id) context.circleId = options.circle_id;
      if (options.draft_id) context.draftId = options.draft_id;
      if (quick) context.quick = '1';
      const initialGloss = !options.entry_id && !options.draft_id
        ? sanitizeInitialGloss(options.initial_gloss) : '';
      if (initialGloss) context.initialGloss = initialGloss;
      if (typeof options.clue === 'string') context.clue = options.clue.trim().slice(0, 120);
      if (validEntryId(options.clue_dialect)) context.clueDialect = options.clue_dialect;
      if (!requireAuth('record_recording', context)) return;
      this.capabilityAvailable = ensureCapability(CAPABILITIES.RECORDING, 'record');
      if (!this.capabilityAvailable) return;
      this.ownerScope = draftOwner();
      const resume = takeResumedEditor('record_recording', {
        ...(options.entry_id ? { entryId: options.entry_id } : {}),
        ...(context.dialectId ? { dialectId: context.dialectId } : {}),
        ...(options.draft_id ? { draftId: options.draft_id } : {}),
        ...(context.clue ? { clue: context.clue } : {}),
      });
      const draftId = resume?.draftId || options.draft_id;
      const entryId = resume?.entryId || options.entry_id;
      const prefillGloss = !entryId && !draftId
        ? sanitizeInitialGloss(resume?.initialGloss ?? options.initial_gloss)
        : '';
      this.initialPrefillGloss = '';
      this.quickFollowMode = String(resume?.quick || options.quick || '') === '1'
        && validEntryId(entryId);
      this.quickFormExpanded = false;
      const pronId = resume?.pronId || options.pron_id;
      if (entryId && /^[1-9]\d*$/u.test(pronId)) this.form.target_pron_id = String(pronId);
      // Older quick links include the *source* recording's region.
      const dialectId = this.quickFollowMode ? null : resume?.dialectId ?? options.dialect_id;
      this.circleId = resume?.circleId || options.circle_id || null;
      // A phonetic clue goes only to the finder. A separate meaning hint may prefill the editor.
      const clue = resume?.clue || context.clue;
      const region = resume?.clueDialect || context.clueDialect;
      if (!draftId && !entryId && dialectId == null && (clue || region)) {
        this.entryKeyword = clue || '';
        this.clueDialectId = region;
        this.optionalSections = ['optional'];
        this.dialectChosen = true;
      }
      if (draftId) this.dialectChosen = true;
      else if (dialectId != null) {
        // Keep an unavailable or malformed link distinct from an unscoped recording.
        const id = Number(dialectId);
        this.circleDialectId = /^[1-9]\d*$/u.test(dialectId) && Number.isSafeInteger(id) ? id : '';
      }
      await this.loadDialects();
      if (draftOwner() !== this.ownerScope) return;
      let restoredLocalDraft = false;
      if (draftId) {
        await this.restoreDraft(draftId);
        restoredLocalDraft = true;
      } else if (entryId) {
        const matchingDraft = listRecordingDrafts(this.ownerScope)
          .filter((draft) => String(draft.entryId) === String(entryId)
            && (!pronId || String(draft.form?.target_pron_id) === String(pronId))
          && (dialectId == null || Number(draft.form?.usage_dialect_id) === this.circleDialectId))
          .sort((left, right) => (right.updatedAt || 0) - (left.updatedAt || 0))[0];
        if (matchingDraft) await this.restoreDraft(matchingDraft.id);
        else if (String(this.linkedEntryId) !== String(entryId)
          || (!this.entryLoading && !this.selectedEntry)) this.loadEntry(entryId);
      } else if (dialectId == null && !clue && !region) {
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
          if (restore) {
            await this.restoreDraft(latestDraft.id);
            restoredLocalDraft = true;
          } else if (await confirm({
            title: '放弃这份草稿？',
            content: '放弃后将删除这份草稿及其临时音频，文字也无法恢复。',
            confirmText: '放弃草稿',
            cancelText: '保留草稿',
            danger: true,
          })) {
            if (draftOwner() !== this.ownerScope) return;
            await deleteRecordingDraft(latestDraft.id, this.ownerScope);
            this.updateDraftCount();
          }
        }
      }
      if (draftOwner() !== this.ownerScope) return;
      if (prefillGloss && !entryId && !this.linkedEntryId && !restoredLocalDraft && !this.draftId
        && !String(this.form.original_gloss || '').trim()) {
        this.form.original_gloss = prefillGloss;
        this.initialPrefillGloss = prefillGloss;
        this.clearFieldError('original_gloss');
      }
      this.savedDraftSignature = this.draftSignature();
      this.draftReady = true;
    },
    checkEditorOwner(current) {
      if (!this.ownerScope || (current ?? draftOwner()) === this.ownerScope) return;
      this.ownerScope = '';
      this.submissionViewVersion += 1;
      this.$refs?.audioCapture?.stopActiveSession?.();
      clearTimeout(this.draftTimer);
      this.draftReady = false;
      releaseDraftAudioUrl(this.audio);
      this.audio = emptyAudio();
      this.discardPreparation();
      this.form = Object.fromEntries(Object.keys(this.form).map((key) => [key, '']));
      this.form.recorded_place_id = null;
      this.accentPlaceCode = '';
      this.clearPrivateLocation();
      this.resetEntrySelection();
      this.initialPrefillGloss = '';
      this.draftId = '';
      this.reservedDraftId = '';
      this.dialectPickerVisible = false;
      this.draftMessage = '账号已切换，请重新打开录音页';
      if (this.editorActive) goRecordingDrafts();
      else this.returnToDrafts = true;
    },
    captureRecordingEditor() {
      if (!this.draftReady || this.submitted || this.ownerScope !== draftOwner()) return null;
      const context = {
        page: 'record', entryId: this.linkedEntryId, dialectId: this.form.usage_dialect_id,
      };
      if (this.circleId) context.circleId = this.circleId;
      if (this.form.target_pron_id) context.pronId = this.form.target_pron_id;
      if (this.quickFollowMode && this.linkedEntryId) context.quick = '1';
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
      else if (!this.linkedEntryId && this.initialPrefillGloss
        && this.form.original_gloss === this.initialPrefillGloss) {
        context.initialGloss = this.initialPrefillGloss;
      }
      return { action: 'record_recording', context };
    },
    ensureDraftId() {
      if (!this.reservedDraftId) this.reservedDraftId = this.draftId || createRecordingDraftId();
      return this.draftId || this.reservedDraftId;
    },
    isSubmissionLocked() {
      return this.validatingSubmission || this.submitting;
    },
    chooseReadingType(value) {
      this.updateFormField('reading_type', value === 'unknown' ? '' : value);
    },
    updateFormField(field, value) {
      if (!this.isSubmissionLocked()) this.form[field] = value;
    },
    updateEntryKeyword(value) {
      if (this.isSubmissionLocked()) return;
      this.entryKeyword = value;
      this.entryCandidates = [];
    },
    openDialectPicker() {
      if (!this.isSubmissionLocked()) this.dialectPickerVisible = true;
    },
    chooseRecordedPlace(value, place) {
      if (this.isSubmissionLocked() || this.submitted) return;
      if (recordingPlaceId(value) !== this.form.recorded_place_id) {
        this.privatePlace = null;
        this.townId = null;
        this.clearFieldError('private_location');
      }
      this.form.recorded_place_id = recordingPlaceId(value);
      this.clearFieldError('recorded_place_id');
      this.accentPlaceCode = this.form.recorded_place_id
        && recordingPlaceId(place?.id) === this.form.recorded_place_id
        && typeof place?.code === 'string' ? place.code : '';
      if (this.accentPlaceCode && !this.accentPlaces) this.loadRecordingAccentPlaces();
    },
    async loadRecordingAccentPlaces() {
      if (this.accentPlacesLoading) return;
      this.accentPlacesLoading = true;
      try {
        const catalog = await loadAccentCatalog();
        this.accentPlaces = catalog.places;
      } catch {
        // Recording place and manual dialect selection remain available.
        this.accentPlaces = null;
      } finally {
        this.accentPlacesLoading = false;
      }
    },
    chooseRecommendedAccent(code) {
      if (this.isSubmissionLocked() || this.submitted || this.ownerScope !== draftOwner()) return;
      const place = this.accentPlaces?.find((item) => item.code === this.accentPlaceCode);
      const matchesPlace = place?.sub_areas?.length
        ? place.sub_areas.some(({ dialect_leaf: candidate }) => code === candidate)
        : code === place?.default_dialect;
      if (!code || !matchesPlace) return;
      const dialect = this.dialects.find(({ qualified_code: candidate }) => code === candidate);
      if (dialect?.id) this.onDialectChange({ value: dialect.id });
    },
    choosePrivatePlace(place) {
      if (!this.draftReady || this.isSubmissionLocked() || this.submitted
        || this.ownerScope !== draftOwner()) return;
      if (place && (!recordingPlaceId(place.id) || place.townId !== this.townId
        || place.townId !== this.form.recorded_place_id)) return;
      this.privatePlace = place;
      this.clearFieldError('private_location');
    },
    clearPrivateLocation() {
      this.privatePlace = null;
      this.clearCoordinates();
    },
    clearCoordinates() {
      this.clearFieldError('private_location');
      this.privateLocationVersion += 1;
      this.privateLocation = null;
      this.privateLocationLoading = false;
      this.privateLocationStatus = '';
    },
    async capturePrivateLocation() {
      if (!this.draftReady || this.isSubmissionLocked() || this.submitted
        || this.privateLocationLoading || !this.canUsePrivateLocation
        || this.ownerScope !== draftOwner()) return;
      this.clearCoordinates();
      const { privateLocationVersion, ownerScope } = this;
      const current = () => this.privateLocationVersion === privateLocationVersion
        && this.ownerScope === ownerScope && ownerScope === draftOwner();
      this.privateLocationLoading = true;
      try {
        const location = await requestRecordingLocation();
        if (!current()) return;
        this.privateLocation = location;
        this.privateLocationStatus = '位置已获取，将随本次投稿提交。';
      } catch (error) {
        if (current()) this.privateLocationStatus = error.message;
      } finally {
        if (current()) this.privateLocationLoading = false;
      }
    },
    async restoreDraft(id) {
      try {
        const draft = await restoreRecordingDraft(id, this.ownerScope);
        if (draftOwner() !== this.ownerScope) {
          releaseDraftAudioUrl(draft.audio);
          return;
        }
        this.draftId = draft.id;
        const restoredForm = Object.fromEntries(Object.entries(draft.form || {})
          .filter(([key]) => Object.prototype.hasOwnProperty.call(this.form, key)));
        this.dialectChosen = true;
        this.form = {
          ...this.form,
          usage_dialect_id: '',
          ...restoredForm,
          record_for_elder: restoredForm.record_for_elder === true,
          recorded_place_id: recordingPlaceId(restoredForm.recorded_place_id),
          reading_type: recordingReadingType(restoredForm.reading_type) === 'unknown' ? '' : restoredForm.reading_type,
        };
        if (this.form.record_for_elder) this.form.speaker_consent_source = '';
        this.accentPlaceCode = '';
        this.clearPrivateLocation();
        this.discardPreparation();
        this.audio = draft.audio || emptyAudio();
        if (!this.audio.path || draft.audioInvalid) {
          this.form.audio_selection = '';
          this.draftMessage = '文字已恢复，音频不可用，请重新选择或录制';
        } else {
          this.form.audio_selection = restoredForm.audio_selection === 'prepared' ? 'prepared' : '';
          this.prepareAudio({ restoring: true });
        }
        const keepQuick = Boolean(this.quickFollowMode && draft.entryId);
        this.clearEntry();
        this.quickFollowMode = keepQuick;
        // A legacy draft may contain the source dialect as an automatic default.
        if (keepQuick) this.form.usage_dialect_id = '';
        this.form.target_pron_id = draft.form?.target_pron_id || '';
        if (draft.entryId) this.loadEntry(draft.entryId);
      } catch (error) { notify({ title: error.message }); }
    },
    async goRecordingDrafts() {
      if (this.isSubmissionLocked() || this.editorPosting || this.savingDraft) return;
      if (this.captureBusy()) {
        notify({ title: '请先结束录音或完成文件选择' });
        return;
      }
      this.$refs?.audioCapture?.stopPlayback?.();
      const version = this.submissionViewVersion;
      await this.persistDirtyDraft();
      if (version === this.submissionViewVersion) goRecordingDrafts();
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
        !['usage_dialect_id', 'recording_type', 'record_for_elder'].includes(key) && String(value || '').trim()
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
        this.updateDraftCount();
        if (draft.audio && this.audio.path === audioPath) {
          this.audio = mergeSavedAudio(this.audio, draft.audio);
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
          revision: draft.revision,
          message,
          sourceAudioPath: audioPath,
          audioPath: draft.audio?.path || audioPath,
        };
      } catch (error) {
        if (error.persistedAudio && this.audio.path === audioPath) {
          this.audio = mergeSavedAudio(this.audio, error.persistedAudio);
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
    applyDefaultDialect() {
      if (this.quickFollowMode || !this.dialects.length || this.dialectsError || this.dialectChosen
        || this.isSubmissionLocked()) return;
      if (this.ownerScope && this.ownerScope !== draftOwner()) return;
      const current = this.form.usage_dialect_id;
      if (current && String(current) !== String(this.automaticDialectId)) return;
      const target = this.circleDialectId === null
        ? this.preferredDialect() : this.catalogDialect(this.circleDialectId);
      this.automaticDialectId = target?.id || '';
      this.form.usage_dialect_id = this.automaticDialectId;
      if (this.automaticDialectId) this.clearFieldError('usage_dialect_id');
    },
    async loadDialects() {
      if (this.dialectsLoading || this.isSubmissionLocked()) return;
      const owner = this.ownerScope;
      this.dialectsLoading = true;
      try {
        const dialects = await listAllDialects();
        if (owner !== this.ownerScope || (owner && draftOwner() !== owner)) return;
        if (!dialects.length) throw new Error('地区列表为空');
        this.dialects = dialects;
        this.dialectsError = '';
        this.applyDefaultDialect();
        if (this.catalogDialect(this.form.usage_dialect_id)) this.clearFieldError('usage_dialect_id');
      } catch (error) {
        if (owner === this.ownerScope) {
          this.dialectsError = '地区列表暂时无法读取，请重试。已填写的内容会保留。';
        }
      } finally {
        this.dialectsLoading = false;
      }
    },
    async loadEntry(id) {
      if (!validEntryId(id) || this.isSubmissionLocked()) return;
      this.entryLoadVersion += 1;
      const version = this.entryLoadVersion;
      const owner = String(readAppSession().id || '');
      const current = () => version === this.entryLoadVersion && owner === String(readAppSession().id || '')
        && String(this.linkedEntryId) === String(id);
      this.linkedEntryId = id;
      this.selectedEntry = null;
      this.entrySearching = false;
      this.entryLoading = true;
      try {
        const entry = await getEntry(id);
        if (current() && validEntryId(entry?.id) && String(entry.id) === String(id)) {
          this.selectedEntry = entry;
          if (this.quickFollowMode) this.applyQuickFollowGloss(entry);
        }
      } catch (error) {
        if (current() && this.editorTab === 'record') {
          if (returnFromUnavailable(error.statusCode)) return;
          if (this.quickFollowMode) this.expandQuickForm();
          notify({ title: '原词条暂时无法读取，关联已保留', icon: 'none' });
        }
      } finally {
        if (version === this.entryLoadVersion) this.entryLoading = false;
      }
    },
    toggleElderRecording() {
      if (!this.draftReady || this.isSubmissionLocked() || this.submitted
        || this.ownerScope !== draftOwner()) return;
      if (this.captureBusy()) {
        notify({ title: '请先结束录音或完成文件选择' });
        return;
      }
      this.form.record_for_elder = !this.form.record_for_elder;
      this.setSpeakerConsent('');
      this.clearPrivateLocation();
      // A change of speaker requires an explicit choice, including when a
      // profile or a linked task supplies a default after this interaction.
      this.onDialectChange({ value: '' });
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
      this.discardPreparation();
      this.form.audio_selection = audio?.path && !audio.invalid ? 'prepared' : '';
      if (this.audio.path && this.audio.path !== audio?.path) this.clearPrivateLocation();
      this.audio = { ...emptyAudio(), ...audio };
      this.clearFieldError('audio_url');
      if (this.audio.path && !this.audio.invalid) this.prepareAudio();
    },
    clearAudio() {
      if (this.isSubmissionLocked()) return;
      this.clearPrivateLocation();
      this.setSpeakerConsent('');
      this.discardPreparation();
      this.form.audio_selection = '';
      this.audio = emptyAudio();
    },
    discardPreparation() {
      this.$refs?.audioCapture?.stopPlayback?.();
      this.preparationVersion += 1;
      const audio = this.preparedAudio;
      this.preparedAudio = null;
      this.preparationNotice = '';
      if (!audio) return;
      if (audio.path === this.preparedInUse) this.pendingPreparedRemoval = audio;
      else removePreparedAudio(audio);
    },
    selectPreparation(version) {
      if (this.isSubmissionLocked()) return;
      if (version === 'original') this.form.audio_selection = '';
      if (version === 'prepared' && this.preparedAudio?.path) this.form.audio_selection = 'prepared';
    },
    async prepareAudio({ restoring = false } = {}) {
      const {
        preparationVersion, submissionViewVersion, ownerScope, audio,
      } = this;
      const current = () => this.preparationVersion === preparationVersion
        && draftOwner() === ownerScope;
      this.preparationNotice = restoring && this.form.audio_selection === 'prepared'
        ? '正在从草稿原音恢复处理版…' : '正在本机检查首尾和背景声…';
      let result;
      try {
        result = await prepareRecordingAudio(audio);
      } catch {
        // Native draft persistence can move the original file during the first read.
        await this.draftSavePromise?.catch(() => {});
        if (!current()) return;
        if (this.audio.path && this.audio.path !== audio.path) {
          result = await prepareRecordingAudio(this.audio).catch(() => ({ reason: 'unavailable' }));
        }
      }
      if (!current()) {
        removePreparedAudio(result?.audio);
        return;
      }
      if (Number.isFinite(result?.originalDurationMs) && result.originalDurationMs > 0) {
        this.audio.durationMs = result.originalDurationMs;
      }
      const warning = result?.emptyVoiceWarning ? '清晰人声可能偏短，建议试听，听不清可重录。' : '';
      if (!result?.audio) {
        if (!restoring) this.form.audio_selection = '';
        if (restoring && this.form.audio_selection === 'prepared') {
          this.preparationNotice = '处理版未能恢复，已保留原音。可以切回原音投稿。';
          return;
        }
        const reason = preparationReasons[result?.reason];
        this.preparationNotice = warning ? `${warning}原音保留` : (reason || preparationReasons.unavailable);
        return;
      }
      this.preparedAudio = result.audio;
      const removed = result.audio.removedMs;
      const trim = removed ? `首尾共减少 ${(removed / 1000).toFixed(1)} 秒` : '';
      const noise = result.audio.denoised ? '轻度减弱背景声' : '';
      const volume = result.audio.normalized ? '已调高音量' : '';
      const length = result.audio.durationMs;
      const duration = Number.isFinite(length) && length > 0
        ? `处理后 ${(length / 1000).toFixed(1)} 秒` : '';
      this.preparationNotice = warning + [trim, noise, volume, duration, '原音保留'].filter(Boolean).join(' · ');
      if (!restoring && audio.origin === 'record') {
        await this.$nextTick();
        const capture = this.$refs?.audioCapture;
        if (current() && submissionViewVersion === this.submissionViewVersion && this.editorActive
          && this.editorTab === 'record' && this.form.audio_selection === 'prepared'
          && capture?.canPreview && !capture.playing && !this.isSubmissionLocked()) {
          capture.togglePlayback();
        }
      }
    },
    onAudioError(error) {
      notify({ title: error?.message || error?.errMsg || '录音失败，请重试', icon: 'none' });
    },
    onDialectChange(context = {}) {
      if (this.isSubmissionLocked()) return;
      this.dialectChosen = true;
      this.form.usage_dialect_id = context.value || '';
      this.clearFieldError('usage_dialect_id');
    },
    clearFieldError(field) {
      if (this.fieldErrors[field]) delete this.fieldErrors[field];
    },
    async searchEntries() {
      if (this.isSubmissionLocked() || this.linkedEntryId) return;
      const keyword = String(this.entryKeyword || '').trim();
      if (!keyword) {
        notify({ title: '先输入写法或大意', icon: 'none' });
        return;
      }
      this.entryLoadVersion += 1;
      const version = this.entryLoadVersion;
      const current = () => version === this.entryLoadVersion
        && keyword === this.entryKeyword.trim() && this.ownerScope === draftOwner();
      this.entrySearching = true;
      try {
        const response = await listEntries({ search: keyword, page_size: 6 });
        if (current()) this.entryCandidates = pageResults(response);
      } catch (error) {
        if (current()) notify({ title: '词条查找失败', icon: 'none' });
      } finally {
        if (version === this.entryLoadVersion) this.entrySearching = false;
      }
    },
    selectEntry(entry) {
      if (!validEntryId(entry?.id) || this.isSubmissionLocked()) return;
      this.entryLoadVersion += 1;
      this.entryLoading = false;
      this.entrySearching = false;
      this.form.target_pron_id = '';
      this.linkedEntryId = entry.id;
      this.selectedEntry = entry;
      this.entryCandidates = [];
    },
    resolveEntryGloss(entry = this.selectedEntry) {
      if (!entry) return '';
      const target = this.form.target_pron_id;
      const senses = (entry.senses || []).filter(Boolean);
      const usable = senses.filter((sense) => (!sense.status || sense.status === 'reviewed')
        && !sense.readingUncertain && typeof sense.gloss === 'string' && sense.gloss.trim());
      const specific = target && usable.find((sense) => (
        String(sense.bound_pronunciation_id) === String(target)
      ));
      const general = usable.find((sense) => sense.bound_pronunciation_id == null);
      // A summary can describe a different reading. Only use it for unsplit entries.
      const summary = senses.some((sense) => sense.bound_pronunciation_id != null
        || sense.readingUncertain || (sense.status && sense.status !== 'reviewed'))
        ? '' : entry.summary;
      const found = [specific?.gloss, summary, general?.gloss].find((value) => (
        typeof value === 'string' && value.trim() && value.trim() !== '待整理词条'
      ));
      return found ? found.trim().slice(0, 300) : '';
    },
    applyQuickFollowGloss(entry = this.selectedEntry) {
      if (!this.quickFollowMode || !this.form) return;
      if (String(this.form.original_gloss || '').trim()) return;
      const summary = this.resolveEntryGloss(entry);
      if (!summary) {
        this.expandQuickForm();
        return;
      }
      const wasClean = !this.draftId && !this.audio?.path
        && typeof this.draftSignature === 'function'
        && this.savedDraftSignature === this.draftSignature();
      this.form.original_gloss = summary;
      this.clearFieldError?.('original_gloss');
      if (wasClean) this.savedDraftSignature = this.draftSignature();
    },
    enableQuickFollow() {
      if (this.isSubmissionLocked() || !this.linkedEntryId) return;
      this.quickFollowMode = true;
      if (!this.dialectChosen) this.form.usage_dialect_id = '';
      this.quickFormExpanded = false;
      this.optionalSections = [];
      this.applyQuickFollowGloss();
    },
    expandQuickForm() {
      this.quickFormExpanded = true;
      const current = Array.isArray(this.optionalSections) ? this.optionalSections : [];
      if (!current.includes('optional')) {
        this.optionalSections = [...current, 'optional'];
      }
    },
    toggleQuickFormExpand() {
      if (this.isSubmissionLocked()) return;
      if (this.quickFormExpanded) {
        this.quickFormExpanded = false;
        this.optionalSections = [];
        return;
      }
      this.expandQuickForm();
    },
    clearEntry() {
      if (this.isSubmissionLocked()) return;
      this.resetEntrySelection();
    },
    resetEntrySelection() {
      this.quickFollowMode = false;
      this.quickFormExpanded = false;
      this.correctionSenseId = null;
      this.entryLoadVersion += 1;
      this.entryLoading = false;
      this.entrySearching = false;
      this.entryKeyword = '';
      this.form.target_pron_id = '';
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
      if (!this.form.speaker_consent_source || (this.form.record_for_elder
        && !['speaker_oral', 'speaker_written'].includes(this.form.speaker_consent_source))) {
        errors.speaker_consent_source = '请选择发声人及其同意方式';
      }
      this.fieldErrors = errors;
      if (errors.original_gloss && this.quickFollowMode && !this.quickFormExpanded) {
        this.expandQuickForm();
      }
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
    canContinuePrompt(entry, dialect) {
      return Boolean(this.promptEntry && this.promptEntry.entry === String(entry)
        && this.promptEntry.dialect === String(dialect));
    },
    async submit() {
      if (this.editorTab !== 'record' || !this.draftReady || this.submitted || this.submitting || this.savingDraft
        || this.validatingSubmission) return;
      if (this.captureBusy()) {
        notify({ title: '请先结束录音或完成文件选择' });
        return;
      }
      const prepared = this.form.audio_selection === 'prepared';
      if (prepared && !this.preparedAudio?.path) {
        notify({ title: '请等处理版恢复，或选用原音投稿' });
        return;
      }
      this.$refs?.audioCapture?.stopPlayback?.();
      // Block repeated taps without suppressing draft persistence while validating.
      this.validatingSubmission = true;
      this.dialectPickerVisible = false;
      if (this.privateLocationLoading) this.clearCoordinates();
      const { privateLocationVersion } = this;
      // Keep the audio, meaning, authorization and entry from one submission.
      const submission = {
        form: { ...this.form },
        audio: { ...(prepared ? this.preparedAudio : this.audio) },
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
      if (prepared) this.preparedInUse = submission.audio.path;
      clearTimeout(this.draftTimer);
      const requestOptions = { canPresent, loading: false, redirectOnUnauthorized: true };
      try {
        const savedDraft = await this.saveDraft({ silent: true, canPresent });
        if (!hasCurrentOwner()) return;
        // Native saveFile moves the temporary file; use its persisted location.
        const persistedPath = !prepared && savedDraft?.sourceAudioPath === submission.audio.path
          ? savedDraft.audioPath : submission.audio.path;
        const uploaded = await uploadFile(persistedPath, {
          ...requestOptions,
          formData: { purpose: 'recording' },
        });
        if (!hasCurrentOwner()) return;
        const payload = {
          audio_url: uploaded.url,
          publication_consent: 'public-display-v1',
          speaker_consent_source: submission.form.speaker_consent_source,
          speaker_label: submission.form.speaker_label || '',
          usage_dialect_id: Number(submission.form.usage_dialect_id),
          recording_type: submission.form.recording_type || 'word',
          ...((submission.form.recording_type || 'word') === 'word'
            && recordingReadingType(submission.form.reading_type) !== 'unknown'
            ? { reading_type: submission.form.reading_type } : {}),
          original_gloss: String(submission.form.original_gloss).trim(),
          duration_ms: Number(uploaded.duration_ms ?? submission.audio.durationMs ?? 0),
          rights_statement: String(submission.form.rights_statement || '').trim(),
          original_writing: String(submission.form.original_writing || '').trim(),
          original_pronunciation: String(submission.form.original_pronunciation || '').trim(),
          citation: String(submission.form.citation || '').trim(),
        };
        if (submission.entryId) payload.primary_entry_id = submission.entryId;
        const placeId = recordingPlaceId(submission.form.recorded_place_id);
        if (placeId) payload.recorded_place_id = placeId;
        const localId = placeId && this.privatePlace?.townId === placeId
          ? recordingPlaceId(this.privatePlace.id) : null;
        if ((this.privateLocation || localId)
          && privateLocationVersion === this.privateLocationVersion) {
          payload.private_location = {
            ...this.privateLocation,
            ...(localId ? { local_place_id: localId } : {}),
            consent: true,
          };
        }
        const submittedDraftId = this.draftId;
        const recording = await createRecording(payload, requestOptions);
        this.submitted = true;
        this.clearPrivateLocation();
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
            // Never remove a newer edit from another tab or an older version
            // that survived a quota failure during this submission.
            if (savedDraft?.restorable) {
              const { owner } = submission;
              const { revision } = savedDraft;
              const removed = await deleteRecordingDraft(submittedDraftId, owner, revision);
              cleanupFailed = removed === false;
            } else cleanupFailed = true;
            this.updateDraftCount();
          } catch (error) {
            cleanupFailed = true;
          }
        }
        if (!canPresent()) return;
        if (cleanupFailed) notify({ title: '乡音已提交，请手动清理旧草稿' });
        else notifySuccess(contributionSuccessMessage());
        if (validEntryId(recording.id)
          && this.canContinuePrompt(submission.entryId, submission.form.usage_dialect_id)) {
          completePrompt(submission.entryId, submission.form.usage_dialect_id, recording.id);
          const pages = getCurrentPages();
          const previous = pages[pages.length - 2]?.route;
          if (previous === ROUTES.contributionHub.slice(1)) uni.navigateBack();
          else openPage(ROUTES.contributionHub, {}, { replace: true });
          return;
        }
        markRecordingSubmitted(recording.id);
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
        this.preparedInUse = '';
        removePreparedAudio(this.pendingPreparedRemoval);
        this.pendingPreparedRemoval = null;
        if (this.submitted) this.discardPreparation();
        this.submitting = false;
      }
    },
  },
};
</script>

<style scoped>
.record-toolbar,
.record-page {
  width: 100%;
  max-width: 860px;
  margin-inline: auto;
  box-sizing: border-box;
}
.record-toolbar,
.record-draft-actions,
.record-section__heading,
.selected-entry {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: var(--space-2);
}
.selected-entry__actions {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-1);
}
.record-toolbar { margin-bottom: var(--space-2); }
.record-toolbar :deep(.record-drafts) { margin-left: auto; }
.record-tabs,
.record-type__options {
  display: flex;
  flex-wrap: wrap;
  gap: 2px;
  min-width: 0;
  padding: 3px;
  background: var(--surface-subtle-color);
  border-radius: var(--radius-md);
}
.record-tabs :deep(.base-button),
.record-type__options :deep(.base-button) {
  flex: 1 0 auto;
  min-width: 0;
  margin: 0;
  padding-inline: var(--space-2);
  border-radius: var(--radius-sm);
}
.record-type__options :deep(.base-button) { padding-inline: var(--space-1); }
.record-page,
.record-form,
.record-submit,
.record-audio-versions,
.record-section,
.record-location__private,
.entry-linker,
.optional-fields {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-2);
  min-width: 0;
}
.record-tools,
.required-flow,
.record-section--standalone,
.record-form > .record-section,
.record-submit,
.record-submit__actions {
  border: 1px solid var(--border-color);
  border-radius: var(--radius-lg);
  background: var(--surface-color);
}
.record-tools {
  position: sticky;
  top: 0;
  z-index: 20;
  display: flex;
  align-items: center;
  flex-wrap: wrap;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-3);
}
.record-progress {
  flex: 1 1 12em;
  display: flex;
  align-items: center;
  justify-content: space-evenly;
  flex-wrap: wrap;
  gap: var(--space-1);
}
.record-progress__item {
  display: flex;
  align-items: center;
  gap: var(--space-1);
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
}
.record-progress__index {
  display: inline-grid;
  place-items: center;
  width: 1.55em;
  height: 1.55em;
  border-radius: 50%;
  background: var(--surface-subtle-color);
  font-variant-numeric: tabular-nums;
  font-weight: 700;
}
.record-progress__item--current { color: var(--text-color); font-weight: 700; }
.record-progress__item--current .record-progress__index {
  background: var(--accent-color);
  color: var(--on-accent-color);
}
.record-progress__item--complete { color: var(--accent-color); }
.record-progress__item--complete .record-progress__index { background: var(--accent-subtle-color); }
.record-entry-context {
  flex: 1 1 100%;
  min-width: 0;
  max-height: min(25vh, 180px);
  overflow: auto;
  overflow-wrap: anywhere;
  padding: var(--space-2) var(--space-3);
  border-radius: var(--radius-md);
  background: var(--accent-subtle-color);
}
.record-entry-context__label { color: var(--accent-color); font-weight: 650; }
.selected-entry__example {
  display: block;
  padding-left: var(--space-2);
  border-left: 2px solid var(--accent-color);
  margin-top: var(--space-1);
}
.record-section,
.record-submit { padding: var(--space-3); }
.record-parameters {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 225px), 1fr));
  align-items: center;
  border-block: 1px solid var(--border-color);
}
.record-parameters--last {
  border-bottom: 0;
}
.record-audio-selection {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: var(--space-2);
}
.record-section__title,
.record-submit__title,
.entry-candidate__title,
.entry-linker__heading { font-weight: 700; }
.record-section__help,
.record-submit__note,
.selected-entry__summary,
.entry-candidate__summary,
.entry-candidate__meta,
.record-submit__status {
  color: var(--text-secondary-color);
  font-size: var(--font-size-sm);
  line-height: 1.45;
  overflow-wrap: anywhere;
}
.record-location__private {
  padding-top: var(--space-2);
  border-top: 1px solid var(--border-color);
}
.record-draft-message,
.field-error {
  color: var(--danger-color);
  overflow-wrap: anywhere;
  line-height: 1.5;
}
.entry-candidate {
  padding: var(--space-2);
  border-radius: var(--radius-md);
  background: var(--surface-subtle-color);
  border: 1px solid var(--border-color);
  overflow-wrap: anywhere;
  cursor: pointer;
}
.entry-candidate:focus-visible { outline: 2px solid var(--accent-color); }
.record-submit__actions {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  align-items: center;
  gap: var(--space-2);
  padding: var(--space-2) var(--space-3);
}
.record-submit__status--ready { color: var(--success-color); }
.record-page--drawer .record-section,
.record-page--drawer .record-submit { padding: var(--space-2); }
.record-page--drawer .record-submit__actions {
  position: sticky;
  bottom: 0;
  z-index: 15;
  grid-template-columns: repeat(auto-fit, minmax(min(100%, 170px), 1fr));
  box-shadow: 0 -4px 14px var(--border-color);
}
.record-page :deep(input),
.record-page :deep(textarea),
.record-page :deep(.field-error) {
  scroll-margin-block: 6rem;
}
@media (max-width: 480px) {
  .record-tabs { flex-grow: 1; }
  .record-toolbar { gap: 0; }
  .record-tools { padding: var(--space-1); }
  .record-progress { flex-basis: 10em; }
  .record-progress__item { font-size: var(--font-size-xs); }
}
@media (max-height: 500px) {
  .record-tools--entry,
  .record-page--drawer .record-submit__actions { position: static; }
}
</style>
