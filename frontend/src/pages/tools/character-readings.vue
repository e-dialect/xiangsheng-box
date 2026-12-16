<template>
  <PageShell
    title="逐字查音"
    :back-fallback="searchRoute"
  >
    <view class="lookup">
      <BaseForm
        ref="form"
        :data="form"
        :rules="rules"
      >
        <BaseField
          v-model="form.text"
          name="text"
          label="要查的汉字"
          help="最多 32 个字符。逐字查看各地资料，不能据此推断整句自然读法。"
          placeholder="输入一个字或一串汉字"
          clearable
          @confirm="lookup"
        />
        <BaseButton
          text="查字音"
          variant="ghost"
          block
          :loading="loading"
          @click="lookup"
        />
      </BaseForm>
      <view
        v-if="canCompareAccents"
        class="links"
      >
        <BaseButton
          size="small"
          variant="ghost"
          :text="readingAccentLabel || '选口音与比较'"
          @click="openAccents"
        />
        <BaseButton
          v-if="hasOtherAccents"
          size="small"
          variant="ghost"
          :text="showOtherAccents ? '收起其他口音' : '查看其他口音'"
          :aria-expanded="String(showOtherAccents)"
          @click="showOtherAccents = !showOtherAccents"
        />
      </view>
      <BaseLoading
        v-if="loading"
        text="正在查找字音…"
      />
      <EmptyState
        v-else-if="error"
        title="字音资料读取失败"
        description="输入已保留，可以修改或重试。"
        action-text="重试"
        @action="lookup"
      />
      <view
        v-for="(row, index) in rows"
        :key="index"
        class="character"
      >
        <text class="character__title">
          {{ row.character.trim() || '空格' }}
        </text>
        <text
          v-if="!row.entries.length && !row.character_readings?.length"
          class="note"
        >
          {{ missingLabel(row.kind) }}
        </text>
        <text
          v-if="missingCitation(row)"
          class="note"
        >
          {{ readingAccentLabel }}暂无这条单字本调资料
        </text>
        <view
          v-if="accentRows(row.character_readings).length"
          class="entry"
        >
          <text>单字表 · 本调</text>
          <view
            v-for="reading in accentRows(row.character_readings)"
            :key="reading.id || reading.dialect?.qualified_code"
            class="reading"
          >
            <text>{{ readingPoint(reading) }}</text>
            <PronunciationForms
              :variant="reading"
              :writing="row.character"
            />
            <BaseButton
              v-if="reading.ipa && reading.dialect?.qualified_code"
              size="small"
              variant="ghost"
              text="试音 · 单字本调"
              @click="previewCitation(row.character, reading)"
            />
          </view>
        </view>
        <view
          v-for="entry in row.entries"
          :key="entry.id"
          class="entry"
        >
          <text>{{ entry.writings.join('、') }} · {{ entry.summary || '释义待补' }}</text>
          <text
            v-if="entry.status === 'disputed'"
            class="note"
          >
            词条有分歧
          </text>
          <text
            v-if="!accentRows(entry.readings).length"
            class="note"
          >
            {{ missingEntryReading(entry) }}
          </text>
          <view
            v-for="reading in accentRows(entry.readings)"
            :key="reading.id"
            class="reading"
          >
            <text>
              {{ readingPoint(reading) }}{{ reading.status === 'disputed' ? ' · 读音有分歧' : '' }}
            </text>
            <PronunciationForms
              :variant="reading"
              :writing="row.character"
            />
            <text
              v-for="source in reading.sources"
              :key="source.id"
              class="note"
            >
              {{ source.relation }} · {{ source.citation }}
            </text>
            <text
              v-if="!reading.sources.length"
              class="note"
            >
              此读音的直接出处待补
            </text>
          </view>
          <view class="links">
            <BaseButton
              size="small"
              variant="ghost"
              text="查看词条"
              @click="goEntryDetail(entry.id)"
            />
            <BaseButton
              size="small"
              variant="ghost"
              text="查看词条来源"
              @click="openSources(entry.id)"
            />
            <BaseButton
              size="small"
              variant="ghost"
              text="录下我的字音"
              @click="recordCharacter(entry.id)"
            />
          </view>
          <BaseButton
            v-for="recording in accentRows(entry.recordings)"
            :key="recording.id"
            size="small"
            variant="ghost"
            :text="recordingCaption(recording)"
            @click="goRecordingDetail(recording.id)"
          />
        </view>
      </view>
    </view>
  </PageShell>
</template>

<script>
import PageShell from '@/components/PageShell.vue';
import BaseForm from '@/components/BaseForm.vue';
import BaseField from '@/components/BaseField.vue';
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import { recordingReadingLabel } from '@/services/recordingReadingType';
import EmptyState from '@/components/EmptyState.vue';
import PronunciationForms from '@/components/PronunciationForms.vue';
import { openCitySpeech } from '@/services/citySpeech';
import { lookupCharacterReadings } from '@/services/entryRecording';
import {
  goEntryDetail, goRecord, goRecordingDetail, openPage, ROUTES,
} from '@/services/navigation';
import { productProfile } from '@/services/productProfile';
import { isHinghwaDialect, readingLocation } from '@/utils/dialectTree';
import { hanCharacters } from '@/utils/pronunciationAlignment';
import {
  accentRank, orderByAccent, primaryAccent, refreshReadingAccent,
} from '@/utils/readingPreference';

export default {
  components: {
    PageShell, BaseForm, BaseField, BaseButton, BaseLoading, EmptyState, PronunciationForms,
  },
  data() {
    return {
      searchRoute: ROUTES.search,
      form: { text: '' },
      initialQuery: '',
      rules: {
        text: [{
          validator: (value) => Boolean(value?.trim()) && Array.from(value).length <= 32,
          message: '请输入 1 至 32 个字符',
        }],
      },
      rows: [],
      showOtherAccents: false,
      loading: false,
      error: false,
      version: 0,
    };
  },
  computed: {
    readingAccent: primaryAccent,
    readingAccentLabel() {
      return isHinghwaDialect(this.readingAccent) ? readingLocation(this.readingAccent) : '';
    },
    accentEvidence() {
      return this.rows.flatMap((row) => [
        ...(row.character_readings || []),
        ...(row.entries || []).flatMap((entry) => [...entry.readings, ...entry.recordings]),
      ]);
    },
    canCompareAccents() {
      return productProfile.key === 'pxm' || Boolean(this.readingAccentLabel)
        || this.accentEvidence.some(({ dialect }) => isHinghwaDialect(dialect));
    },
    hasOtherAccents() {
      return Boolean(this.readingAccentLabel) && this.accentEvidence.some(({ dialect }) => (
        (!dialect || isHinghwaDialect(dialect)) && !accentRank(dialect, this.readingAccent)
      ));
    },
  },
  watch: {
    'form.text': function clearPreviousLookup() {
      this.version += 1;
      this.rows = [];
      this.showOtherAccents = false;
      this.loading = false;
      this.error = false;
    },
  },
  onLoad(options = {}) {
    let text = typeof options.text === 'string' ? options.text : '';
    // #ifdef MP-WEIXIN
    try { text = decodeURIComponent(text); } catch { /* Preserve literal percent signs. */ }
    // #endif
    this.form.text = text;
    if (text.length <= 64 && [...text].length <= 32 && hanCharacters(text).join('') === text) {
      this.initialQuery = text;
    }
  },
  async onReady() {
    const text = this.initialQuery;
    this.initialQuery = '';
    if (!text) return;
    await this.$nextTick();
    if (this.$refs.form && this.form.text === text && !this.loading) await this.lookup();
  },
  onShow() { refreshReadingAccent(); },
  methods: {
    goEntryDetail,
    goRecordingDetail,
    recordCharacter(entryId) { goRecord({ entry_id: entryId }); },
    recordingCaption(recording) {
      const label = recordingReadingLabel(recording);
      return ['听词条录音', this.readingPoint(recording), label && `投稿标注 ${label}`].filter(Boolean).join(' · ');
    },
    readingPoint(item) { return readingLocation(item.dialect) || item.district || '口音待补'; },
    accentRows(rows = []) {
      const sorted = orderByAccent(rows, this.readingAccent);
      if (!this.readingAccentLabel || this.showOtherAccents) return sorted;
      return sorted.filter(({ dialect }) => accentRank(dialect, this.readingAccent)
        || (dialect && !isHinghwaDialect(dialect)));
    },
    missingCitation(row) {
      return this.readingAccentLabel && row.character_readings?.length
        && !this.accentRows(row.character_readings).length;
    },
    missingEntryReading(entry) {
      return entry.readings.length && this.readingAccentLabel
        ? `${this.readingAccentLabel}暂无词条读音` : '尚无公开读音标注';
    },
    openAccents() {
      const left = this.readingAccentLabel ? this.readingAccent.qualified_code : undefined;
      openPage(ROUTES.accents, { left });
    },
    previewCitation(character, reading) {
      openCitySpeech(character, reading.dialect.qualified_code, {
        expectedIpa: reading.ipa, style: 'citation',
      });
    },
    openSources(id) { openPage(ROUTES.entryReview, { entry_id: id }); },
    missingLabel(kind) {
      if (kind === 'separator') return '标点或空白，无单字读音';
      if (kind === 'other') return '非汉字，未查读音';
      return '尚无这个字的公开词条';
    },
    async lookup() {
      const { text } = this.form;
      if (this.loading || (await this.$refs.form.validate()) !== true) return;
      if (this.loading || this.form.text !== text) return;
      const version = this.version + 1;
      this.version = version;
      this.loading = true;
      this.error = false;
      this.rows = [];
      try {
        const rows = await lookupCharacterReadings(text);
        if (version === this.version) this.rows = rows;
      } catch {
        if (version === this.version) this.error = true;
      } finally {
        if (version === this.version) this.loading = false;
      }
    },
  },
};
</script>

<style scoped>
.lookup, .character, .entry, .reading { display: grid; gap: var(--space-3); min-width: 0; }
.lookup { max-width: 700px; margin: 0 auto; padding: var(--space-4); }
.character {
  padding: var(--space-4);
  background: var(--surface-color);
  border-radius: var(--radius-lg);
  overflow-wrap: anywhere;
}
.character__title { font-size: 1.35rem; font-weight: 700; }
.entry, .reading { border-top: 1px solid var(--border-color); padding-top: var(--space-3); }
.links { display: flex; flex-wrap: wrap; gap: var(--space-2); }
.note { color: var(--text-secondary-color); font-size: 0.875rem; }
</style>
