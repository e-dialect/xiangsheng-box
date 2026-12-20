<template>
  <scroll-view
    scroll-y
    class="native-pane"
  >
    <view class="native-pane__body">
      <view class="native-pane__nav">
        <BaseButton
          size="small"
          variant="ghost"
          toolbar
          icon="arrow-left"
          title="返回"
          aria-label="返回"
          @click="close"
        />
        <BaseButton
          size="small"
          variant="ghost"
          toolbar
          icon="fullscreen"
          title="单独打开"
          aria-label="单独打开"
          @click="$emit('open')"
        />
      </view>
      <BaseLoading
        v-if="busy"
        text="正在打开…"
      />
      <EmptyState
        v-else-if="failed"
        title="没有读到内容"
        action-text="重试"
        @action="load"
      />
      <template v-else-if="entry">
        <CompactReadings
          :entry="entry"
          :title="entry.display_writing"
          tabbed
          :reading="target.params.reading"
          @choose="chooseReading"
          @open="$emit('open')"
        />
        <BaseButton
          size="small"
          text="我也来录"
          @click="record"
        />
      </template>
      <template v-else-if="concept">
        <view class="native-pane__title">
          {{ concept.label }}
        </view>
        <ConceptComparisonMatrix
          :concept-id="concept.id"
          :concept-label="concept.label"
          overview
          :expressions="expressions"
          :show-atlas="caps.hasAtlas"
        />
      </template>
      <template v-else-if="target.key === 'word'">
        <CompactReadings
          v-if="sounds.length"
          :sounds="sounds"
          :title="target.params.writing"
          tabbed
          :reading="target.params.reading"
          @choose="chooseReading"
          @open="$emit('open')"
        />
        <view
          v-else
          class="native-pane__title"
        >
          {{ target.params.writing }}
        </view>
        <ExampleAttestations
          v-if="examples.length"
          :examples="examples"
          :writing="target.params.writing"
        />
      </template>
      <CollectionBoxView
        v-else-if="target.key === 'collection' && (target.params.topic_id || target.params.preset)"
        v-model:mode="mode"
        :topic-id="Number(target.params.topic_id) || null"
        :preset="target.params.preset || ''"
        :dialect="target.params.dialect || ''"
        :initial-concept="target.params.concept || ''"
        @metadata="metadata = $event"
        @result-change="result = $event"
      />
    </view>
  </scroll-view>
</template>
<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import CollectionBoxView from '@/components/collections/CollectionBoxView.vue';
import ExampleAttestations from '@/components/lexicon/ExampleAttestations.vue';
import CompactReadings from '@/components/lexicon/CompactReadings.vue';
import ConceptComparisonMatrix from '@/components/lexicon/ConceptComparisonMatrix.vue';
import {
  entryShareMessage, officialCollectionShareMessage, publicPageShareMessage, writtenFormShare,
} from '@/services/contentShare';
import { closeDetailPane, bindPaneShare, updateReadingSelection } from '@/services/layoutState';
import { useDialectCapabilities } from '@/services/dialectCapabilities';
import { goRecord } from '@/services/navigation';
import { chooseSound, wordReadings } from '@/components/lexicon/wordPresentation';
import { primaryAccent } from '@/utils/readingPreference';
import { getEntry, pageResults } from '@/services/entryRecording';
import {
  getConcept, getConceptByCode, indexReaderItems, listExpressions, listWrittenForms,
} from '@/services/lexicon';

export default {
  components: {
    BaseButton,
    BaseLoading,
    EmptyState,
    CollectionBoxView,
    CompactReadings,
    ExampleAttestations,
    ConceptComparisonMatrix,
  },
  props: { target: { type: Object, required: true } },
  emits: ['open'],
  setup() { return { caps: useDialectCapabilities() }; },
  data() {
    return {
      metadata: null,
      result: null,
      releaseShare: null,
      entry: null,
      concept: null,
      senses: {},
      forms: [],
      examples: [],
      expressions: [],
      mode: this.target.params.mode || '',
      busy: false,
      failed: false,
    };
  },
  computed: {
    sounds() { return wordReadings(this.forms, this.senses, primaryAccent()); },
  },
  mounted() {
    this.releaseShare = bindPaneShare(this.target, () => this.publicCard());
    this.load();
  },
  beforeUnmount() { this.releaseShare?.(); },
  methods: {
    publicCard() {
      if (this.busy || this.failed) return null;
      const { path, params } = this.target;
      if (this.entry) return entryShareMessage(this.entry, Number(params.reading) || 0);
      if (this.concept) return publicPageShareMessage(path, {}, this);
      if (this.metadata) {
        return officialCollectionShareMessage({
          ...this.metadata,
          preset: this.metadata.kinship ? 'kinship' : params.preset,
          topicId: params.topic_id,
          kinshipResult: this.result,
        });
      }
      const active = chooseSound(this.sounds, {
        entry: Number(params.entry), reading: Number(params.reading), point: Number(params.point),
      });
      const primaryRecord = active?.originals.find((row) => (
        String(row.id) === params.entry
        && (!params.reading || String(row.reading) === params.reading)
      )) || active?.originals[0];
      return writtenFormShare({
        writing: params.writing, rows: this.forms, active, primaryRecord, examples: this.examples,
      });
    },
    chooseReading(sound) {
      const original = sound.originals?.[0];
      updateReadingSelection(this.target.path, {
        entry: original?.id,
        reading: original?.reading || sound.variant?.id,
        point: original?.reading ? null : sound.point,
        dialect: null,
        basis: null,
        sense: null,
      });
    },
    close() { closeDetailPane(); },
    record() { goRecord({ entry_id: this.entry.id, pron_id: this.target.params.reading }); },
    async load() {
      const { key, params } = this.target;
      this.busy = true;
      this.failed = false;
      try {
        if (key === 'entry') this.entry = await getEntry(params.id);
        if (key === 'concept') {
          this.concept = await (params.code
            ? getConceptByCode(params.code) : getConcept(params.id));
          this.expressions = pageResults(await listExpressions(this.concept.id, 1));
        }
        if (key === 'word') {
          const point = params.point || primaryAccent()?.id;
          const data = await listWrittenForms(params.writing, {
            page: 1,
            ...(params.entry ? { entry_id: params.entry } : {}),
            ...(params.concept ? { concept_id: params.concept } : {}),
            ...(point ? { preferred_dialect_id: point } : {}),
            ...(Array.from(params.writing).length === 1 ? { view: 'character' } : {}),
          });
          const rows = (data.entries || pageResults(data)).filter((item) => (
            (item.writing || item.display_writing) === params.writing
          ));
          this.forms = rows;
          this.senses = indexReaderItems(data.senses);
          this.examples = (data.example_uses || []).filter((item) => (
            item.writing === params.writing
          ));
          if (!this.sounds.length && !this.examples.length) this.failed = true;
        }
      } catch { this.failed = true; } finally { this.busy = false; }
    },
  },
};
</script>
<style scoped>
.native-pane { height: 100%; }
.native-pane__body {
  display: grid;
  gap: 16px;
  padding: 20px;
  grid-template-columns: minmax(0, 1fr);
}
.native-pane__nav { display: flex; justify-content: space-between; }
.native-pane__title { font-weight: 700; font-size: var(--font-size-xl); }
</style>
