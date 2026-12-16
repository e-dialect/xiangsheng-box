<template>
  <PageShell
    :title="pageTitle"
    :intercept-back="Boolean(readingSection)"
    @back="readingSection && exitReader()"
  >
    <BaseLoading
      v-if="loading"
      text="正在打开盒子…"
    />
    <UnavailableContent
      v-else-if="error"
      :title="error"
      object-type="collection"
      :object-id="id"
      @retry="load"
    />
    <view
      v-else-if="readingSection"
      class="box-stack"
    >
      <view class="box-panel">
        <text class="box-heading">
          {{ box.title }}
        </text>
        <view class="box-actions">
          <text
            class="box-note"
            role="status"
            aria-live="polite"
          >
            第 {{ readingIndex + 1 }} / {{ box.sections.length }} 个词
          </text>
          <BaseButton
            size="small"
            variant="ghost"
            text="返回目录"
            @click="exitReader"
          />
        </view>
        <text class="box-title">
          {{ entryTitle(readingSection.entry) }}
        </text>
        <text v-if="readingSection.entry.summary">
          {{ readingSection.entry.summary }}
        </text>
        <view
          v-for="variant in readingSection.entry.pronunciation_variants"
          :key="variant.id"
        >
          <text class="box-note">
            {{ dialectLabel(variant.dialect) }}
          </text>
          <PronunciationForms
            :variant="variant"
            :writing="readingSection.entry.display_writing || ''"
          />
        </view>
        <BaseButton
          size="small"
          variant="ghost"
          text="打开词条"
          @click="goEntryDetail(readingSection.entry.id)"
        />
        <BaseButton
          size="small"
          variant="ghost"
          text="录下我这边的说法"
          @click="recordFor(readingSection.entry.id)"
        />
        <view
          v-if="box.sections.length > 1"
          class="box-actions"
        >
          <BaseButton
            variant="ghost"
            text="上一个词"
            @click="turnWord(-1)"
          />
          <BaseButton
            variant="ghost"
            text="下一个词"
            @click="turnWord(1)"
          />
        </view>
      </view>
      <view
        v-for="group in readingGroups"
        :key="group.id"
        class="box-directory"
      >
        <text class="box-heading">
          {{ group.label }}
        </text>
        <EntryRecordingCard
          v-for="item in group.items"
          :key="item.id"
          ref="readingRecordingCards"
          :compact="true"
          :community="false"
          :recording="item.recording"
        />
      </view>
      <text
        v-if="!readingGroups.length"
        class="box-note"
      >
        本集盒暂未收录这个词的读音。
      </text>
    </view>
    <view
      v-else-if="box"
      class="box-stack"
    >
      <template v-if="!pendingRoute">
        <view class="box-panel box-overview">
          <text
            v-if="!box.is_public"
            class="box-note"
          >
            仅自己可见
          </text>
          <text class="box-title">
            {{ box.title }}
          </text>
          <text v-if="box.description">
            {{ box.description }}
          </text>
          <text class="box-note">
            {{ box.entry_count }} 个词条 · {{ box.recording_count }} 段乡音
          </text>
          <view
            v-if="shareMessage"
            class="box-actions"
          >
            <BaseButton
              size="small"
              variant="ghost"
              class="box-overview__action"
              :open-type="shareType"
              :text="shareType || canSystemShare ? '分享集盒' : '复制集盒链接'"
              @click="shareCollection"
            />
          </view>
          <BaseButton
            v-if="box.editable"
            variant="ghost"
            :text="organizing ? '完成目录整理' : '整理目录'"
            @click="openManagement('organize')"
          />
          <BaseButton
            v-if="box.editable"
            variant="ghost"
            :text="editing ? '收起编辑' : '编辑盒签'"
            @click="openManagement('edit')"
          />
        </view>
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
            label="盒子简介"
            type="textarea"
          />
          <view class="box-actions">
            <text>公开集盒</text><TSwitch
              :value="form.is_public"
              @change="form.is_public = $event.value"
            />
          </view>
          <text class="box-note">
            公开后其他人可浏览；隐藏的词条或录音不会因此公开。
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
            <text>{{ entryTitle(entry) }} · {{ entry.summary }}</text><BaseButton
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
          v-for="(section, index) in box.sections"
          :key="section.id"
          class="box-panel box-section-panel"
        >
          <view class="box-actions">
            <BaseButton
              class="box-entry-title"
              variant="ghost"
              :text="entryTitle(section.entry)"
              @click="openSection(section.id)"
            />
            <text class="box-note">
              {{ section.recording_count }} 段录音
            </text>
            <BaseButton
              v-if="box.editable && organizing"
              size="small"
              variant="ghost"
              :text="expanded[section.id] ? '收起录音' : `展开 ${section.recording_count} 段录音`"
              :aria-expanded="Boolean(expanded[section.id])"
              @click="expanded[section.id] = !expanded[section.id]"
            />
          </view>
          <text class="box-note">
            {{ section.entry.summary }}
          </text>
          <view
            v-if="box.editable && organizing"
            class="box-actions"
          >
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
                <EntryRecordingCard
                  ref="recordingCards"
                  :compact="true"
                  :community="false"
                  :recording="item.recording"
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
                      :text="`改放：${entryTitle(link.entry)}`"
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
                <EntryRecordingCard
                  ref="candidateRecordingCards"
                  :community="false"
                  :recording="recording"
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
        v-if="box.pending.length"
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
            <EntryRecordingCard
              ref="pendingRecordingCards"
              :community="false"
              :recording="item.recording"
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
                :text="`归入：${entryTitle(link.entry)}`"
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
import { observeSharedOpen } from '@/services/shareObservation';
import TSwitch from '@tdesign/uniapp/switch/switch.vue';
import PageShell from '@/components/PageShell.vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseForm from '@/components/BaseForm.vue';
import BaseField from '@/components/BaseField.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import UnavailableContent from '@/components/UnavailableContent.vue';
import PronunciationForms from '@/components/PronunciationForms.vue';
import EntryRecordingCard from '@/components/EntryRecordingCard.vue';
import { requireAuth } from '@/services/authGuard';
import {
  getCollection, updateCollection, deleteCollection, addCollectionEntry,
  addCollectionRecording, removeCollectionItem, orderCollection,
} from '@/services/collections';
import {
  listEntries, listRecordings, entryTitle, dialectLabel, pageResults,
} from '@/services/entryRecording';
import {
  goBack, goEntryDetail, goRecord, goCollections, openPage, pageUrl, ROUTES,
} from '@/services/navigation';
import { confirm, notify } from '@/services/feedback';
import {
  collectionShareMessage, defaultContentShareMessage, qqContentShareMessage, syncContentShareMenu,
} from '@/services/contentShare';
import { canUseNativeMiniProgramShare, isQQMiniProgram } from '@/services/platform';
import {
  canUseSystemShare, hasShareTarget, sharePage, WECHAT_SHARE_IMAGE,
} from '@/services/pageShare';

export default {
  components: {
    TSwitch,
    PronunciationForms,
    PageShell,
    BaseButton,
    BaseForm,
    BaseField,
    BaseLoading,
    EmptyState,
    UnavailableContent,
    EntryRecordingCard,
  },
  data: () => ({
    id: null,
    box: null,
    loading: true,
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
    pageTitle() {
      if (this.readingSection) return '逐词阅读';
      if (this.pendingRoute) return '待整理录音';
      if (this.editing) return '编辑集盒';
      if (this.organizing) return '整理目录';
      return '集盒目录';
    },
    readingIndex() {
      return this.box?.sections?.findIndex((section) => section.id === this.readingSectionId) ?? -1;
    },
    readingSection() {
      return this.box?.sections?.[this.readingIndex];
    },
    readingGroups() {
      const confirmed = this.readingSection?.recordings.filter((item) => !item.needs_review) || [];
      return this.groups(confirmed);
    },
    shareType() { return canUseNativeMiniProgramShare() ? 'share' : ''; },
    canSystemShare: canUseSystemShare,
    shareMessage() {
      if (!hasShareTarget() || this.loading || this.busy || this.error) return null;
      return collectionShareMessage(this.box);
    },
  },
  watch: {
    shareMessage(message) {
      syncContentShareMenu(this, Boolean(message));
    },
  },
  onLoad(options = {}) {
    this.id = options.id;
    if (/^[1-9]\d*$/.test(options.section || '')) {
      this.readingSectionId = Number(options.section);
      this.readerRoute = true;
    }
    this.editing = options.mode === 'edit';
    this.organizing = options.mode === 'organize';
    this.pendingRoute = options.mode === 'pending';
    this.pendingOpen = this.pendingRoute;
  },
  onShow() {
    syncContentShareMenu(this, false);
    this.load();
  },
  // #ifdef MP-WEIXIN || MP-QQ
  onShareAppMessage() {
    if (isQQMiniProgram()) return qqContentShareMessage(this.shareMessage, 'collection');
    const { title, path } = this.shareMessage || defaultContentShareMessage();
    return { title, path, imageUrl: WECHAT_SHARE_IMAGE };
  },
  // #endif
  // #ifdef MP-WEIXIN
  onShareTimeline() {
    const { title, query = 'id=' } = this.shareMessage || defaultContentShareMessage();
    return { title, query, imageUrl: WECHAT_SHARE_IMAGE };
  },
  // #endif
  onHide() {
    this.stopRecordingPlayback();
  },
  onUnload() {
    this.stopRecordingPlayback();
  },
  methods: {
    openSection(section) {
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
    readSection(sectionId) {
      this.stopRecordingPlayback();
      this.readingSectionId = sectionId;
    },
    turnWord(step) {
      const count = this.box.sections.length;
      const next = (this.readingIndex + step + count) % count;
      this.readSection(this.box.sections[next].id);
    },
    stopRecordingPlayback() {
      [
        this.$refs.readingRecordingCards,
        this.$refs.recordingCards,
        this.$refs.candidateRecordingCards,
        this.$refs.pendingRecordingCards,
      ].flat().forEach((card) => {
        card?.stopPlayback();
      });
    },
    entryTitle,
    dialectLabel,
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
            label: dialectLabel(item.recording.usage_dialect),
            items: [],
          };
          groups.push(group);
        }
        group.items.push(item);
      });
      return groups;
    },
    async load() {
      this.loading = true;
      this.error = '';
      try {
        this.box = await getCollection(this.id);
        observeSharedOpen(collectionShareMessage(this.box)?.path);
        this.form = {
          title: this.box.title,
          description: this.box.description,
          is_public: this.box.is_public,
        };
        if (!this.readingSection) this.readingSectionId = null;
      } catch (error) {
        this.error = '集盒不存在、已设为私有或暂时无法读取';
      } finally {
        this.loading = false;
      }
    },
    async mutate(operation) {
      if (this.busy) return;
      this.busy = true;
      try {
        await operation();
        await this.load();
      } catch (error) {
        notify({
          title: error.message || '操作失败，请重试',
        });
      } finally {
        this.busy = false;
      }
    },
    async save() {
      if ((await this.$refs.form.validate()) !== true) return;
      await this.mutate(() => updateCollection(this.id, this.form));
    },
    async removeBox() {
      if (!(await confirm({
        title: '删除这个集盒？',
        content: '只删除盒内编排，词条和原始录音会保留。',
        danger: true,
      }))) return;
      this.busy = true;
      try {
        await deleteCollection(this.id);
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
      this.finding = true;
      try {
        this.candidates = pageResults(await listEntries({
          search: this.keyword,
          page_size: 10,
        }));
        this.entrySearched = true;
      } catch (error) {
        notify({
          title: '查找失败，请重试',
        });
      } finally {
        this.finding = false;
      }
    },
    addEntry(id) {
      return this.mutate(() => addCollectionEntry(this.id, id));
    },
    addRecording(id, entryId) {
      return this.mutate(() => addCollectionRecording(this.id, id, entryId));
    },
    reassignRecording(item, entryId) {
      return this.mutate(async () => {
        await addCollectionRecording(this.id, item.recording.id, entryId);
        await removeCollectionItem(this.id, 'recordings', item.id);
      });
    },
    async remove(kind, id) {
      if (!(await confirm({
        title: '从集盒移出？',
        content: kind === 'entries' ? '该词条及其盒内录音编排会移出，原始资料仍保留。' : '原始录音仍会保留。',
      }))) return;
      await this.mutate(() => removeCollectionItem(this.id, kind, id));
    },
    moveRecording(section, id) {
      const index = section.recordings.findIndex((item) => item.id === id);
      this.move(section.recordings, index, section.id);
    },
    move(items, index, sectionId) {
      if (index < 1) return;
      const ids = items.map((item) => item.id);
      [ids[index - 1], ids[index]] = [ids[index], ids[index - 1]];
      this.mutate(() => orderCollection(this.id, ids, sectionId));
    },
    async chooseRecordings(section, more = false) {
      if (this.picking) return;
      this.pickingSection = section;
      this.picking = true;
      this.pickError = '';
      const page = more === true ? this.recordingPage + 1 : 1;
      if (page === 1) this.recordings = [];
      try {
        const response = await listRecordings({
          entry_id: section.entry.id,
          page,
        });
        this.recordings = page === 1
          ? pageResults(response) : [...this.recordings, ...pageResults(response)];
        this.recordingPage = page;
        this.recordingNext = response.next;
      } catch (error) {
        this.pickError = '录音暂时无法读取';
      } finally {
        this.picking = false;
      }
    },
  },
};
</script>
<style src="@/styles/collections.scss" lang="scss"></style>
<style scoped>
.box-overview,
.box-section-panel {
  gap: var(--space-2);
}

.box-overview__action,
.box-section-panel .box-entry-title {
  flex: 0 1 auto;
  margin-inline: 0;
}

.box-section-panel .box-actions > .box-note {
  margin-inline-start: auto;
}
</style>
