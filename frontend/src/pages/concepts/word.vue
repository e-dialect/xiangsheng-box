<template>
  <PageShell
    title="读音与用法"
    :back-fallback="browseRoute"
    :scroll-into-view="target"
  >
    <BaseLoading
      v-if="busy && !active"
      text="正在查读音…"
    />
    <EmptyState
      v-else-if="!active"
      title="这个写法暂时没有可读的词条"
      :action-text="failed ? '重试' : '返回查词'"
      @action="retry"
    />
    <view
      v-else
      class="word-page"
    >
      <view
        id="word-head"
        class="word-head"
      >
        <view class="word-head__line">
          <ReadingHeadword
            class="word-title"
            :writing="writing"
            :entry="active.entry"
            :variant="active.variant"
            :compact="false"
            hide-source
            in-accent-section
          />
          <view class="word-place">
            <text>{{ active.region }}</text>
            <text v-if="active.kind">
              {{ active.kind }}
            </text>
            <text v-if="active.disputed">
              读音有分歧
            </text>
            <BaseButton
              v-if="sounds.length > 1 || more"
              class="word-jump"
              size="small"
              variant="ghost"
              text="比较这个词的读音"
              @click="jumpTo('word-compare')"
            />
          </view>
        </view>
        <text
          v-if="missingAccent"
          class="word-caption"
        >
          优先口音为{{ preferredPlace }}，目前显示{{ active.region }}的读法。
        </text>
        <view class="word-meanings">
          <view
            v-for="(meaning, position) in active.meanings"
            :key="meaning.key"
            class="word-meaning expression-sense"
          >
            <view class="word-meaning__line">
              <text
                v-if="active.meanings.length > 1"
                class="word-number"
              >
                {{ position + 1 }}
              </text>
              <view class="word-meaning__body">
                <ReaderText
                  v-if="meaning.text"
                  class="word-meaning__text"
                  :text="meaning.text"
                  :tokens="meaning.tokens"
                  :entry-id="meaning.entryId"
                />
                <text
                  v-if="!meaning.text && !meaning.examples.length"
                  class="word-caption"
                >
                  {{ meaning.readingOnly ? '仅收字音' : '释义待补充' }}
                </text>
                <template v-if="position === 0">
                  <AccentRecordings
                    v-if="active.recordings.length"
                    ref="players"
                    :key="active.key"
                    :recordings="active.recordings"
                    :label="active.region"
                  />
                  <view
                    v-else-if="active.sample"
                    class="word-sample"
                  >
                    <CitySpeechExample
                      ref="players"
                      :variant="active.sample"
                      :writing="writing"
                    />
                  </view>
                </template>
                <text
                  v-if="meaning.note && !meaning.readingOnly"
                  class="word-caption"
                >
                  {{ meaning.note }}
                </text>
                <SenseExamples
                  :examples="meaning.examples"
                  :entry-id="meaning.entryId"
                  :headword="writing"
                  compact
                />
              </view>
            </view>
          </view>
        </view>
        <view
          v-if="active.forms.length"
          class="word-sounds"
        >
          <view
            v-for="sound in active.forms"
            :key="sound.key"
            class="word-sound"
          >
            <text class="word-caption">
              {{ sound.label }}音标
            </text>
            <text class="word-ipa">
              {{ sound.ipa }}
            </text>
            <text v-if="sound.meanings.length && sound.meanings.length < active.meanings.length">
              释义 {{ sound.meanings.join('、') }}
            </text>
          </view>
        </view>
        <view
          v-if="links.length || otherUses"
          class="word-concepts"
        >
          <BaseButton
            v-for="item in links"
            :key="item.id"
            variant="ghost"
            shape="rectangle"
            size="small"
            :text="item.title"
            @click="openRelated(item)"
          />
          <BaseButton
            v-if="otherUses"
            size="small"
            shape="rectangle"
            variant="ghost"
            text="查看这个写法的所有用法 ›"
            @click="showAll"
          />
        </view>
      </view>

      <view
        v-if="sounds.length > 1 || more"
        id="word-compare"
        class="word-panel word-compare"
      >
        <view class="word-section-heading">
          <text class="word-heading">
            各地读音
          </text>
          <text class="word-caption">
            点读音看当地用法
          </text>
        </view>
        <view
          v-for="group in sections"
          :key="group.title"
          class="word-section"
        >
          <text
            v-if="group.title"
            class="word-caption"
          >
            {{ group.title }}
          </text>
          <BaseButton
            v-for="item in group.items"
            :key="item.key"
            class="word-option"
            :class="{ 'word-option--selected': item.key === active.key }"
            :aria-pressed="String(item.key === active.key)"
            :aria-label="item.label"
            variant="ghost"
            shape="rectangle"
            block
            @click="choose(item)"
          >
            <view class="word-option__row">
              <view>
                <view class="word-option__region">
                  {{ item.region }}
                </view>
                <text
                  v-if="item.caption"
                  class="word-caption"
                >
                  {{ item.caption }}
                </text>
              </view>
              <view>
                <view class="word-option__reading">
                  {{ item.reading || item.fallback }}
                </view>
                <text
                  v-if="item.ipa"
                  class="word-caption word-ipa"
                >
                  {{ item.ipa }}
                </text>
                <view
                  v-if="item.hint"
                  class="word-caption word-option__hint"
                >
                  {{ item.hint }}
                </view>
              </view>
              <text
                class="word-option__marker"
                aria-hidden="true"
              >
                {{ item.key === active.key ? '✓' : '›' }}
              </text>
            </view>
          </BaseButton>
        </view>
        <BaseButton
          v-if="more"
          block
          size="small"
          variant="ghost"
          :loading="busy"
          :text="failed ? '重试加载' : '更多读音和用法'"
          @click="load(more)"
        />
      </view>

      <view class="word-records">
        <BaseButton
          size="small"
          variant="ghost"
          :text="active.originals.length > 1 && showOriginals ? '收起具体词条' : '查看具体词条'"
          :aria-expanded="active.originals.length > 1 ? String(showOriginals) : undefined"
          @click="chooseOriginal"
        />
        <BaseButton
          v-if="canCompareAccents"
          size="small"
          variant="ghost"
          text="比较地区口音"
          @click="openAccents"
        />
        <BaseButton
          v-if="wordCard"
          size="small"
          variant="ghost"
          text="看词卡"
          @click="previewCard"
        />
        <view
          v-if="showOriginals"
          class="word-originals"
        >
          <BaseButton
            v-for="(record, index) in active.originals"
            :key="record.key"
            size="small"
            variant="ghost"
            :text="record.title || (active.region + '词条 ' + (index + 1))"
            @click="openOriginal(record)"
          />
        </view>
      </view>
    </view>
  </PageShell>
</template>

<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import PageShell from '@/components/PageShell.vue';
import CitySpeechExample from '@/components/CitySpeechExample.vue';
import SenseExamples from '@/components/SenseExamples.vue';
import AccentRecordings from '@/components/lexicon/AccentRecordings.vue';
import ReadingHeadword from '@/components/lexicon/ReadingHeadword.vue';
import ReaderText from '@/components/lexicon/ReaderText.vue';
import { chooseSound, wordReadings } from '@/components/lexicon/wordPresentation';
import { openPage, ROUTES } from '@/services/navigation';
import {
  LEXICON_ROUTE, listWrittenForms, indexReaderItems, openConcept,
} from '@/services/lexicon';
import { primaryAccent, refreshReadingAccent } from '@/utils/readingPreference';
import { isHinghwaDialect, readingLocation } from '@/utils/dialectTree';
import { writtenFormShare } from '@/services/contentShare';
import { showWechatShareMenu } from '@/services/pageShare';
import { isWechatMiniProgram } from '@/services/platform';

function positive(value) {
  return /^[1-9][0-9]*$/.test(value) && Number.isSafeInteger(Number(value)) ? Number(value) : null;
}

function decodeWriting(value) {
  if (typeof value !== 'string') return '';
  try {
    const writing = /%[A-F0-9]{2}/iu.test(value) ? decodeURIComponent(value) : value;
    return Array.from(writing).length <= 160 ? writing.trim() : '';
  } catch { return ''; }
}

export default {
  components: {
    BaseButton,
    BaseLoading,
    CitySpeechExample,
    AccentRecordings,
    EmptyState,
    PageShell,
    ReadingHeadword,
    ReaderText,
    SenseExamples,
  },
  data() {
    return {
      browseRoute: LEXICON_ROUTE,
      writing: '',
      conceptId: null,
      rankEntry: null,
      rankDialect: null,
      sharedReading: false,
      concept: null,
      otherUses: false,
      preferred: {},
      rows: [],
      senses: {},
      more: null,
      busy: false,
      failed: false,
      showOriginals: false,
      target: '',
      requestId: 0,
    };
  },
  computed: {
    readingAccent: primaryAccent,
    preferredDialectId() {
      return this.sharedReading ? null : positive(this.readingAccent?.id);
    },
    sounds() { return wordReadings(this.rows, this.senses, this.readingAccent); },
    active() {
      if (this.preferred.key || this.preferred.reading || this.preferred.point) {
        return chooseSound(this.sounds, this.preferred);
      }
      const hasReading = (sound) => sound.variant || sound.recordings.length;
      return this.sounds.find((sound) => sound.accentPriority && hasReading(sound))
        || (this.missingAccent && this.sounds.find(hasReading))
        || chooseSound(this.sounds, this.preferred);
    },
    canCompareAccents() {
      return this.sounds.some(({ dialect }) => isHinghwaDialect(dialect));
    },
    missingAccent() {
      return this.canCompareAccents && isHinghwaDialect(this.readingAccent)
        && !this.preferred.key && !this.preferred.reading && !this.preferred.point
        && !this.sounds.some((sound) => (
          sound.accentPriority && (sound.variant || sound.recordings.length)
        ));
    },
    preferredPlace() { return readingLocation(this.readingAccent); },
    wordCard() { return writtenFormShare(this)?.imageUrl || ''; },
    primaryRecord() {
      const { entry, reading } = this.preferred;
      return this.active?.originals.find((row) => (
        Number(row.id) === entry && (!reading || row.reading === reading)
      )) || this.active?.originals[0];
    },
    links() {
      const unique = new Map();
      this.active?.meanings.forEach((meaning) => {
        meaning.concepts.forEach((link) => {
          const action = link.relation_type === 'exact' ? '各地说法' : link.relation_label || '相关说法';
          unique.set(link.id, { ...link, title: `${link.label} · ${action} ›` });
        });
      });
      return [...unique.values()];
    },
    sections() {
      const main = [];
      const character = [];
      this.sounds.forEach((sound) => {
        const caption = [sound.kind, sound.disputed ? '有分歧' : '',
          sound.recordings.length ? '有录音' : ''].filter(Boolean).join(' · ');
        const hint = sound.meanings.map((m) => m.hint).filter(Boolean).join(' ');
        const target = sound.readingOnly ? character : main;
        const ipa = sound.forms.map((item) => item.ipa).join(' / ');
        const generic = sound.recordings.length ? '听录音' : '查看用法';
        target.push({
          key: sound.key,
          region: sound.region,
          reading: sound.reading.replace(/□/gu, '—'),
          fallback: sound.planView ? '本调待核' : generic,
          label: [sound.region, caption, sound.reading, hint].filter(Boolean).join('，'),
          caption,
          ipa,
          hint,
        });
      });
      return [
        { title: '', items: main },
        { title: '单字文白读音', items: character },
      ].filter((group) => group.items.length);
    },
  },
  watch: {
    preferredDialectId() {
      if (this.writing && this.preferredDialectId !== this.rankDialect) this.load();
    },
  },
  onLoad(options = {}) {
    this.writing = decodeWriting(options.writing);
    this.preferred = {
      entry: positive(options.entry),
      reading: positive(options.reading),
      point: positive(options.point),
    };
    this.rankEntry = this.preferred.entry;
    this.sharedReading = Boolean(this.preferred.reading || this.preferred.point);
    this.conceptId = positive(options.concept);
    if (this.writing) this.load();
  },
  onShow() {
    refreshReadingAccent();
    if (isWechatMiniProgram()) showWechatShareMenu();
  },
  onHide() { this.stopSound(); },
  onUnload() {
    this.requestId += 1;
    this.stopSound();
  },
  methods: {
    openAccents() {
      const shown = this.missingAccent ? this.readingAccent : this.active?.dialect;
      openPage(ROUTES.accents, { left: shown?.qualified_code });
    },
    stopSound() {
      [this.$refs.players].flat().forEach((player) => player?.stopPlayback?.());
    },
    async load(page = 1) {
      if (!this.writing || (this.busy && page > 1)) return;
      if (page === 1) this.rankDialect = this.preferredDialectId;
      this.busy = true;
      this.failed = false;
      this.requestId += 1;
      const { requestId } = this;
      try {
        const result = await listWrittenForms(this.writing, {
          page,
          ...(this.conceptId ? { concept_id: this.conceptId } : {}),
          ...(this.rankEntry ? { entry_id: this.rankEntry } : {}),
          ...(this.rankDialect ? { preferred_dialect_id: this.rankDialect } : {}),
        });
        if (requestId !== this.requestId) return;
        if (result.writing !== this.writing || !Array.isArray(result.results)) throw Error();
        this.rows = [...(page === 1 ? [] : this.rows), ...result.results];
        this.senses = {
          ...(page === 1 ? {} : this.senses), ...indexReaderItems(result.senses),
        };
        this.more = result.next;
        this.concept = result.concept;
        this.otherUses = result.other_uses;
      } catch {
        if (requestId === this.requestId) this.failed = true;
      } finally {
        if (requestId === this.requestId) this.busy = false;
      }
    },
    retry() {
      if (this.failed) this.load();
      else openPage(ROUTES.search);
    },
    choose(item) {
      if (this.active?.key === item.key && !this.missingAccent) return;
      this.stopSound();
      this.preferred = { key: item.key };
      this.showOriginals = false;
      this.jumpTo('word-head');
    },
    jumpTo(target) {
      this.target = '';
      this.$nextTick(() => { this.target = target; });
    },
    chooseOriginal() {
      if (this.active.originals.length === 1) this.openOriginal(this.primaryRecord);
      else this.showOriginals = !this.showOriginals;
    },
    previewCard() {
      if (this.wordCard) uni.previewImage({ urls: [this.wordCard], current: this.wordCard });
    },
    openOriginal(item) {
      openPage(ROUTES.entryDetail, {
        id: item.id, reading: item.reading,
      });
    },
    openRelated(item) { openConcept(item.id, item.code); },
    showAll() {
      openPage(ROUTES.writtenForm, {
        writing: this.writing,
        entry: this.primaryRecord.id,
        reading: this.primaryRecord.reading,
        point: this.primaryRecord.reading ? undefined : this.active.point,
      });
    },
  },
};
</script>

<style scoped>
.word-page,
.word-head,
.word-panel,
.word-sounds,
.word-section,
.word-meanings,
.word-originals {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  min-width: 0;
  gap: 12px;
  overflow-wrap: anywhere;
}
.word-page {
  max-width: 46rem;
  margin-inline: auto;
  padding-bottom: 24px;
}
.word-head,
.word-panel {
  padding: 16px;
  background: var(--surface-color);
  border-radius: var(--radius-lg);
  border: 1px solid var(--border-color);
}
.word-head {
  border-top: 3px solid var(--accent-color);
}
.word-head__line,
.word-section-heading,
.word-concepts,
.word-place,
.word-sound,
.word-sample {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 12px;
}
.word-head__line,
.word-section-heading {
  justify-content: space-between;
}
.word-title { min-width: 0; }
.word-place {
  color: var(--accent-color);
  font-weight: 700;
  line-height: 1.6;
  font-size: 15px;
}
.word-sounds {
  border-top: 1px solid var(--border-color);
  padding-top: 10px;
  gap: 5px;
}
.word-sound { font-size: 16px; }
.word-ipa {
  font-family: 'Helvetica Neue', Arial, sans-serif;
  word-spacing: .25em;
  line-height: 1.55;
}
.word-heading,
.word-meaning__text {
  font-size: 18px;
  line-height: 1.6;
  font-weight: 650;
}
.word-caption {
  color: var(--text-secondary-color);
  font-size: 13px;
  line-height: 1.6;
  font-weight: 400;
}
.word-meaning + .word-meaning,
.word-concepts {
  border-top: 1px solid var(--border-color);
  padding-top: 10px;
}
.word-meaning__line { display: flex; gap: 12px; }
.word-meaning__body { flex: 1; min-width: 0; }
.word-number {
  font-weight: 700;
  font-size: 16px;
  color: var(--accent-color);
  line-height: 1.8;
}
.word-meaning :deep(.sense-examples__label) {
  color: var(--accent-color);
  font-weight: 650;
}
.word-meaning :deep(.sense-examples__content) {
  font-size: 16px;
}
.word-meaning :deep(.sense-examples__item) {
  border-color: var(--accent-color);
}
.word-compare { gap: 14px; }
.word-section { gap: 6px; }
.word-page :deep(.base-button--ghost) {
  --td-button-border-width: 0px;
  --td-button-primary-outline-border-color: transparent;
  --td-button-primary-outline-active-border-color: transparent;
  --td-button-border-radius: var(--radius-sm);
  margin: 0;
  min-height: 36px;
  height: auto;
  padding: 4px;
  line-height: 1.55;
  color: var(--accent-color);
  background: transparent;
  white-space: normal;
  font-size: 14px;
}
.word-page :deep(.base-button.word-option) {
  background: var(--surface-subtle-color);
  padding: 0;
}
.word-page :deep(.base-button.word-option--selected) {
  background: var(--accent-subtle-color);
  box-shadow: inset 3px 0 var(--accent-color);
}
.word-option :deep(.t-button__content) {
  width: 100%;
  min-width: 0;
}
.word-option__row {
  display: grid;
  grid-template-columns: minmax(84px, 36%) minmax(0, 1fr) 12px;
  gap: 8px;
  align-items: center;
  padding: 12px;
  width: 100%;
  box-sizing: border-box;
  color: var(--text-color);
  text-align: left;
}
.word-option__region {
  font-size: 14px;
  font-weight: 600;
}
.word-option__reading {
  font-size: 16px;
  font-weight: 700;
  color: var(--accent-color);
}
.word-option__hint {
  display: -webkit-box;
  overflow: hidden;
  -webkit-box-orient: vertical;
  -webkit-line-clamp: 2;
}
.word-option__marker {
  font-size: 17px;
  color: var(--accent-color);
}
.word-records {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 6px 12px;
  padding-block: 6px;
}
.word-originals {
  width: 100%;
  border-top: 1px solid var(--border-color);
  padding-block: 6px;
  justify-items: start;
}
.word-jump { justify-self: start; }
.word-meanings { gap: 12px; }
.word-meaning__body { display: grid; gap: 6px; }
.word-head__line { align-items: flex-start; }
.word-page :deep(.word-meaning__body .accent-recordings) { margin-block: 4px; }
@media (min-width: 700px) {
  .word-head, .word-panel { padding: 24px; }
  .word-title :deep(.headword__writing) { font-size: 46px; }
  .word-option__row { grid-template-columns: 25% minmax(0, 1fr) 16px; }
  .word-records { padding-block: 12px; }
}
@media (max-width: 354px) {
  .word-panel { padding: 12px; }
  .word-option__row { padding: 10px; gap: 4px; }
}
</style>
