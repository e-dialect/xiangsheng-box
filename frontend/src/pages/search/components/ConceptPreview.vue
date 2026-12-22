<template>
  <view
    class="meaning"
    @tap="$emit('open')"
  >
    <view
      class="meaning__heading"
      role="button"
      tabindex="0"
      :aria-label="'查看' + concept.label + '的各地说法' + (map ? '和地图' : '')"
      @keydown.enter.space.prevent="$emit('open')"
    >
      <view class="meaning__title">
        「{{ concept.label }}」各地怎么说
      </view>
      <text class="meaning__link">
        {{ map ? '看地图' : '对比' }} ›
      </text>
    </view>
    <view
      v-if="rows.length"
      class="meaning__grid"
    >
      <view
        v-for="row in rows"
        :key="row.key"
        class="meaning__place"
      >
        <view
          class="meaning__label"
          :title="row.label"
        >
          <text class="meaning__region">
            {{ row.place }}
          </text>
          <view
            v-if="row.pairs.length"
            class="meaning__pairs"
            :aria-label="row.writing + ' ' + row.pinyin"
          >
            <view
              v-for="(pair, index) in row.pairs"
              :key="index"
              class="meaning__pair"
            >
              <text class="meaning__tone">
                {{ pair.spelling }}
              </text>
              <text class="meaning__word">
                {{ pair.han }}
              </text>
              <ReadingStratumBadge
                v-if="row.marks?.[index] || row.inferred"
                :stratum="row.marks?.[index]"
                :inferred="row.inferred"
              />
            </view>
          </view>
          <view v-else>
            <view
              v-if="row.pinyin"
              class="meaning__tone"
            >
              {{ row.pinyin }}
            </view>
            <text class="meaning__word">
              {{ row.writing }}
            </text>
            <ReadingStratumBadge
              v-if="row.inferred"
              inferred
            />
          </view>
          <WritingHint
            :entry="row"
            regional
          />
        </view>
        <view
          v-if="!row.inferred && row.recording_id"
          @tap.stop
          @click.stop
          @keydown.stop
        >
          <InlinePhonetic
            size="sm"
            icon-only
            :label="row.label"
            :recording-id="row.recording_id"
          />
        </view>
      </view>
    </view>
    <view
      v-else-if="concept.examples"
      class="meaning__example"
    >
      {{ concept.examples }}
    </view>
  </view>
</template>
<script>
import { computed, shallowRef, watch } from 'vue';
import WritingHint from '@/components/lexicon/WritingHint.vue';
import { rubyCharacters } from '@/utils/rubyAligner';
import InlinePhonetic from '@/components/lexicon/InlinePhonetic.vue';
import { readingMarks } from '@/utils/wordRegister';
import { alternateSpelling } from '@/services/puxianSpelling';
import { getDialectAtlas } from '@/services/lexicon';
import { selectionPriority } from '@/utils/regionalReadings';
import { readingFamilies } from '@/utils/readingFamilies';
import { inheritReadingRegisters } from '@/utils/readingRegisterEvidence';
import ReadingStratumBadge from '@/components/lexicon/ReadingStratumBadge.vue';
import { readingLocation } from '@/utils/dialectTree';
import { alignedSyllables, schemeSpelling } from '@/utils/pronunciationAlignment';
import { isPublicWordRecording, sameRecordingDialect } from '@/utils/entryPhoneticGrouper';

function atlasClip(item, point) {
  const clipId = item.recording_id;
  if (!item.variant_id || !item.entry_id || !item.dialect?.qualified_code
      || item.status !== 'reviewed' || item.questionable || item.inferred || item.stratumConflict
      || !(item.ipa || item.plan_romanization || item.pinyin)
      || !isPublicWordRecording({ id: clipId })) return null;
  if (Array.isArray(point.dialects)) {
    if (!point.dialects.some((dialect) => sameRecordingDialect(item.dialect, dialect))) return null;
  }
  if (Array.isArray(item.recording_ids)
      && !item.recording_ids.some((id) => String(id) === String(clipId))) return null;
  return clipId;
}

function previewRows(points, local, forms, conceptId) {
  const candidates = [];
  const words = new Map();
  const preferred = new Set();
  const marksByRow = new Map();
  points.forEach((point) => (point.expressions || []).forEach((item) => {
    const place = readingLocation(item.dialect) || point.name;
    if (!place || !item.writing) return;
    const alternative = alternateSpelling(item.writing, item);
    const spelling = item.plan_version ? schemeSpelling(item.plan_romanization).text
      : item.pinyin || item.plan_romanization;
    const row = {
      key: point.id || point.code || place,
      writing: item.writing,
      writings: item.writings,
      dialect: item.dialect,
      place,
      pinyin: alternative?.text || spelling || '',
      syllables: alternative?.syllables,
      marks: readingMarks(item.writing, item),
      recording_id: atlasClip(item, point),
    };
    candidates.push(row);
    // Older atlas responses may lack the review metadata. They can show
    // the original point, but are not evidence for a new reading.
    if (!item.entry_id || !item.sense_id || !item.variant_id || !item.dialect) return;
    if (!words.has(row.writing)) words.set(row.writing, new Map());
    const word = words.get(row.writing);
    const key = [item.entry_id, item.variant_id, item.dialect.id || item.dialect.qualified_code].join('/');
    if (!word.has(key)) {
      word.set(key, {
        key,
        row,
        entryId: item.entry_id,
        writing: row.writing,
        dialect: item.dialect,
        variant: item,
        senseIds: [],
        exactConcepts: [conceptId],
        questionable: item.questionable !== false || typeof item.plan_note !== 'string',
      });
    }
    word.get(key).senseIds.push(item.sense_id);
  }));

  words.forEach((word) => {
    const evidenced = inheritReadingRegisters([...word.values()]);
    evidenced.forEach(({ row, variant }) => {
      marksByRow.set(row, readingMarks(row.writing, variant));
    });
    if (!local) return;
    readingFamilies(evidenced, local).forEach(({ selection, lead, members }) => {
      members.forEach(({ row, variant }) => {
        marksByRow.set(row, readingMarks(row.writing, variant));
      });
      if (!selection.inferred) {
        preferred.add(lead.row);
        return;
      }
      // No source place ID, clip or alternate transcription on a projection.
      candidates.push({
        key: `projection-${selection.dialect.qualified_code}`,
        writing: lead.writing,
        dialect: selection.dialect,
        place: selection.region,
        pinyin: selection.spelling,
        marks: marksByRow.get(lead.row) || lead.row.marks,
        inferred: true,
      });
    });
  });

  const picked = [];
  const ranked = candidates.map((row) => ({
    ...row,
    marks: marksByRow.get(row) || row.marks,
    priority: selectionPriority(row, local),
    preferred: preferred.has(row),
  }));
  const rank = (row) => {
    const index = forms.indexOf(row.writing);
    return row.priority * 20
      + Number(!picked.some((v) => v.writing === row.writing)) * 8
      + Number(row.preferred) * 4 + Number(!!row.recording_id) * 2 + Number(!!row.pinyin)
      + (index < 0 ? 0 : 1 / (index + 1));
  };
  while (picked.length < 3) {
    const next = ranked
      .filter((row) => !picked.some((v) => v.place === row.place || v.key === row.key))
      .sort((a, b) => rank(b) - rank(a))[0];
    if (!next) break;
    picked.push(next);
  }
  return picked.map((row) => {
    const samples = row.syllables || alignedSyllables(row.writing, row.pinyin);
    const chars = rubyCharacters(row.writing);
    const pairs = samples.length === chars.length && chars.join('') === row.writing
      ? chars.map((han, i) => ({ han, spelling: samples[i] })) : [];
    const label = [row.place, row.writing, row.inferred ? '推读' : '', row.pinyin]
      .filter(Boolean).join(' ');
    return { ...row, pairs, label };
  });
}

export default {
  components: { InlinePhonetic, ReadingStratumBadge, WritingHint },
  props: {
    concept: { type: Object, required: true },
    map: Boolean,
    local: { type: Object, default: null },
    dialectId: { type: [String, Number], default: '' },
    dialectScope: { type: String, default: 'subtree' },
  },
  emits: ['open'],
  setup(props) {
    const points = shallowRef([]);
    const rows = computed(() => {
      const { forms, id } = props.concept;
      return previewRows(points.value, props.local, forms || [], id);
    });
    const key = computed(() => [props.map, props.concept.id, props.dialectId, props.dialectScope].join('/'));
    watch(key, async (_, __, cleanup) => {
      let cancelled = false;
      cleanup(() => { cancelled = true; });
      points.value = [];
      if (!props.map || !props.concept.id) return;
      try {
        const data = await getDialectAtlas({
          concept: props.concept.id, dialectId: props.dialectId, dialectScope: props.dialectScope,
        });
        if (!cancelled) points.value = data.points || [];
      } catch { /* Retain the direct link if the optional map cannot load. */ }
    }, { immediate: true });
    return { rows };
  },
};
</script>
<style scoped>
.meaning {
  background: var(--accent-subtle-color);
  color: var(--text-color);
  border-radius: var(--radius-lg);
  padding: 13px;
  cursor: pointer;
}
.meaning__heading {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 4px;
  cursor: pointer;
}
.meaning__title { font-weight: 700; font-size: var(--font-size-lg); }
.meaning__link { color: var(--accent-color); font-size: var(--font-size-sm); flex-shrink: 0; }
.meaning__grid {
  display: grid;
  gap: 6px;
  grid-template-columns: repeat(auto-fit,minmax(min(88px,100%),1fr));
  margin-top: 12px;
}
.meaning__place {
  display: flex;
  justify-content: center;
  gap: 4px;
  align-items: center;
  padding: 8px 3px;
  border-radius: var(--radius-md);
  background: var(--surface-color);
  text-align: center;
  min-width: 0;
}
.meaning__label { min-width: 0; display: flex; flex-direction: column; gap: 3px; cursor: pointer; }
.meaning__region, .meaning__example {
  font-size: var(--font-size-xs);
  color: var(--text-secondary-color);
}

.meaning__pairs { display: flex; gap: 6px; justify-content: center; flex-wrap: wrap; }
.meaning__pair { display: grid; justify-items: center; }
.meaning__tone {
  font-size: var(--font-size-sm);
  font-weight: 600;
  color: var(--accent-color);
}
.meaning__word { font: 700 var(--font-size-lg)/1.4 'Box Rare Han', 'Songti SC', STSong, serif; }
.meaning__example { margin-top: 7px; }
</style>
