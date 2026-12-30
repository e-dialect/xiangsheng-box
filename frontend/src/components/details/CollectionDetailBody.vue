<template>
  <PageShell
    :title="pageTitle"
    :intercept-back="Boolean(readingSection && !wideReader)"
    @back="readingSection && !wideReader && exitReader()"
  >
    <CollectionBoxView
      v-if="official"
      ref="officialBox"
      v-model:mode="officialMode"
      :topic-id="topicId"
      :preset="preset"
      :dialect="officialDialect"
      :initial-concept="initialConcept"
      @metadata="officialMetadata = $event"
      @record="recordFor"
      @result-change="kinshipResult = $event"
    >
      <template #actions>
        <BaseButton
          v-if="shareMessage"
          size="extra-small"
          variant="ghost"
          :open-type="shareType"
          toolbar
          icon="share"
          title="分享集盒"
          aria-label="分享集盒"
          @click="shareCollection"
        />
      </template>
    </CollectionBoxView>
    <BaseLoading
      v-else-if="loading"
      text="正在打开集盒…"
    />
    <UnavailableContent
      v-else-if="error"
      :title="error"
      object-type="collection"
      :object-id="id"
      @retry="load"
    />
    <view
      v-else-if="box"
      class="box-stack box-detail"
    >
      <CollectionHeaderCard
        :title="box.title"
        :description="box.description"
        :media="box.media"
        :restricted="box.is_public === false"
        :summary="boxSummary"
        :total="box.sections.length"
        :recorded="recordedSections"
      >
        <template #actions>
          <BaseButton
            v-if="shareMessage"
            size="small"
            variant="ghost"
            :open-type="shareType"
            toolbar
            icon="share"
            :title="shareType || canSystemShare ? '分享集盒' : '复制集盒链接'"
            aria-label="分享集盒"
            @click="shareCollection"
          />
          <template v-if="box.editable && !pendingRoute">
            <BaseButton
              size="small"
              variant="text"
              :text="organizing ? '完成目录整理' : '整理目录'"
              @click="openManagement('organize')"
            />
            <BaseButton
              size="small"
              variant="text"
              :text="editing ? '收起编辑' : '编辑盒签'"
              @click="openManagement('edit')"
            />
          </template>
        </template>
      </CollectionHeaderCard>

      <DialectTreeFilterBar
        v-if="dialects.length"
        v-model="activePrefix"
        :dialects="dialects"
        label="筛选集盒内已确认的录音口音"
      />
      <view
        v-if="readingSection"
        class="box-reading"
        :class="{ 'box-reading--wide': wideReader }"
      >
        <scroll-view
          v-if="wideReader"
          scroll-y
          class="box-reading__directory"
          :scroll-into-view="'section-' + readingSection.id"
        >
          <view
            v-for="(section, index) in visibleSections"
            :id="'section-' + section.id"
            :key="section.id"
          >
            <CollectionSectionRow
              ref="directoryPlayers"
              :section="section"
              :label="'第 ' + (index + 1) + ' 个词，' + sectionLabel(section)"
              :selected="section.id === readingSection.id"
              selectable
              @select="readSection"
            />
          </view>
        </scroll-view>
        <view class="box-reading__current">
          <view class="box-panel box-reader">
            <view class="box-actions">
              <text
                class="box-note"
                role="status"
                aria-live="polite"
              >
                第 {{ readingIndex + 1 }} / {{ visibleSections.length }} 个词
              </text>
              <BaseButton
                v-if="!wideReader"
                size="small"
                variant="ghost"
                toolbar
                icon="arrow-left"
                title="返回目录"
                aria-label="返回目录"
                @click="exitReader"
              />
            </view>
            <scroll-view
              v-if="!wideReader && visibleSections.length > 1"
              scroll-x
              :show-scrollbar="false"
              :scroll-into-view="'box-word-' + readingSection.id"
            >
              <view
                class="box-words"
                role="group"
                aria-label="切换集盒词条"
              >
                <view
                  v-for="(section, index) in visibleSections"
                  :id="'box-word-' + section.id"
                  :key="section.id"
                >
                  <BaseButton
                    size="extra-small"
                    :variant="section.id === readingSection.id ? 'primary' : 'ghost'"
                    :aria-pressed="String(section.id === readingSection.id)"
                    :aria-label="'第 ' + (index + 1) + ' 个词，' + sectionLabel(section)"
                    :text="entryTitle(section.entry)"
                    @click="readSection(section.id)"
                  />
                </view>
              </view>
            </scroll-view>
            <CollectionPublicationTag :label="publicationLabel(readingSection)" />
            <CompactReadings
              ref="readingPlayers"
              :key="readingSection.id"
              :entry="readingEntry"
              :title="readingEntry.pronunciation_variants?.length ? '' : entryTitle(readingEntry)"
              tabbed
              detailed
              show-writing
              @open="openReadingEntry"
            />
          </view>
          <view
            v-for="group in readingGroups"
            :key="group.id"
            class="box-directory"
          >
            <text class="box-heading">
              {{ group.label }}
            </text>
            <CollectionRecordingCard
              v-for="item in group.items"
              :key="item.id"
              ref="readingRecordingCards"
              compact
              :item="item"
              @open-entry="goEntryDetail"
            />
          </view>
          <text
            v-if="!readingGroups.length"
            class="box-note"
          >
            本集盒暂未收录这个词的真人录音。
          </text>
          <CollectionReaderNav
            :multiple="visibleSections.length > 1"
            can-record
            @turn="turnWord"
            @open="openReadingEntry"
            @record="recordFor(readingSection.entry.id)"
          />
        </view>
      </view>
      <template v-else-if="!pendingRoute">
        <BaseForm
          v-if="editing && box.editable"
          ref="form"
          class="box-panel"
          :data="form"
          :rules="rules"
        >
          <BaseField
            v-model="form.title"
            name="title"
            label="集盒名称"
          />
          <BaseField
            v-model="form.description"
            name="description"
            label="集盒简介"
            type="textarea"
          />
          <view class="box-actions">
            <text>公开集盒</text><TSwitch
              :value="form.is_public"
              @change="form.is_public = $event.value"
            />
          </view>
          <text class="box-note">
            公开集盒后，未公开的词条和录音仍只对投稿人和有权限的管理员可见。
          </text>
          <view class="box-actions">
            <BaseButton
              text="保存盒签"
              :loading="busy"
              @click="save"
            /><BaseButton
              variant="danger-ghost"
              text="删除集盒"
              :disabled="busy"
              @click="removeBox"
            />
          </view>
        </BaseForm>
        <view
          v-if="box.editable && organizing"
          class="box-panel"
        >
          <BaseField
            v-model="keyword"
            name="keyword"
            label="收进一个词条"
            placeholder="输入写法或意思"
            @confirm="findEntries"
          />
          <BaseButton
            variant="ghost"
            text="查找词条"
            :loading="finding"
            @click="findEntries"
          />
          <text
            v-if="entrySearched && !candidates.length"
            class="box-note"
          >
            没有找到词条，换一个线索试试。
          </text>
          <view
            v-for="entry in candidates"
            :key="entry.id"
            class="box-actions"
          >
            <text>{{ entryTitle(entry) }} · {{ entry.summary }}</text>
            <CollectionPublicationTag :label="publicationLabel(entry)" />
            <BaseButton
              size="small"
              text="收纳"
              :disabled="busy"
              @click="addEntry(entry.id)"
            />
          </view>
        </view>
        <text
          v-if="box.editable && box.unavailable_count"
          class="box-note"
        >
          {{ box.unavailable_count }} 个收纳记录暂不可见，仍保留在盒中，恢复可见后可继续整理。
        </text>
        <EmptyState
          v-if="!box.sections.length"
          title="词条目录还是空的"
          description="从一个词开始，慢慢收集不同地方的声音。"
        />
        <view
          v-for="(section, index) in visibleSections"
          :key="section.id"
          class="box-panel box-section-panel"
        >
          <CollectionSectionRow
            ref="directoryPlayers"
            :section="section"
            :label="sectionLabel(section)"
            @select="openSection"
          />
          <view
            v-if="box.editable && organizing"
            class="box-actions"
          >
            <BaseButton
              size="small"
              variant="ghost"
              :text="expanded[section.id] ? '收起录音' : `展开 ${section.recording_count} 段录音`"
              :aria-expanded="Boolean(expanded[section.id])"
              @click="expanded[section.id] = !expanded[section.id]"
            />
            <BaseButton
              size="small"
              variant="ghost"
              text="上移词条"
              :disabled="busy || index === 0"
              @click="move(box.sections, index)"
            />
            <BaseButton
              size="small"
              variant="danger-ghost"
              text="移出词条"
              :disabled="busy"
              @click="remove('entries', section.id)"
            />
          </view>
          <view
            v-if="box.editable && organizing && expanded[section.id]"
            class="box-directory"
          >
            <view
              v-for="group in groups(section.recordings)"
              :key="group.id"
            >
              <text class="box-heading">
                {{ group.label }}
              </text>
              <view
                v-for="item in group.items"
                :key="item.id"
                class="box-recording"
              >
                <text
                  v-if="item.needs_review"
                  class="box-note"
                >
                  关联已变化，请重新确认这段录音的归属。
                </text>
                <CollectionRecordingCard
                  ref="recordingCards"
                  compact
                  :item="item"
                  @open-entry="goEntryDetail"
                  @continue="recordFor"
                />
                <view
                  v-if="box.editable && organizing"
                  class="box-actions"
                >
                  <template v-if="item.needs_review">
                    <BaseButton
                      v-for="link in item.recording.entry_links"
                      :key="link.id"
                      size="small"
                      variant="ghost"
                      :text="`改放：${sectionLabel(link)}`"
                      :disabled="busy"
                      @click="reassignRecording(item, link.entry.id)"
                    />
                  </template>
                  <BaseButton
                    size="small"
                    variant="ghost"
                    text="上移录音"
                    :disabled="busy || section.recordings[0]?.id === item.id"
                    @click="moveRecording(section, item.id)"
                  />
                  <BaseButton
                    size="small"
                    variant="danger-ghost"
                    text="移出录音"
                    :disabled="busy"
                    @click="remove('recordings', item.id)"
                  />
                </view>
              </view>
            </view>
            <text
              v-if="!section.recordings.length"
              class="box-note"
            >
              盒内还没有收录这个词的录音。
            </text>
            <view class="box-actions">
              <BaseButton
                v-if="box.editable && organizing"
                size="small"
                text="挑选录音"
                @click="chooseRecordings(section)"
              />
              <BaseButton
                size="small"
                variant="ghost"
                text="查看全部录音"
                @click="goEntryDetail(section.entry.id)"
              />
              <BaseButton
                size="small"
                variant="ghost"
                text="录下我这边的说法"
                @click="recordFor(section.entry.id)"
              />
            </view>
            <view
              v-if="pickingSection?.id === section.id"
              class="box-panel"
            >
              <BaseLoading
                v-if="picking"
                text="正在查找录音…"
              />
              <text
                v-if="pickError"
                role="alert"
              >
                {{ pickError }}
              </text>
              <view
                v-for="recording in recordings"
                :key="recording.id"
                class="box-recording"
              >
                <CollectionRecordingCard
                  ref="candidateRecordingCards"
                  :item="recording"
                  @open-entry="goEntryDetail"
                  @continue="recordFor"
                />
                <BaseButton
                  size="small"
                  text="收录这段"
                  :disabled="busy"
                  @click="addRecording(recording.id, section.entry.id)"
                />
              </view>
              <text
                v-if="!picking && !recordings.length && !pickError"
                class="box-note"
              >
                还没有可收录的录音。
              </text>
              <BaseButton
                v-if="recordingNext || pickError"
                variant="ghost"
                :text="pickError ? '重试' : '更多录音'"
                :disabled="picking"
                @click="chooseRecordings(section, !pickError)"
              />
              <BaseButton
                variant="ghost"
                text="收起选择"
                @click="pickingSection = null"
              />
            </view>
          </view>
        </view>
      </template>
      <EmptyState
        v-if="pendingRoute && !box.pending.length"
        title="没有待整理的录音"
      />
      <view
        v-if="box.pending.length && (!readingSection || wideReader)"
        class="box-panel"
      >
        <BaseButton
          variant="ghost"
          :text="pendingRoute ? '返回目录' : `待整理录音 · ${box.pending.length}`"
          :aria-expanded="pendingOpen"
          @click="openPending"
        />
        <template v-if="pendingOpen">
          <text class="box-note">
            先留下声音；关联词条后，再确认放入哪一页目录。
          </text>
          <view
            v-for="item in box.pending"
            :key="item.id"
            class="box-recording"
          >
            <CollectionRecordingCard
              ref="pendingRecordingCards"
              :item="item"
              @open-entry="goEntryDetail"
              @continue="recordFor"
            />
            <view
              v-if="box.editable && organizing"
              class="box-actions"
            >
              <BaseButton
                v-for="link in item.recording.entry_links"
                :key="link.id"
                size="small"
                variant="ghost"
                :text="`归入：${sectionLabel(link)}`"
                :disabled="busy"
                @click="addRecording(item.recording.id, link.entry.id)"
              />
              <BaseButton
                variant="danger-ghost"
                size="small"
                text="移出"
                :disabled="busy"
                @click="remove('recordings', item.id)"
              />
            </view>
          </view>
        </template>
      </view>
    </view>
  </PageShell>
</template>
<script>
import { recordingAccent } from '@/utils/recordingPresentation';
import { observeSharedOpen } from '@/services/shareObservation';
import TSwitch from '@tdesign/uniapp/switch/switch.vue';
import PageShell from '@/components/PageShell.vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseForm from '@/components/BaseForm.vue';
import BaseField from '@/components/BaseField.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import UnavailableContent from '@/components/UnavailableContent.vue';
import CollectionHeaderCard from '@/components/collections/CollectionHeaderCard.vue';
import CollectionReaderNav from '@/components/collections/CollectionReaderNav.vue';
import DialectTreeFilterBar from '@/components/DialectTreeFilterBar.vue';
import { matchesDialect } from '@/utils/dialectTreeAggregation';
import CollectionSectionRow from '@/components/collections/CollectionSectionRow.vue';
import { layoutState, rememberCollectionSection } from '@/services/layoutState';
import CollectionBoxView from '@/components/collections/CollectionBoxView.vue';
import CompactReadings from '@/components/lexicon/CompactReadings.vue';
import { readLocalParam } from '@/services/localTools';
import { validConceptCode } from '@/services/lexicon';
import CollectionPublicationTag from '@/components/collections/CollectionPublicationTag.vue';
import CollectionRecordingCard from '@/components/collections/CollectionRecordingCard.vue';
import { publicationLabel, publicationState } from '@/components/collections/publication';
import { requireAuth } from '@/services/authGuard';
import { readAppSession } from '@/services/session';
import {
  getCollection, updateCollection, deleteCollection, addCollectionEntry,
  addCollectionRecording, removeCollectionItem, orderCollection,
} from '@/services/collections';
import {
  listEntries, listRecordings, entryTitle, pageResults,
} from '@/services/entryRecording';
import {
  goBack, goEntryDetail, goRecord, goCollections, openPage, pageUrl, ROUTES,
} from '@/services/navigation';
import { confirm, notify } from '@/services/feedback';
import {
  collectionShareMessage, defaultContentShareMessage, officialCollectionShareMessage,
  qqContentShareMessage, syncContentShareMenu,
} from '@/services/contentShare';
import { canUseNativeMiniProgramShare, isQQMiniProgram } from '@/services/platform';
import {
  canUseSystemShare, hasShareTarget, sharePage, WECHAT_SHARE_IMAGE,
} from '@/services/pageShare';
import { detailBody } from './detailLifecycle';

export default {
  name: 'CollectionDetailBody',
  components: {
    TSwitch,
    CollectionBoxView,
    CollectionHeaderCard,
    CollectionSectionRow,
    DialectTreeFilterBar,
    CollectionReaderNav,
    CompactReadings,
    PageShell,
    BaseButton,
    BaseForm,
    BaseField,
    BaseLoading,
    EmptyState,
    UnavailableContent,
    CollectionPublicationTag,
    CollectionRecordingCard,
  },
  mixins: [detailBody],
  data: () => ({
    id: null,
    topicId: null,
    preset: '',
    officialMode: '',
    officialDialect: '',
    officialMetadata: null,
    initialConcept: '',
    kinshipResult: null,
    box: null,
    loading: true,
    loadRequest: 0,
    error: '',
    busy: false,
    editing: false,
    organizing: false,
    form: {},
    rules: {
      title: [{
        required: true,
        message: '请填写名称',
      }],
    },
    readingSectionId: null,
    activePrefix: '',
    readerRoute: false,
    expanded: {},
    pendingOpen: false,
    pendingRoute: false,
    keyword: '',
    candidates: [],
    finding: false,
    entrySearched: false,
    pickingSection: null,
    picking: false,
    pickError: '',
    recordings: [],
    recordingNext: null,
    recordingPage: 1,
  }),
  computed: {
    official() { return Boolean(this.topicId || this.preset); },
    viewerId() { return String(readAppSession().id || ''); },
    wideReader() {
      return layoutState.isSplitView && !this.official
        && !this.pendingRoute && !this.editing && !this.organizing && !!this.box?.sections?.length;
    },
    boxSummary() {
      return [this.box.entry_count != null && `${this.box.entry_count} 个词条`,
        this.box.recording_count != null && `${this.box.recording_count} 段乡音`]
        .filter(Boolean).join(' · ');
    },
    dialects() {
      if (this.pendingRoute || this.organizing || this.editing) return [];
      return (this.box?.sections || []).flatMap((section) => (section.recordings || [])
        .filter((item) => !item.needs_review)
        .map((item) => item.recording?.usage_dialect)
        .filter((dialect) => dialect?.qualified_code));
    },
    visibleSections() {
      const sections = this.box?.sections || [];
      // Management actions depend on the original, complete ordering.
      if (!this.activePrefix || !this.dialects.length) return sections;
      return sections.flatMap((section) => {
        const recordings = (section.recordings || []).filter((item) => !item.needs_review
          && matchesDialect(item.recording?.usage_dialect, this.activePrefix));
        if (!recordings.length) return [];
        return [{ ...section, recordings, recording_count: recordings.length }];
      });
    },
    recordedSections() {
      return this.box.sections.filter((section) => section.recordings
        ?.some((item) => !item.needs_review && item.recording)).length;
    },
    pageTitle() {
      if (this.official) return '官方集盒';
      if (this.readingSection) return '逐词阅读';
      if (this.pendingRoute) return '待整理录音';
      if (this.box?.editable && this.editing) return '编辑集盒';
      if (this.box?.editable && this.organizing) return '整理目录';
      return '集盒目录';
    },
    readingIndex() {
      return this.visibleSections.findIndex((section) => section.id === this.readingSectionId);
    },
    readingSection() {
      return this.visibleSections[this.readingIndex];
    },
    readingEntry() {
      if (!this.readingSection) return null;
      // The pronunciation widget resolves public clips. Restricted clips use
      // the authenticated player beside their own status label below.
      const recordings = this.readingSection.recordings
        .filter((item) => !item.needs_review && publicationState(item) === 'public')
        .map(({ recording }) => recording);
      return { ...this.readingSection.entry, public_recordings: recordings };
    },
    readingGroups() {
      const confirmed = this.readingSection?.recordings.filter((item) => !item.needs_review) || [];
      return this.groups(confirmed);
    },
    shareType() { return canUseNativeMiniProgramShare() ? 'share' : ''; },
    canSystemShare: canUseSystemShare,
    shareMessage() {
      if (!hasShareTarget() || this.busy || this.error) return null;
      if (this.official) {
        if (!this.officialMetadata) return null;
        return officialCollectionShareMessage({
          ...this.officialMetadata,
          preset: this.officialMetadata.kinship ? 'kinship' : this.preset,
          topicId: this.topicId,
          kinshipResult: this.kinshipResult,
        });
      }
      if (this.loading) return null;
      return collectionShareMessage(this.box);
    },
  },
  watch: {
    wideReader: {
      immediate: true,
      handler(wide) {
        if (wide && !this.readingSection) this.readingSectionId = this.visibleSections[0]?.id;
      },
    },
    activePrefix() {
      this.stopRecordingPlayback();
      if (this.box && (this.wideReader || this.readingSectionId) && !this.readingSection) {
        this.readSection(this.visibleSections[0]?.id || null);
      }
    },
    viewerId() {
      if (!this.official && this.id) this.load();
    },
    shareMessage(message) {
      syncContentShareMenu(this, Boolean(message));
    },
  },
  methods: {
    loadDetail(options = {}) {
      this.id = options.id;
      const topic = options.topic_id;
      this.topicId = /^[1-9]\d*$/u.test(topic || '') ? Number(topic) : null;
      this.preset = ['kinship', 'daily-expressions'].includes(options.preset) ? options.preset : '';
      this.officialMode = ['calculator', 'list', 'comparison', 'gallery'].includes(options.mode)
        ? options.mode
        : '';
      this.officialDialect = readLocalParam(options.dialect);
      const concept = readLocalParam(options.concept);
      this.initialConcept = validConceptCode(concept) ? concept : '';
      if (this.official) return;
      if (/^[1-9]\d*$/.test(options.section || '')) {
        this.readingSectionId = Number(options.section);
        this.readerRoute = true;
      }
      this.editing = options.mode === 'edit';
      this.organizing = options.mode === 'organize';
      this.pendingRoute = options.mode === 'pending';
      this.pendingOpen = this.pendingRoute;
    },
    showDetail() {
      syncContentShareMenu(this, false);
      if (this.official) {
        syncContentShareMenu(this, Boolean(this.shareMessage));
        return;
      }
      this.load();
    },
    // #ifdef MP-WEIXIN || MP-QQ || MP-XHS
    shareAppMessage() {
      if (isQQMiniProgram()) return qqContentShareMessage(this.shareMessage, 'collection');
      const { title, path } = this.shareMessage || defaultContentShareMessage();
      return { title, path, imageUrl: WECHAT_SHARE_IMAGE };
    },
    // #endif
    // #ifdef MP-WEIXIN
    shareTimeline() {
      const { title, query = 'id=' } = this.shareMessage || defaultContentShareMessage();
      return { title, query, imageUrl: WECHAT_SHARE_IMAGE };
    },
    // #endif
    hideDetail() {
      this.stopRecordingPlayback();
    },
    disposeDetail() {
      this.loadRequest += 1;
      this.stopRecordingPlayback();
    },
    openSection(section) {
      if (this.activePrefix) {
        this.readSection(section);
        return;
      }
      openPage(ROUTES.collectionDetail, { id: this.id, section });
    },
    exitReader() {
      if (this.readerRoute) goBack(pageUrl(ROUTES.collectionDetail, { id: this.id }));
      else this.readSection(null);
    },
    openManagement(mode) {
      if (!this.box?.editable) return;
      const closing = mode === 'edit' ? this.editing : this.organizing;
      if (closing) goBack(pageUrl(ROUTES.collectionDetail, { id: this.id }));
      else openPage(ROUTES.collectionDetail, { id: this.id, mode });
    },
    openPending() {
      if (this.organizing) this.pendingOpen = !this.pendingOpen;
      else if (this.pendingOpen) goBack(pageUrl(ROUTES.collectionDetail, { id: this.id }));
      else openPage(ROUTES.collectionDetail, { id: this.id, mode: 'pending' });
    },
    openReadingEntry(entry, selected) {
      const { id } = this.readingSection.entry;
      const reading = selected || this.$refs.readingPlayers?.primaryReading;
      if (reading) openPage(ROUTES.entryDetail, { id, reading });
      else goEntryDetail(id);
    },
    readSection(sectionId) {
      if (sectionId === this.readingSectionId) return;
      this.stopRecordingPlayback();
      this.readingSectionId = sectionId;
      rememberCollectionSection(this.id, sectionId);
    },
    turnWord(step) {
      const count = this.visibleSections.length;
      const next = (this.readingIndex + step + count) % count;
      this.readSection(this.visibleSections[next].id);
    },
    stopRecordingPlayback() {
      [
        this.$refs.officialBox,
        this.$refs.directoryPlayers,
        this.$refs.readingPlayers,
        this.$refs.readingRecordingCards,
        this.$refs.recordingCards,
        this.$refs.candidateRecordingCards,
        this.$refs.pendingRecordingCards,
      ].flat().forEach((card) => {
        card?.stopPlayback?.();
      });
    },
    entryTitle,
    publicationLabel,
    sectionLabel(section) {
      const label = entryTitle(section.entry);
      const state = publicationLabel(section);
      return state ? `${label}，${state}` : label;
    },
    goEntryDetail,
    shareCollection() {
      // #ifdef H5 || APP-PLUS
      return sharePage(this.shareMessage, '集盒链接已复制');
      // #endif
    },
    recordFor(id) {
      if (!requireAuth('record_recording', { entryId: id })) return;
      goRecord({
        entry_id: id,
      });
    },
    groups(recordings) {
      const groups = [];
      recordings.forEach((item) => {
        const id = item.recording.usage_dialect?.id || 'unknown';
        let group = groups.find((row) => row.id === id);
        if (!group) {
          group = {
            id,
            label: recordingAccent(item.recording.usage_dialect) || '口音待补充',
            items: [],
          };
          groups.push(group);
        }
        group.items.push(item);
      });
      return groups;
    },
    async load(resume = false) {
      // Keep the organizer's position across a successful edit, but always
      // re-fetch the results under the current viewer's permissions.
      const picker = resume === true && this.box?.editable && this.organizing ? {
        keyword: this.keyword,
        searched: this.entrySearched,
        section: this.pickingSection?.id,
      } : null;
      this.loadRequest += 1;
      const request = this.loadRequest;
      this.stopRecordingPlayback();
      this.box = null;
      this.activePrefix = '';
      this.form = {};
      this.candidates = [];
      this.keyword = '';
      this.entrySearched = false;
      this.finding = false;
      this.pickingSection = null;
      this.recordings = [];
      this.recordingNext = null;
      this.pickError = '';
      this.picking = false;
      this.loading = true;
      this.error = '';
      try {
        const box = await getCollection(this.id);
        // An older response may include rows the current viewer cannot read.
        if (request !== this.loadRequest) return;
        this.box = box;
        if (!this.box.editable) {
          this.editing = false;
          this.organizing = false;
        }
        observeSharedOpen(collectionShareMessage(this.box)?.path);
        this.form = box.editable ? {
          title: this.box.title,
          description: this.box.description,
          is_public: this.box.is_public,
        } : {};
        if (!this.readingSection) this.readingSectionId = null;
        if (picker && box.editable) {
          this.keyword = picker.keyword;
          if (picker.searched) this.findEntries();
          const section = box.sections.find((row) => row.id === picker.section);
          if (section) this.chooseRecordings(section);
        }
      } catch (error) {
        if (request !== this.loadRequest) return;
        this.box = null;
        this.error = '集盒不存在、已设为私有或暂时无法读取';
      } finally {
        if (request === this.loadRequest) this.loading = false;
      }
    },
    async mutate(operation, { refreshOnConflict = false } = {}) {
      if (this.busy || !this.box?.editable) return;
      const request = this.loadRequest;
      this.busy = true;
      try {
        await operation();
        if (request === this.loadRequest) await this.load(true);
      } catch (error) {
        if (request !== this.loadRequest) return;
        if (refreshOnConflict && error.statusCode === 409) await this.load(true);
        notify({
          title: error.message || '操作失败，请重试',
        });
      } finally {
        this.busy = false;
      }
    },
    async save() {
      const request = this.loadRequest;
      if ((await this.$refs.form.validate()) !== true || request !== this.loadRequest) return;
      await this.mutate(() => updateCollection(this.id, this.form));
    },
    async removeBox() {
      const request = this.loadRequest;
      if (!(await confirm({
        title: '删除这个集盒？',
        content: '只删除盒内编排，词条和原始录音会保留。',
        danger: true,
      }))) return;
      if (request !== this.loadRequest || !this.box?.editable) return;
      this.busy = true;
      try {
        await deleteCollection(this.id);
        if (request !== this.loadRequest) return;
        goCollections({
          mine: true,
        });
      } catch (error) {
        notify({
          title: '删除失败，请重试',
        });
      } finally {
        this.busy = false;
      }
    },
    async findEntries() {
      if (!this.keyword.trim() || this.finding) return;
      const request = this.loadRequest;
      this.finding = true;
      try {
        const response = await listEntries({
          search: this.keyword,
          for_collection: true,
          page_size: 10,
        });
        if (request !== this.loadRequest) return;
        this.candidates = pageResults(response);
        this.entrySearched = true;
      } catch (error) {
        if (request !== this.loadRequest) return;
        notify({
          title: '查找失败，请重试',
        });
      } finally {
        if (request === this.loadRequest) this.finding = false;
      }
    },
    addEntry(id) {
      return this.mutate(() => addCollectionEntry(this.id, id));
    },
    addRecording(id, entryId) {
      return this.mutate(() => addCollectionRecording(this.id, id, entryId));
    },
    reassignRecording(item, entryId) {
      const request = this.loadRequest;
      return this.mutate(async () => {
        await addCollectionRecording(this.id, item.recording.id, entryId);
        if (request === this.loadRequest) await removeCollectionItem(this.id, 'recordings', item.id);
      });
    },
    async remove(kind, id) {
      const request = this.loadRequest;
      if (!(await confirm({
        title: '从集盒移出？',
        content: kind === 'entries' ? '该词条及其盒内录音编排会移出，原始资料仍保留。' : '原始录音仍会保留。',
      }))) return;
      if (request !== this.loadRequest) return;
      await this.mutate(() => removeCollectionItem(this.id, kind, id));
    },
    moveRecording(section, id) {
      const index = section.recordings.findIndex((item) => item.id === id);
      this.move(section.recordings, index, section.id);
    },
    move(items, index, sectionId) {
      if (index < 1) return;
      const previousIds = items.map((item) => item.id);
      const ids = [...previousIds];
      [ids[index - 1], ids[index]] = [ids[index], ids[index - 1]];
      this.mutate(() => orderCollection(this.id, ids, sectionId, previousIds), {
        refreshOnConflict: true,
      });
    },
    async chooseRecordings(section, more = false) {
      if (this.picking) return;
      const request = this.loadRequest;
      this.pickingSection = section;
      this.picking = true;
      this.pickError = '';
      const page = more === true ? this.recordingPage + 1 : 1;
      if (page === 1) this.recordings = [];
      try {
        const response = await listRecordings({
          entry_id: section.entry.id,
          for_collection: true,
          page,
        });
        if (request !== this.loadRequest) return;
        this.recordings = page === 1
          ? pageResults(response) : [...this.recordings, ...pageResults(response)];
        this.recordingPage = page;
        this.recordingNext = response.next;
      } catch (error) {
        if (request === this.loadRequest) this.pickError = '录音暂时无法读取';
      } finally {
        if (request === this.loadRequest) this.picking = false;
      }
    },
  },
};
</script>
<style src="@/styles/collections.scss" lang="scss"></style>
<style scoped>
.box-reader {
  min-width: 0;
  grid-template-columns: minmax(0, 1fr);
}
.box-words {
  display: inline-flex;
  gap: var(--space-2);
  white-space: nowrap;
}
.box-words > view {
  flex: none;
}
.box-words :deep(.base-button) {
  margin-inline: 0;
}

.box-detail, .box-reading, .box-reading__current {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-3);
  min-width: 0;
  align-items: start;
}
.box-detail { max-width: 1120px; }
.box-reading--wide { grid-template-columns: minmax(240px, 38fr) minmax(0, 62fr); }
.box-reading--wide .box-reading__current {
  align-self: stretch;
  display: flex;
  flex-direction: column;
  align-items: stretch;
  min-height: min(54vh, 36rem);
}
.box-reading--wide .box-reading__current :deep(.reader-nav) { margin-top: auto; }
.box-reading__directory {
  position: sticky;
  top: 0;
  align-self: start;
  max-height: calc(100vh - var(--app-header-height) - 40px);
  max-height: calc(100dvh - var(--app-header-height) - 40px);
  box-sizing: border-box;
  padding: 4px;
  border-radius: var(--radius-lg);
  border: 1px solid var(--border-color);
  background: var(--surface-color);
}
/* In a compact detail pane the directory sits above the selected word. */
@media (max-width: 1299px) {
  .box-reading--wide { grid-template-columns: minmax(0, 1fr); }
  .box-reading__directory { position: static; max-height: min(25vh, 14rem); }
}
.box-section-panel {
  padding: 0;
  gap: var(--space-2);
  min-width: 0;
  grid-template-columns: minmax(0, 1fr);
}
.box-section-panel > .box-actions, .box-section-panel > .box-directory {
  margin: 0 var(--space-3) var(--space-3);
}
.box-panel, .box-title, .box-heading { min-width: 0; overflow-wrap: anywhere; }
.box-reader .box-actions { justify-content: space-between; }
</style>
