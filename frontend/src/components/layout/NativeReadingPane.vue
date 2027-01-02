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
      <template v-else-if="concept">
        <view class="native-pane__title">
          {{ concept.label }}
        </view>
        <ConceptComparisonMatrix
          :concept-id="concept.id"
          :concept-label="concept.label"
          :initial-focus="{ place: target.params.place, layer: target.params.layer }"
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
          :sense="target.params.sense"
          :family-reading="target.params.family_reading"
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
    </view>
  </scroll-view>
</template>
<script>
import BaseButton from '@/components/BaseButton.vue';
import BaseLoading from '@/components/BaseLoading.vue';
import EmptyState from '@/components/EmptyState.vue';
import ExampleAttestations from '@/components/lexicon/ExampleAttestations.vue';
import CompactReadings from '@/components/lexicon/CompactReadings.vue';
import ConceptComparisonMatrix from '@/components/lexicon/ConceptComparisonMatrix.vue';
import {
  publicPageShareMessage, writtenFormSense, writtenFormShare,
} from '@/services/contentShare';
import { closeDetailPane, bindPaneShare, updateReadingSelection } from '@/services/layoutState';
import { useDialectCapabilities } from '@/services/dialectCapabilities';
import { chooseSound, wordReadings } from '@/components/lexicon/wordPresentation';
import { primaryAccent } from '@/utils/readingPreference';
import { pageResults } from '@/services/entryRecording';
import {
  getConcept, getConceptByCode, indexReaderItems, listExpressions, listWrittenForms,
} from '@/services/lexicon';

export default {
  components: {
    BaseButton,
    BaseLoading,
    EmptyState,
    CompactReadings,
    ExampleAttestations,
    ConceptComparisonMatrix,
  },
  props: { target: { type: Object, required: true } },
  emits: ['open'],
  setup() { return { caps: useDialectCapabilities() }; },
  data() {
    return {
      releaseShare: null,
      concept: null,
      senses: {},
      forms: [],
      examples: [],
      expressions: [],
      busy: false,
      failed: false,
    };
  },
  computed: {
    sounds() { return wordReadings(this.forms, this.senses, primaryAccent(), { bySense: true }); },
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
      if (this.concept) return publicPageShareMessage(path, {}, this);
      const reading = params.reading || params.family_reading;
      const active = chooseSound(this.sounds, {
        sense: Number(params.sense),
        entry: Number(params.entry),
        reading: Number(reading),
        point: Number(params.point),
      });
      const primaryRecord = active?.originals.find((row) => (
        String(row.id) === params.entry
        && (!reading || String(row.reading) === reading)
      )) || active?.originals[0];
      return writtenFormShare({
        writing: params.writing,
        rows: this.forms,
        active,
        primaryRecord,
        examples: this.examples,
        preferred: params,
      });
    },
    chooseReading(sound, projected) {
      const original = sound.originals?.[0];
      const reading = original?.reading || sound.variant?.id;
      updateReadingSelection(this.target.path, {
        entry: original?.id,
        reading: projected ? null : reading,
        family_reading: projected ? reading : null,
        point: original?.reading ? null : sound.point,
        dialect: null,
        basis: null,
        sense: writtenFormSense({
          writing: sound.writing, rows: this.forms, active: sound, primaryRecord: original,
        }),
      });
    },
    close() { closeDetailPane(); },
    async load() {
      const { key, params } = this.target;
      this.busy = true;
      this.failed = false;
      try {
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
