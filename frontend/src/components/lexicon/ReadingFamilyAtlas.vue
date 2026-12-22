<template>
  <view
    v-if="candidates.length > 1 && (!atlas || comparable)"
    class="family-atlas"
  >
    <BaseButton
      class="family-atlas__toggle"
      icon="location"
      size="small"
      :variant="opened ? 'primary' : 'ghost'"
      :aria-expanded="String(opened)"
      :loading="loading"
      :text="failed ? '重试口音地图' : '口音地图'"
      @click="toggle"
    />
    <template v-if="opened && comparable">
      <text class="family-atlas__note">
        口音代表点{{ family.selection?.inferred ? ' · 仅标原读，推读未标点' : '' }}
      </text>
      <DialectMap
        preview
        layer="dialect"
        :points="locations.mapPoints"
        :bounds="atlas.bounds"
        :basemap="atlas.basemap"
        :administrative="atlas.administrative"
        :attribution="atlas.attribution"
        :attribution-url="atlas.attributionUrl"
        :previews="locations.previews"
        :marker-labels="locations.labels"
        :selected-id="selectedId"
        @select="select"
      />
      <view
        v-if="choices.length > 1"
        class="family-atlas__choices"
        role="group"
        aria-label="选择这个地点的口音"
      >
        <BaseButton
          v-for="item in choices"
          :key="item.sound.key"
          size="small"
          :text="item.location + ' · ' + item.label"
          :variant="activeKey === item.sound.key ? 'primary' : 'ghost'"
          :aria-pressed="String(activeKey === item.sound.key)"
          @click="$emit('choose', item.sound)"
        />
      </view>
    </template>
  </view>
</template>

<script>
import { markRaw } from 'vue';
import BaseButton from '@/components/BaseButton.vue';
import { getDialectAtlas } from '@/services/lexicon';
import { productProfile } from '@/services/productProfile';
import { atlasPointId, projectAtlasPoints, validAtlasBounds } from '@/utils/dialectAtlas';
import { canonicalDialectCode, readingLocation } from '@/utils/dialectTree';
import { recordedDraft, sameRecordingDialect } from '@/utils/entryPhoneticGrouper';
import { taxonomyFor } from '@/utils/puxianTaxonomy';
import { readingRoot } from '@/utils/regionalReadings';
import readingLabels from '@/utils/readingLabels';
import DialectMap from './DialectMap.vue';
import readingTab from './readingTab';

function isPoint(dialect) {
  const code = canonicalDialectCode(dialect?.qualified_code);
  if (!code) return Number(dialect?.id) > 0;
  return code !== readingRoot(dialect)
    && code !== canonicalDialectCode(productProfile.default_dialect);
}

// The word adapter attaches only an unambiguous matching recording. An old
// recording variant may still be a draft even after the audio was reviewed.
function recorded(sound) {
  return sound.variant.status === 'draft' && (sound.recordings || []).some((clip) => (
    clip.link_role === 'primary' && recordedDraft(sound.variant, clip)
    && sameRecordingDialect(sound.dialect, clip.usage_dialect || clip.region)
  ));
}

function documented(sound) {
  const { variant, dialect } = sound;
  if (!variant || !isPoint(dialect) || sound.inferred || sound.questionable || sound.disputed
    || variant.inferred || variant.questionable || sound.stratumConflict
    || (variant.status !== 'reviewed' && !recorded(sound))
    || /推导|推测|拟音|待核|未核/u.test(variant.plan_note || '')) return false;
  return [variant.region, variant.dialect].every((source) => (
    !source || sameRecordingDialect(dialect, source)
  ));
}

// Retain administrative reference points only. An unrelated word, clip or
// recording address must never become a marker or be used to locate a reading.
function background(data) {
  const { bounds, basemap, administrative } = data || {};
  if (!validAtlasBounds(bounds) || !basemap?.light) return { points: [] };
  const points = projectAtlasPoints(data.points || [], bounds).flatMap(({ point }) => {
    if (!atlasPointId(point) || (point.kind && point.kind !== 'dialect')) return [];
    const {
      id, code, name, full_name: fullName, longitude, latitude, dialects,
    } = point;
    return [{
      id,
      code,
      name,
      full_name: fullName,
      longitude,
      latitude,
      dialects: (dialects || []).filter(isPoint),
    }];
  });
  return {
    points,
    bounds,
    basemap,
    administrative,
    attribution: data.attribution || basemap.attribution || '',
    attributionUrl: data.attribution_url || '',
  };
}

export default {
  components: { BaseButton, DialectMap },
  props: {
    family: { type: Object, default: null },
    activeKey: { type: String, default: '' },
  },
  emits: ['choose'],
  data: () => ({
    opened: false, loading: false, failed: false, atlas: null, focus: '',
  }),
  computed: {
    candidates() {
      const result = [];
      (this.family?.members || []).filter(documented).forEach((sound) => {
        if (result.some((item) => sameRecordingDialect(item.sound.dialect, sound.dialect))) return;
        const tab = readingTab({ ...sound, projection: null });
        const label = tab.units.map((unit) => unit.text).filter(Boolean).join(' ');
        if (!label || label === '读音待核') return;
        const location = taxonomyFor(sound.dialect)
          ? readingLocation(sound.dialect, true) : sound.region || readingLocation(sound.dialect);
        result.push({ sound, label, location });
      });
      return result;
    },
    contextCandidates() {
      const point = ({ sound }) => (sound.variant?.status === 'reviewed' ? sound.dialect : null);
      const label = readingLabels(this.candidates.map(point));
      return this.candidates.map((item) => ({
        ...item, location: label(point(item)) || item.location,
      }));
    },
    locations() {
      const mapPoints = [];
      const matches = new Map();
      const captions = [];
      (this.atlas?.points || []).forEach((point) => {
        const id = atlasPointId(point);
        if (matches.has(id)) return;
        const rows = this.contextCandidates.filter(({ sound }) => point.dialects.some((dialect) => (
          sameRecordingDialect(dialect, sound.dialect)
        )));
        if (!rows.length) return;
        matches.set(id, rows);
        const accentLabels = rows.map((item) => item.location);
        const { dialects, ...place } = point;
        // This layer compares pronunciations, so the legend names the accent.
        const name = accentLabels.filter(Boolean).join('、') || place.name;
        mapPoints.push({ ...place, accentLabels });
        const readings = [...new Set(rows.map((item) => item.label))];
        captions.push([id, {
          pointId: id,
          location: name,
          accentTitle: name,
          writing: readings.join('、'),
          writings: readings,
          color: 'var(--accent-color)',
        }]);
      });
      return {
        mapPoints,
        matches,
        previews: Object.fromEntries(captions),
        labels: Object.fromEntries(captions.map(([key, row]) => [key, row.writing])),
      };
    },
    comparable() {
      const { mapPoints, matches } = this.locations;
      return new Set(mapPoints.map((p) => [p.longitude, p.latitude].join('/'))).size > 1
        && new Set([...matches.values()].flat().map((row) => row.sound.key)).size > 1;
    },
    selectedId() {
      if (this.locations.matches.has(this.focus)) return this.focus;
      return [...this.locations.matches].find(([, items]) => (
        items.some(({ sound }) => sound.key === this.activeKey)
      ))?.[0] || '';
    },
    choices() { return this.locations.matches.get(this.selectedId) || []; },
  },
  watch: {
    'family.key': function resetMap() { this.opened = false; this.focus = ''; },
    activeKey(key) {
      if (!this.choices.some(({ sound }) => sound.key === key)) this.focus = '';
    },
  },
  methods: {
    async toggle() {
      if (this.loading) return;
      this.opened = !this.opened;
      if (!this.opened || this.atlas) return;
      this.loading = true;
      this.failed = false;
      try {
        this.atlas = markRaw(background(await getDialectAtlas({ reference: true })));
      } catch {
        this.opened = false;
        this.failed = true;
      } finally { this.loading = false; }
    },
    select(point) {
      const id = atlasPointId(point);
      const rows = this.locations.matches.get(id);
      if (!rows) return;
      this.focus = id;
      if (rows.length === 1) this.$emit('choose', rows[0].sound);
    },
  },
};
</script>

<style scoped>
.family-atlas {
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  gap: var(--space-2);
  min-width: 0;
}
.family-atlas__toggle { justify-self: start; margin-inline: 0; }
.family-atlas__note { color: var(--text-secondary-color); font-size: var(--font-size-sm); }
.family-atlas__choices { display: flex; flex-wrap: wrap; gap: var(--space-2); }
</style>
